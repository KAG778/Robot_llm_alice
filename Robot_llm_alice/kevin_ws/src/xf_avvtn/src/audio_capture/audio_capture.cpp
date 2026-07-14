#include "audio_capture.h"

#include <atomic>
#include <chrono>
#include <iostream>
#include <stdio.h>
#include <string.h>
#include <thread>

AudioCapture::AudioCapture()
    : stream_(nullptr), data_filter_(new short[640 * 6]), data_filter_mic8_(new short[640 * 20]), is_running_(false), device_index_(-1), is_reconnecting_(false)
{
    start_time_ = std::chrono::high_resolution_clock::now();
}

AudioCapture::~AudioCapture()
{
    Stop();  // 调用Stop确保所有资源正确释放
}

int AudioCapture::paOutStreamBk(const void *input, void *output, unsigned long frameCount, const PaStreamCallbackTimeInfo *timeInfo, PaStreamCallbackFlags statusFlags, void *userData)
{
    AudioCapture *self    = (AudioCapture *)userData;
    const short *data_raw = (const short *)input;
    self->start_time_     = std::chrono::high_resolution_clock::now();

#if MIC_NUM == 4
    short *filter = self->data_filter_.get();
    for (int i = 0; i < frameCount; i++)
    {
        filter[i * 6]     = data_raw[i * 8 + 2];
        filter[i * 6 + 1] = data_raw[i * 8 + 3];
        filter[i * 6 + 2] = data_raw[i * 8 + 4];
        filter[i * 6 + 3] = data_raw[i * 8 + 5];
        filter[i * 6 + 4] = data_raw[i * 8 + 6];
        filter[i * 6 + 5] = data_raw[i * 8 + 7];
    }
    self->cb_(self->handle_, filter, frameCount * 2 * 6);
#elif MIC_NUM == 8
    short *filter = self->data_filter_mic8_.get();
    for (int i = 0; i < frameCount; i++)
    {
        filter[i * 20]      = data_raw[i * 12 + 0];
        filter[i * 20 + 1]  = data_raw[i * 12 + 1];
        filter[i * 20 + 2]  = data_raw[i * 12 + 2];
        filter[i * 20 + 3]  = data_raw[i * 12 + 3];
        filter[i * 20 + 4]  = data_raw[i * 12 + 4];
        filter[i * 20 + 5]  = data_raw[i * 12 + 5];
        filter[i * 20 + 6]  = data_raw[i * 12 + 6];
        filter[i * 20 + 7]  = data_raw[i * 12 + 7];
        filter[i * 20 + 8]  = data_raw[i * 12 + 8];
        filter[i * 20 + 9]  = data_raw[i * 12 + 9];
        filter[i * 20 + 10] = data_raw[i * 12 + 4];
        filter[i * 20 + 11] = data_raw[i * 12 + 5];
        filter[i * 20 + 12] = data_raw[i * 12 + 6];
        filter[i * 20 + 13] = data_raw[i * 12 + 7];
        filter[i * 20 + 14] = data_raw[i * 12 + 0];
        filter[i * 20 + 15] = data_raw[i * 12 + 1];
        filter[i * 20 + 16] = data_raw[i * 12 + 2];
        filter[i * 20 + 17] = data_raw[i * 12 + 3];
        filter[i * 20 + 18] = data_raw[i * 12 + 8];
        filter[i * 20 + 19] = data_raw[i * 12 + 9];
    }
    self->cb_(self->handle_, filter, frameCount * 2 * 20);
#else
    self->cb_(self->handle_, data_raw, frameCount * 2 * 8);
#endif
    return paContinue;
}

int AudioCapture::Start(void *handle, AudioCallback cb)
{
    handle_ = handle;
    cb_     = cb;

    bool expected = false;
    if (!is_running_.compare_exchange_strong(expected, true))
    {
        std::cout << "AudioCapture is already running" << std::endl;
        return -1;
    }

    start_time_ = std::chrono::high_resolution_clock::now();
    device_check_thread_ = std::thread(&AudioCapture::DeviceCheckThread, this);
    
    // 先初始化连接
    int ret = Reconnect();
    if (ret != 0)
    {
        is_running_ = false;
        if (device_check_thread_.joinable())
        {
            device_check_thread_.join();
        }
    }
    
    return ret;
}

