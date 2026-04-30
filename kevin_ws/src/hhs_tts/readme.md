# HHS TTS Package

ROS2 package for Text-to-Speech (TTS) audio playback functionality. Supports MP3 and WAV audio file playback.

## Features

- Play MP3 and WAV audio files
- ROS2 node with topic-based control
- Cross-platform support (Windows and Linux)
- Configurable audio file directory
- Command control (play, stop)

## Installation

### Dependencies

- ROS2 (Foxy or newer)
- Ubuntu audio utilities: `aplay` for WAV files, `mpg123` for MP3 files

### Ubuntu Audio Setup
```bash
# Install required audio utilities
sudo apt-get update
sudo apt-get install alsa-utils mpg123

# Test audio playback (optional)
aplay -l  # List audio devices
```

## Building

```bash
# In your ROS2 workspace
colcon build --packages-select hhs_tts
source install/setup.bash
```

## Usage

### 1. Prepare Audio Files

Place your audio files in the `audio_files` directory:
```bash
# Example structure
audio_files/
├── welcome.mp3
├── warning.wav
└── notification.mp3
```

### 2. Launch TTS Node

```bash
# Method 1: Using launch file
ros2 launch hhs_tts tts.launch.py

# Method 2: Direct node execution
ros2 run hhs_tts tts_node
```

### 3. Control Playback

#### Play Audio File
```bash
ros2 topic pub /tts/play std_msgs/msg/String "{data: 'welcome.wav'}"
```

#### Control Commands
```bash
# Stop current playback
ros2 topic pub /tts/command std_msgs/msg/String "{data: 'stop'}"

# Clear playback queue
ros2 topic pub /tts/command std_msgs/msg/String "{data: 'clear_queue'}"

# Get queue status
ros2 topic pub /tts/command std_msgs/msg/String "{data: 'queue_status'}"
```

### 4. Using Test Script

```bash
# Run test script
python3 test/test_play_audio.py
```

## Topics

### Subscribed Topics

- `/tts/play` (`std_msgs/String`): Play specified audio file (added to queue)
- `/tts/command` (`std_msgs/String`): Control commands

### Published Topics

- `/tts/status` (`std_msgs/String`): Playback status and queue information

### Parameters

- `audio_files_path` (string): Path to audio files directory (default: `./audio_files`)
- `default_volume` (int): Default volume level (0-100, default: 80)
- `max_queue_size` (int): Maximum queue size (default: 100)

## Audio File Requirements

- **Format**: MP3 (.mp3) or WAV (.wav)
- **Sample Rate**: 44100 Hz recommended
- **Bit Depth**: 16-bit recommended
- **Channels**: Mono or Stereo

## Platform Support

### Ubuntu Linux
- Uses ALSA (`aplay`) for WAV files
- Uses `mpg123` for MP3 playback
- Optimized for Ubuntu ROS2 environment

## Troubleshooting

### No Sound on Linux
```bash
# Check audio devices
aplay -l

# Test audio playback
aplay /usr/share/sounds/alsa/Front_Center.wav
```

### File Not Found
- Ensure audio files are in the correct directory
- Check file permissions

### MP3 Playback Issues on Linux
```bash
# Install mpg123 if not available
sudo apt-get install mpg123
```

## Development

### File Structure
```
hhs_tts/
├── CMakeLists.txt
├── package.xml
├── include/hhs_tts/audio_player.hpp
├── src/
│   ├── audio_player.cpp
│   └── tts_node.cpp
├── launch/tts.launch.py
├── config/tts_params.yaml
├── audio_files/README.md
└── test/test_play_audio.py
```

### Adding New Features

1. Extend `AudioPlayer` class for additional audio formats
2. Add new ROS2 services for advanced control
3. Implement volume control and audio effects

## License

Apache 2.0

## Author

Steven - HHS Medical Robotics Team