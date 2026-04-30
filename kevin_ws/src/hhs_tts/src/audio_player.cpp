#include "audio_player.hpp"
#include <iostream>
#include <string>
#include <thread>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#include <signal.h>
#include <errno.h>

namespace hhs_tts
{

AudioPlayer::AudioPlayer() : pcm_pipe_(nullptr)
{
}

AudioPlayer::~AudioPlayer()
{
    closePcmStream();
}

bool AudioPlayer::playAudioFile(const std::string &file_path)
{
    std::string extension = getFileExtension(file_path);
    
    if (extension == ".wav" || extension == ".mp3") {
        return playWithSystemCommand(file_path);
    }
    
    std::cerr << "Unsupported audio format: " << extension << std::endl;
    return false;
}

bool AudioPlayer::playWithSystemCommand(const std::string &file_path)
{
    std::string extension = getFileExtension(file_path);
    
    // Determine the appropriate player command
    const char* player_command = nullptr;
    
    if (extension == ".wav") {
        player_command = "aplay";
    } else if (extension == ".mp3") {
        player_command = "mpg123";
    } else {
        std::cerr << "Unsupported audio format: " << extension << std::endl;
        return false;
    }
    
    // Fork and execute the player command
    pid_t pid = fork();
    
    if (pid == 0) {
        // Child process
        execlp(player_command, player_command, file_path.c_str(), (char*)NULL);
        
        // If execlp returns, there was an error
        std::cerr << "Failed to execute " << player_command << ": " << strerror(errno) << std::endl;
        exit(EXIT_FAILURE);
    } else if (pid > 0) {
        // Parent process
        int status;
        waitpid(pid, &status, 0);
        
        if (WIFEXITED(status)) {
            return (WEXITSTATUS(status) == 0);
        } else {
            std::cerr << "Player process terminated abnormally" << std::endl;
            return false;
        }
    } else {
        // Fork failed
        std::cerr << "Fork failed: " << strerror(errno) << std::endl;
        return false;
    }
}

bool AudioPlayer::playRawPcm(const uint8_t* data, size_t size)
{
    if (!initPcmPipe()) return false;
    
    size_t written = fwrite(data, 1, size, (FILE*)pcm_pipe_);
    fflush((FILE*)pcm_pipe_);
    
    return written == size;
}

bool AudioPlayer::initPcmPipe()
{
    if (pcm_pipe_) return true;
    // "chunk": 3200,
    // "format": "pcm",
    // "channels": 1,
    // "sample_rate": 24000,
    // "bit_size": pyaudio.paFloat32

    // aplay -r 24000 -f S16_LE -c 1 -t raw -
    // Note: Huoshan TTS returns S16_LE PCM at 24000Hz by default
    const char* command = "aplay -r 24000 -f S16_LE -c 1 -t raw -";
    pcm_pipe_ = popen(command, "w");
    
    if (!pcm_pipe_) {
        std::cerr << "Failed to open PCM pipe: " << strerror(errno) << std::endl;
        return false;
    }
    return true;
}

void AudioPlayer::closePcmStream()
{
    if (pcm_pipe_) {
        pclose((FILE*)pcm_pipe_);
        pcm_pipe_ = nullptr;
    }
}

std::string AudioPlayer::getFileExtension(const std::string &file_path)
{
    size_t dot_pos = file_path.find_last_of('.');
    if (dot_pos != std::string::npos) {
        return file_path.substr(dot_pos);
    }
    return "";
}

bool AudioPlayer::isPlaying() const
{
    return checkAudioProcessesRunning();
}

void AudioPlayer::stopPlayback()
{
    // Close streaming pipe if any
    closePcmStream();
    
    // Kill any running audio processes
    system("pkill aplay");
    system("pkill mpg123");
}

bool AudioPlayer::checkAudioProcessesRunning() const
{
    // Check if aplay or mpg123 processes are running
    int aplay_status = system("pgrep aplay > /dev/null 2>&1");
    int mpg123_status = system("pgrep mpg123 > /dev/null 2>&1");
    
    // system() returns 0 if command executed successfully (process found)
    // WEXITSTATUS extracts the actual exit status of the pgrep command
    if (WIFEXITED(aplay_status) && WEXITSTATUS(aplay_status) == 0) {
        return true;
    }
    
    if (WIFEXITED(mpg123_status) && WEXITSTATUS(mpg123_status) == 0) {
        return true;
    }
    
    return false;
}

} // namespace hhs_tts