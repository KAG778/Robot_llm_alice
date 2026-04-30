#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/string.hpp"
#include "geometry_msgs/msg/pose_stamped.hpp"
#include "hhs_tts/audio_player.hpp"
#include <filesystem>
#include <string>
#include <memory>
#include <queue>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <atomic>
#include "task_interfaces/msg/setting_list.hpp"
#include "task_interfaces/msg/audio_data.hpp"

namespace hhs_tts
{

class TTSNode : public rclcpp::Node
{
public:
    TTSNode() : Node("tts_node"), is_running_(true)
    {
        // Declare parameters
        this->declare_parameter("audio_files_path", "./audio_files");
        this->declare_parameter("default_volume", 80);
        this->declare_parameter("max_queue_size", 100);
            
        // Get parameters
        audio_files_path_ = this->get_parameter("audio_files_path").as_string();
        default_volume_ = this->get_parameter("default_volume").as_int();
        int max_queue_size = this->get_parameter("max_queue_size").as_int();
    
        // setting_client_ = this->create_client<task_interfaces::srv::QuerySetting>("query_setting");
        // if (!setting_client_->wait_for_service(std::chrono::seconds(10))) {
        //     RCLCPP_ERROR(this->get_logger(), "Setting service not available after waiting 10 seconds.");
        //     return; // 服务不可用
        // }
        // Create audio player
        audio_player_ = std::make_unique<AudioPlayer>();
            
        // Create subscribers
        tts_subscriber_ = this->create_subscription<std_msgs::msg::String>(
            "/tts/play", 10,
            std::bind(&TTSNode::ttsCallback, this, std::placeholders::_1));
        audio_subscriber_ = this->create_subscription<task_interfaces::msg::AudioData>(
            "/tts/audio_stream", 10,
            std::bind(&TTSNode::audioStreamCallback, this, std::placeholders::_1));
                
        command_subscriber_ = this->create_subscription<std_msgs::msg::String>(
            "/tts/command", 10,
            std::bind(&TTSNode::commandCallback, this, std::placeholders::_1));
            
        // Create playback status publisher
        status_publisher_ = this->create_publisher<std_msgs::msg::String>(
            "/tts/status", 10);
    
        play_publisher_ = this->create_publisher<std_msgs::msg::String>(
            "/tts/play", 10);
            
        // Create setting update voice type subscriber
        auto qos = rclcpp::QoS(rclcpp::KeepLast(1)).reliable().transient_local();
        setting_update_voice_type_subscriber_ = this->create_subscription<task_interfaces::msg::SettingList>(
            "/setting_update", qos,
            std::bind(&TTSNode::settingUpdateVoiceTypeCallback, this, std::placeholders::_1));
            
        // Start playback thread and PCM playback thread
        playback_thread_ = std::thread(&TTSNode::playbackWorker, this);
        pcm_playback_thread_ = std::thread(&TTSNode::pcmPlaybackWorker, this);
            
        // Create welcome audio timer (检查间隔 500ms)
        welcome_timer_ = this->create_wall_timer(
            std::chrono::milliseconds(500),
            std::bind(&TTSNode::welcomeTimerCallback, this));
            
        RCLCPP_INFO(this->get_logger(), "TTS Node started");
        RCLCPP_INFO(this->get_logger(), "Audio files path: %s", audio_files_path_.c_str());
        RCLCPP_INFO(this->get_logger(), "Default volume: %d", default_volume_);
        RCLCPP_INFO(this->get_logger(), "Max queue size: %d", max_queue_size);
    }
    
