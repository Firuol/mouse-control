# Hand Gesture Slide Controller

Control your slideshow presentations by swiping your hand in front of the webcam!

## Features

- Real-time hand detection using MediaPipe
- **Three gesture modes** for fast and reliable control:
  - **Thumb Direction** (Fastest): Thumb up = Next, Thumb down = Previous
  - **Vertical Movement** (Recommended): Pinch + move up/down
  - **Horizontal Movement**: Pinch + move left/right
- Visual feedback with hand landmarks overlay
- Configurable sensitivity and response time

## Installation

1. Install Python dependencies:
```bash
pip install -r requirements.txt
```

2. The hand landmarker model file (`hand_landmarker.task`) will be automatically downloaded when you first run the script, or you can download it manually:
```bash
curl -o hand_landmarker.task https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
```

## Usage

1. Open your slideshow presentation (PowerPoint, Keynote, Google Slides, etc.)
2. Run the script:
```bash
python hand_slide_control.py
```
3. Position yourself so your hand is visible in the webcam
4. Use gestures based on your selected mode:
   - **Thumb Mode** (default): Point thumb UP for next, DOWN for previous
   - **Vertical Mode**: Pinch thumb+index, move UP for next, DOWN for previous
   - **Horizontal Mode**: Pinch thumb+index, move RIGHT for next, LEFT for previous
5. Press 'q' to quit

## Configuration

Edit `hand_slide_control.py` to customize:

- `GESTURE_MODE`: Choose gesture method:
  - `'thumb'` (fastest): Just point thumb up/down - no pinching needed
  - `'vertical'` (recommended): Pinch + move up/down - natural arm movement
  - `'horizontal'`: Pinch + move left/right - original method
- `PINCH_THRESHOLD`: Distance threshold for pinch detection (default: 0.05)
- `MOVEMENT_THRESHOLD`: Minimum movement to trigger (default: 0.08, reduced for faster response)
- `COOLDOWN_FRAMES`: Delay between gestures (default: 15, reduced for faster response)
- `SLIDE_METHOD`: How to control slides:
  - `'auto'` (default): Automatically detects presentation app and uses best method
  - `'applescript'`: Uses AppleScript for macOS apps (most reliable)
  - `'keyboard'`: Uses keyboard shortcuts (arrow keys)
  - `'spacebar'`: Uses spacebar key

## How It Works

- Uses MediaPipe for robust hand tracking
- **Thumb Mode**: Detects thumb angle relative to hand (fastest, no pinching needed)
- **Vertical/Horizontal Modes**: Detects pinch gesture and tracks movement direction
- Optimized for speed: Reduced thresholds and cooldown for faster response
- Controls slides using:
  - **AppleScript** (macOS): Automatically detects Keynote, PowerPoint, Google Slides
  - **Keyboard shortcuts**: Falls back to arrow keys
  - **Auto mode**: Tries AppleScript first, then falls back to keyboard

## Performance Tips

- **Thumb mode** is fastest - no pinching required, instant detection
- **Vertical mode** is recommended - natural arm movement, faster than horizontal
- Reduce `MOVEMENT_THRESHOLD` for even faster response (but may trigger accidentally)
- Reduce `COOLDOWN_FRAMES` for rapid slide changes (default: 15 frames)

## Notes

- Make sure you have good lighting for best hand detection
- Keep your hand clearly visible in the frame
- The script uses a cooldown period to prevent accidental multiple triggers
- **macOS users**: For AppleScript method, grant Terminal accessibility permissions:
  - System Settings > Privacy & Security > Accessibility
  - Enable Terminal (or your IDE)