int AudioCapture::Reconnect()
{
    std::cout << "AudioCapture Reconnect" << std::endl;
    
    // 检查是否正在运行
    if (!is_running_.load())
    {
        return -1;  // 如果已经停止，不进行重连
    }
    
    // 检查是否正在重连，避免重复重连
    bool expected = false;
    if (!is_reconnecting_.compare_exchange_strong(expected, true))
    {
        std::cout << "Reconnect already in progress, skipping..." << std::endl;
        return -1;
    }
    
    // 先停止并关闭现有流
    PaStream *old_stream = nullptr;
    {
        // 使用原子操作获取stream_指针
        old_stream = stream_;
        stream_ = nullptr;
        
        if (old_stream != nullptr)
        {
            PaError err = Pa_StopStream(old_stream);
            if (err != paNoError && err != paStreamIsStopped)
            {
                std::cout << "PortAudio stream stopping failed during reconnect: " << Pa_GetErrorText(err) << std::endl;
            }
            err = Pa_CloseStream(old_stream);
            if (err != paNoError)
            {
                std::cout << "PortAudio stream closing failed during reconnect: " << Pa_GetErrorText(err) << std::endl;
            }
        }
        
        // 终止 PortAudio（如果已初始化）
        PaError err = Pa_Terminate();
        if (err != paNoError && err != paNotInitialized)
        {
            std::cout << "PortAudio termination failed during reconnect: " << Pa_GetErrorText(err) << std::endl;
        }
    }

    // 再次检查是否还在运行
    if (!is_running_.load())
    {
        is_reconnecting_ = false;
        return -1;
    }

    PaStreamParameters intputParameters;
    PaError err = paNoError;

    // 初始化 PortAudio
    err = Pa_Initialize();
    if (err != paNoError)
    {
        std::cout << "PortAudio initialization failed: " << Pa_GetErrorText(err) << std::endl;
        is_reconnecting_ = false;
        return -1;
    }

    // 查找设备
    int count     = Pa_GetDeviceCount();
    device_index_ = -1;
    for (int i = 0; i < count; ++i)
    {
        const PaDeviceInfo *info = Pa_GetDeviceInfo(i);
        if (info && strncmp(info->name, "AIUI-USB-MC", strlen("AIUI-USB-MC")) == 0)
        {
            device_index_ = i;
            std::cout << "Found USB mic at index = " << i << std::endl;
            break;
        }
    }

    if (device_index_ == -1)
    {
        std::cout << "Cannot find USB mic." << std::endl;
        Pa_Terminate();
        is_reconnecting_ = false;
        return -1;
    }

    // 配置输入参数
    const PaDeviceInfo *info                   = Pa_GetDeviceInfo(device_index_);
    if (!info)
    {
        std::cout << "Failed to get device info." << std::endl;
        Pa_Terminate();
        is_reconnecting_ = false;
        return -1;
    }
    
    intputParameters.device                    = device_index_;
    intputParameters.channelCount              = info->maxInputChannels;
    intputParameters.sampleFormat              = paInt16;
    intputParameters.suggestedLatency          = info->defaultLowInputLatency;
    intputParameters.hostApiSpecificStreamInfo = nullptr;

    // 打开音频流
    PaStream *new_stream = nullptr;
    err = Pa_OpenStream(&new_stream, &intputParameters, nullptr, 16000, 640, paClipOff, paOutStreamBk, this);
    if (err != paNoError)
    {
        std::cout << "Failed to open audio stream: " << Pa_GetErrorText(err) << std::endl;
        Pa_Terminate();
        is_reconnecting_ = false;
        return -1;
    }

    // 启动音频流
    err = Pa_StartStream(new_stream);
    if (err != paNoError)
    {
        std::cout << "Failed to start audio stream: " << Pa_GetErrorText(err) << std::endl;
        Pa_CloseStream(new_stream);
        Pa_Terminate();
        is_reconnecting_ = false;
        return -1;
    }

    // 原子地更新stream_指针
    stream_ = new_stream;
    start_time_ = std::chrono::high_resolution_clock::now();
    is_reconnecting_ = false;
    std::cout << "AudioCapture reconnected successfully" << std::endl;
    return 0;
}

int AudioCapture::Stop()
{
    // 设置停止标志，让线程退出
    bool expected = true;
    if (!is_running_.compare_exchange_strong(expected, false))
    {
        return 0;  // 已经停止
    }

    // 等待重连完成（如果正在重连）
    int wait_count = 0;
    while (is_reconnecting_.load() && wait_count < 50)  // 最多等待5秒
    {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
        wait_count++;
    }

    // 等待线程结束
    if (device_check_thread_.joinable())
    {
        device_check_thread_.join();
    }

    // 停止并关闭流
    PaStream *stream_to_close = stream_;
    stream_ = nullptr;
    
    if (stream_to_close != nullptr)
    {
        PaError err = Pa_StopStream(stream_to_close);
        if (err != paNoError && err != paStreamIsStopped)
        {
            std::cout << "PortAudio stream stopping failed: " << Pa_GetErrorText(err) << std::endl;
        }

        err = Pa_CloseStream(stream_to_close);
        if (err != paNoError)
        {
            std::cout << "PortAudio stream closing failed: " << Pa_GetErrorText(err) << std::endl;
        }
    }

    // 终止 PortAudio
    PaError err = Pa_Terminate();
    if (err != paNoError && err != paNotInitialized)
    {
        std::cout << "PortAudio termination failed: " << Pa_GetErrorText(err) << std::endl;
    }

    std::cout << "AudioCapture stopped" << std::endl;
    return 0;
}

void AudioCapture::DeviceCheckThread()
{
    while (is_running_.load())
    {
        std::this_thread::sleep_for(std::chrono::seconds(2));
        
        // 检查是否需要退出
        if (!is_running_.load())
        {
            break;
        }
        
        // 检查是否正在重连，避免重复重连
        if (is_reconnecting_.load())
        {
            continue;  // 正在重连，跳过本次检查
        }
        
        // 检查音频流状态
        bool need_reconnect = false;
        PaStream *current_stream = stream_;  // 原子读取
        
        if (current_stream == nullptr)
        {
            need_reconnect = true;
        }
        else
        {
            // 检查流是否还在运行
            PaError err = Pa_IsStreamActive(current_stream);
            if (err == 0)
            {
                // 流已停止，需要重连
                need_reconnect = true;
            }
            else if (err < 0)
            {
                // 流状态错误，需要重连
                std::cout << "Audio stream error detected: " << Pa_GetErrorText(err) << std::endl;
                need_reconnect = true;
            }
        }
        
        // 检查时间间隔（如果超过5秒没有收到数据，可能需要重连）
        auto now = std::chrono::high_resolution_clock::now();
        auto last_time = start_time_;  // 读取时间点（可能有轻微竞争，但不影响功能）
        std::chrono::duration<double> elapsed = now - last_time;
        if (elapsed.count() > 5.0)
        {
            need_reconnect = true;
        }
        
        // 如果需要重连，执行重连操作
        if (need_reconnect && is_running_.load())
        {
            std::cout << "Device check: attempting to reconnect..." << std::endl;
            Reconnect();
        }
    }
}