    ~TTSNode()
    {
        // Stop all timers and threads
        is_running_ = false;
        queue_cv_.notify_all();
        pcm_queue_cv_.notify_all();
        
        // Cancel welcome timer
        if (welcome_timer_) {
            welcome_timer_->cancel();
        }
        
        if (playback_thread_.joinable()) {
            playback_thread_.join();
        }
        
        if (pcm_playback_thread_.joinable()) {
            pcm_playback_thread_.join();
        }
        
        // Stop any ongoing playback
        audio_player_->stopPlayback();
        
        RCLCPP_INFO(this->get_logger(), "TTS Node shutdown");
    }

private:
    void ttsCallback(const std_msgs::msg::String::SharedPtr msg)
    {
        std::string audio_file = msg->data;
        RCLCPP_INFO(this->get_logger(), "Received TTS request: %s", audio_file.c_str());
        
        // 检查audio_files_voicer_是否为空，如果为空则直接返回错误
        if (audio_files_voicer_.empty()) {
            RCLCPP_ERROR(this->get_logger(), "audio_files_voicer_ is empty, cannot play audio: %s. Please set voice_type first.", 
                        audio_file.c_str());
            
            // 发布错误状态
            play_status_publisher("error:voice_type_not_set:" + audio_file);
            return;
        }
        
        // Check if file exists
        std::filesystem::path file_path(audio_files_path_);
        file_path /= audio_files_language_;
        file_path /= audio_files_voicer_;
        file_path /= audio_file;
        if (audio_file.find(".mp3") == std::string::npos && audio_file.find(".wav") == std::string::npos) {
            if(std::filesystem::exists(file_path / ".mp3")){
                file_path /= ".mp3";
            }
            else if(std::filesystem::exists(file_path / ".wav")){
                file_path /= ".wav";
            }
        }
        if (!std::filesystem::exists(file_path)) {
            RCLCPP_ERROR(this->get_logger(), "Audio file not found: %s", file_path.string().c_str());
            
            // Publish error status
            play_status_publisher("error:file_not_found:" + audio_file);
            return;
        }
        RCLCPP_INFO(this->get_logger(), "Audio file found: %s", file_path.string().c_str());
        // Add to playback queue
        {
            std::lock_guard<std::mutex> lock(queue_mutex_);
            if (playback_queue_.size() < static_cast<size_t>(this->get_parameter("max_queue_size").as_int())) {
                playback_queue_.push(file_path.string());
                RCLCPP_INFO(this->get_logger(), "Added to queue: %s (queue size: %zu)", 
                           audio_file.c_str(), playback_queue_.size());
                
                // Publish queue status
                play_status_publisher("queued:" + audio_file + ":" + std::to_string(playback_queue_.size()));
            } else {
                RCLCPP_WARN(this->get_logger(), "Queue full, dropping request: %s", audio_file.c_str());
                
                // Publish queue full status
                play_status_publisher("error:queue_full:" + audio_file);
                return;
            }
        }
        
        // Notify playback thread
        queue_cv_.notify_one();
    }
    void audioStreamCallback(const task_interfaces::msg::AudioData::SharedPtr msg)
    {
        if(msg->status == "start"){
            RCLCPP_INFO(this->get_logger(), "Audio stream start");
                
            std::lock_guard<std::mutex> lock(pcm_queue_mutex_);
                
            // 清空旧队列（如果有）
            pcm_playback_queue_ = std::queue<std::vector<uint8_t>>();
            pcm_queue_cv_.notify_one();
            play_status_publisher("playing");
            return;
        }
            
        if (!msg->data.empty()) {
            std::lock_guard<std::mutex> lock(pcm_queue_mutex_);
            pcm_playback_queue_.push(std::vector<uint8_t>(msg->data.begin(), msg->data.end()));
            pcm_queue_cv_.notify_one();
        }
            
        if(msg->status == "stop"){
            RCLCPP_INFO(this->get_logger(), "Audio stream stop");
        }
    }
    void stopPcmPlayback()
    {
        std::lock_guard<std::mutex> lock(pcm_queue_mutex_);
        pcm_playback_queue_ = std::queue<std::vector<uint8_t>>();
        audio_player_->closePcmStream();
        play_status_publisher("stopped");
    }
    void commandCallback(const std_msgs::msg::String::SharedPtr msg)
    {
        std::string command = msg->data;
        RCLCPP_INFO(this->get_logger(), "Received command: %s", command.c_str());
        
        if (command == "stop") {
            audio_player_->stopPlayback();
            RCLCPP_INFO(this->get_logger(), "Playback stopped");
            stopPcmPlayback();
            // Publish stop status
            play_status_publisher("stopped");
            
        } else if (command == "clear_queue") {
            // Clear playback queue
            {
                std::lock_guard<std::mutex> lock(queue_mutex_);
                size_t cleared_count = playback_queue_.size();
                std::queue<std::string> empty_queue;
                std::swap(playback_queue_, empty_queue);
                RCLCPP_INFO(this->get_logger(), "Cleared queue: %zu items", cleared_count);
                
                // Publish queue cleared status
                play_status_publisher("queue_cleared:" + std::to_string(cleared_count));
            }
            
        } else if (command == "queue_status") {
            // Report queue status
            std::lock_guard<std::mutex> lock(queue_mutex_);
            play_status_publisher("queue_size:" + std::to_string(playback_queue_.size()));
            
        } else if (command == "pause") {
            // Pause functionality would require more advanced audio handling
            RCLCPP_WARN(this->get_logger(), "Pause command not implemented");
        } else if (command == "resume") {
            // Resume functionality
            RCLCPP_WARN(this->get_logger(), "Resume command not implemented");
        } else {
            RCLCPP_WARN(this->get_logger(), "Unknown command: %s", command.c_str());
        }
    }
    
