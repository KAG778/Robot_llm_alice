#ifndef HHS_TTS_AUDIO_PLAYER_HPP_
#define HHS_TTS_AUDIO_PLAYER_HPP_

#include <cstdint>
#include <string>

namespace hhs_tts
{

class AudioPlayer
{
public:
    AudioPlayer();
    ~AudioPlayer();
    
    /**
     * @brief Check if audio is currently playing
     * @return true if audio is playing, false otherwise
     */
    bool isPlaying() const;
    
    /**
     * @brief Play an audio file
     * @param file_path Path to the audio file (MP3 or WAV)
     * @return true if playback started successfully, false otherwise
     */
    bool playAudioFile(const std::string &file_path);

    /**
     * @brief Play raw PCM audio data
     * @param data Raw PCM data bytes
     * @param size Size of data in bytes
     * @return true if data was written to playback pipe successfully
     */
    bool playRawPcm(const uint8_t* data, size_t size);
    
    /**
     * @brief Stop current playback and close stream
     */
    void stopPlayback();

    /**
     * @brief Close the PCM stream pipe
     */
    void closePcmStream();
    
private:
    /**
     * @brief Initialize PCM playback pipe if not already open
     * @return true if pipe is ready
     */
    bool initPcmPipe();

    /**
     * @brief Play audio using system command
     * @param file_path Path to the audio file
     * @return true if playback successful
     */
    bool playWithSystemCommand(const std::string &file_path);
    
    /**
     * @brief Get file extension from path
     * @param file_path File path
     * @return File extension including dot (e.g., ".mp3", ".wav")
     */
    std::string getFileExtension(const std::string &file_path);
    
    /**
     * @brief Check if audio processes are running
     * @return true if aplay or mpg123 processes are running
     */
    bool checkAudioProcessesRunning() const;

    void* pcm_pipe_ = nullptr; // Using void* to avoid including <cstdio> in header if possible, or just use FILE*
};

} // namespace hhs_tts

#endif // HHS_TTS_AUDIO_PLAYER_HPP_