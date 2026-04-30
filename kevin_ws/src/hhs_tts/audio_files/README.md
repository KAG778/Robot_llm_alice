# Audio Files Directory

Place your MP3 and WAV audio files in this directory.

The TTS node will look for audio files in this location when receiving playback requests.

## Supported Formats:
- .mp3 (MPEG Audio Layer III)
- .wav (Waveform Audio File Format)

## Example Usage:
1. Place your audio files here (e.g., "welcome.mp3", "warning.wav")
2. Send a ROS2 message to topic "/tts/play" with the filename as content
3. The TTS node will play the corresponding audio file

## Example ROS2 Command:
```bash
ros2 topic pub /tts/play std_msgs/msg/String "{data: 'welcome.mp3'}"
```