    void playbackWorker()
    {
        while (is_running_)
        {
            std::string file_path;
            
            {
                std::unique_lock<std::mutex> lock(queue_mutex_);
                
                // Wait for queue to have items or shutdown signal
                queue_cv_.wait(lock, [this] {
                    return !playback_queue_.empty() || !is_running_;
                });
                
                if (!is_running_) {
                    break;
                }
                
                if (!playback_queue_.empty()) {
                    file_path = playback_queue_.front();
                    playback_queue_.pop();
                    
                    // Publish queue update
                    play_status_publisher("queue_updated:" + std::to_string(playback_queue_.size()));
                }
            }
            
            if (!file_path.empty()) {
                // Extract filename for logging
                std::filesystem::path path_obj(file_path);
                std::string filename = path_obj.filename().string();
                
                RCLCPP_INFO(this->get_logger(), "Starting playback: %s", file_path.c_str());
                
                // Publish playback started status
                play_status_publisher("playing:" + filename);
                
                // Play audio file
                bool success = audio_player_->playAudioFile(file_path);
                
                if (success) {
                    RCLCPP_INFO(this->get_logger(), "Finished playback: %s", filename.c_str());
                    
                    // Publish playback completed status
                    play_status_publisher("completed:" + filename);
                } else {
                    RCLCPP_ERROR(this->get_logger(), "Failed to play: %s", filename.c_str());
                    
                    // Publish playback failed status
                    play_status_publisher("failed:" + filename);
                }
            }
        }
    }
    
    void pcmPlaybackWorker()
    {
        while (is_running_)
        {
            std::vector<uint8_t> pcm_data;
            
            {
                std::unique_lock<std::mutex> lock(pcm_queue_mutex_);
                
                pcm_queue_cv_.wait(lock, [this] {
                    return !pcm_playback_queue_.empty() || !is_running_;
                });
                
                if (!is_running_) {
                    break;
                }
            
                // 批量获取多个数据包
                if (!pcm_playback_queue_.empty()) {
                    pcm_data = std::move(pcm_playback_queue_.front());
                    pcm_playback_queue_.pop();
                    
                    // 如果还有更多数据，继续累积
                    while (!pcm_playback_queue_.empty() && pcm_data.size() < 6400) {
                        auto& next = pcm_playback_queue_.front();
                        pcm_data.insert(pcm_data.end(), next.begin(), next.end());
                        pcm_playback_queue_.pop();
                    }
                }
            }
            
            if (!pcm_data.empty()) {
                play_status_publisher("playing");
                audio_player_->playRawPcm(pcm_data.data(), pcm_data.size());
                // 添加小延迟让缓冲区填充
                std::this_thread::sleep_for(std::chrono::milliseconds(10));
            }
        }
    }
    void welcomeTimerCallback()
    {
        // 检查audio_files_voicer_是否已设置
        if (!audio_files_voicer_.empty()) {
            play_welcome();
            // 停止定时器
            welcome_timer_->cancel();
            welcome_timer_ = nullptr;
        }
        else {
            RCLCPP_DEBUG(this->get_logger(), "Waiting for voice_type to be set...");
        }
    }
    
    void settingUpdateVoiceTypeCallback(const task_interfaces::msg::SettingList::SharedPtr msg)
    {
        bool volume_changed = false;
        for (const auto& setting : msg->list) {
            if (setting.key == "voice_type") {
                audio_files_voicer_ = setting.value;
                RCLCPP_INFO(this->get_logger(), "Voice type updated to: %s", audio_files_voicer_.c_str());
            }
            else if (setting.key == "day_volume") {
                default_volume_day_ = std::stoi(setting.value);
                volume_changed = true;
                RCLCPP_INFO(this->get_logger(), "default_volume_day_ updated to: %d", default_volume_day_);
            }
            else if (setting.key == "night_volume") {
                default_volume_night_ = std::stoi(setting.value);
                volume_changed = true;
                RCLCPP_INFO(this->get_logger(), "default_volume_night_ updated to: %d", default_volume_night_);
            }
            else if (setting.key == "night_start_time") {
                night_start_time = setting.value;
                volume_changed = true;
                RCLCPP_INFO(this->get_logger(), "night_start_time updated to: %s", night_start_time.c_str());
            }
            else if (setting.key == "night_end_time") {
                night_end_time = setting.value;
                volume_changed = true;
                RCLCPP_INFO(this->get_logger(), "night_end_time updated to: %s", night_end_time.c_str());
            }
        }
        if (volume_changed) {
            set_volume(get_volume());
        }
    }
    
    void play_welcome()
    {
        set_volume(get_volume());
        auto play_msg = std::make_unique<std_msgs::msg::String>();
        play_msg->data = "welcome.wav";
        play_publisher_->publish(std::move(play_msg));
    }
    int get_volume()
    {
        // 获取当前时间
        auto now = std::chrono::system_clock::now();
        auto time = std::chrono::system_clock::to_time_t(now);
        struct tm tm = *std::localtime(&time);
        
        // 将当前时间转换为分钟数（0-1440）
        int current_minutes = tm.tm_hour * 60 + tm.tm_min;
        
        // 默认的夜晚时间段（22:00 - 07:00）
        int night_start_minutes = 22 * 60;  // 22:00
        int night_end_minutes = 7 * 60;     // 07:00
        
        // 如果设置了自定义的夜晚时间，使用自定义时间
        if (!night_start_time.empty() && !night_end_time.empty()) {
            // 解析开始时间
            size_t colon_pos = night_start_time.find(':');
            if (colon_pos != std::string::npos) {
                int start_hour = std::stoi(night_start_time.substr(0, colon_pos));
                int start_minute = std::stoi(night_start_time.substr(colon_pos + 1));
                night_start_minutes = start_hour * 60 + start_minute;
            }
            
            // 解析结束时间
            colon_pos = night_end_time.find(':');
            if (colon_pos != std::string::npos) {
                int end_hour = std::stoi(night_end_time.substr(0, colon_pos));
                int end_minute = std::stoi(night_end_time.substr(colon_pos + 1));
                night_end_minutes = end_hour * 60 + end_minute;
            }
        }
        
        // 判断是否为夜晚时间
        bool is_night_time = false;
        
        if (night_start_minutes < night_end_minutes) {
            // 正常情况：开始时间 < 结束时间（同一天内）
            // 当前时间 >= 开始时间 且 当前时间 < 结束时间
            is_night_time = (current_minutes >= night_start_minutes && current_minutes < night_end_minutes);
        } else {
            // 跨天情况：开始时间 > 结束时间（夜晚跨越午夜）
            // 当前时间 >= 开始时间 或 当前时间 < 结束时间
            is_night_time = (current_minutes >= night_start_minutes || current_minutes < night_end_minutes);
        }
        
        // 根据时间返回相应的音量
        if (is_night_time) {
            RCLCPP_DEBUG(this->get_logger(), "夜晚时间，使用夜晚音量: %d", default_volume_night_);
            return default_volume_night_;
        } else {
            RCLCPP_DEBUG(this->get_logger(), "白天时间，使用白天音量: %d", default_volume_day_);
            return default_volume_day_;
        }
    }
    void set_volume(int volume)
    {
        // 设置ubuntu系统音量
        std::string command = "amixer sset PCM " + std::to_string(volume) + "%";
        int result = std::system(command.c_str());
        if (result != 0) {
            RCLCPP_ERROR(this->get_logger(), "Failed to set system volume to %d", volume);
        } else {
            RCLCPP_INFO(this->get_logger(), "System volume set to %d", volume);
        }   
    }
    void play_status_publisher(std::string status)
    {
        auto status_msg = std::make_unique<std_msgs::msg::String>();
        status_msg->data = status;
        status_publisher_->publish(std::move(status_msg));
    }
    rclcpp::Subscription<std_msgs::msg::String>::SharedPtr tts_subscriber_;
    rclcpp::Subscription<task_interfaces::msg::AudioData>::SharedPtr audio_subscriber_;
    rclcpp::Subscription<std_msgs::msg::String>::SharedPtr command_subscriber_;
    rclcpp::Publisher<std_msgs::msg::String>::SharedPtr status_publisher_;
    rclcpp::Publisher<std_msgs::msg::String>::SharedPtr play_publisher_;
    std::unique_ptr<AudioPlayer> audio_player_;
    std::string audio_files_path_;
    std::string audio_files_language_ = "zh";
    std::string audio_files_voicer_ = "female"; //voice_type:male,female
    rclcpp::Subscription<task_interfaces::msg::SettingList>::SharedPtr setting_update_voice_type_subscriber_;
    int default_volume_day_ = 50;
    int default_volume_night_ = 30;
    int default_volume_ = default_volume_day_;
    std::string night_start_time = "";
    std::string night_end_time = "";    
    // Playback queue and thread management
    std::queue<std::string> playback_queue_;
    std::mutex queue_mutex_;
    std::condition_variable queue_cv_;
    std::thread playback_thread_;
    
    // PCM stream playback queue and thread management
    std::queue<std::vector<uint8_t>> pcm_playback_queue_;
    std::mutex pcm_queue_mutex_;
    std::condition_variable pcm_queue_cv_;
    std::thread pcm_playback_thread_;
    
    // Timer for welcome audio
    rclcpp::TimerBase::SharedPtr welcome_timer_;
    
    std::atomic<bool> is_running_;
};

} // namespace hhs_tts

int main(int argc, char * argv[])
{
    rclcpp::init(argc, argv);
    auto node = std::make_shared<hhs_tts::TTSNode>();
    rclcpp::spin(node);
    rclcpp::shutdown();
    return 0;
}