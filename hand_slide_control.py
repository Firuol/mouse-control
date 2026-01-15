import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import pyautogui
import numpy as np
import os
import subprocess
import platform
from collections import deque

# Configuration
PINCH_THRESHOLD = 0.05  # Distance threshold for pinch detection (normalized 0-1)
MOVEMENT_THRESHOLD = 0.08  # Minimum movement to trigger slide change (reduced for faster response)
COOLDOWN_FRAMES = 15  # Frames to wait before allowing next gesture (reduced for faster response)
GESTURE_MODE = 'zones'  # 'zones', 'vertical', 'horizontal', 'thumb'
SLIDE_METHOD = 'auto'  # 'auto', 'applescript', 'keyboard', 'spacebar'

# Zone configuration (for 'zones' mode)
ZONE_HOLD_TIME = 1  # Frames hand must stay in zone before triggering
ZONE_TOP_THRESHOLD = 0.3  # Top 30% of screen
ZONE_BOTTOM_THRESHOLD = 0.7  # Bottom 30% of screen (middle 40% is neutral)
ZONE_LEFT_THRESHOLD = 0.4  # Left 40% of screen
ZONE_RIGHT_THRESHOLD = 0.6  # Right 40% of screen (middle 20% is neutral)

class HandSlideController:
    def __init__(self):
        # Initialize MediaPipe Hand Landmarker
        model_path = os.path.join(os.path.dirname(__file__), 'hand_landmarker.task')
        base_options = python.BaseOptions(model_asset_path=model_path)
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            num_hands=1,
            min_hand_detection_confidence=0.7,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5
        )
        self.detector = vision.HandLandmarker.create_from_options(options)
        
        # Initialize camera with error handling
        self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            raise RuntimeError(
                "Failed to open camera. Please:\n"
                "1. Grant camera permissions: System Settings > Privacy & Security > Camera\n"
                "2. Make sure no other app is using the camera\n"
                "3. Try a different camera index (change 0 to 1 in the code)"
            )
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        
        # Track pinch gesture state
        self.is_pinched = False
        self.pinch_start_pos = None
        self.cooldown_counter = 0
        self.position_history = deque(maxlen=3)  # Reduced for faster detection
        self.last_gesture_time = 0
        
        # Track zone state (for zones mode)
        self.current_zone = None
        self.zone_hold_counter = 0
        self.last_zone_action = None
        
        # Disable pyautogui failsafe for smoother operation
        pyautogui.FAILSAFE = False
        
        # Detect active presentation app (macOS only)
        self.active_app = None
        if platform.system() == 'Darwin':
            self.active_app = self._detect_active_app()
        
    def get_pinch_distance(self, landmarks):
        """Calculate distance between thumb tip and index finger tip"""
        if landmarks and len(landmarks) > 8:
            # Thumb tip: landmark 4
            # Index finger tip: landmark 8
            thumb = landmarks[4]
            index = landmarks[8]
            
            # Calculate Euclidean distance
            dx = thumb.x - index.x
            dy = thumb.y - index.y
            distance = np.sqrt(dx*dx + dy*dy)
            
            return distance, (thumb.x, thumb.y), (index.x, index.y)
        return None, None, None
    
    def detect_pinch_gesture(self, landmarks):
        """Detect if thumb and index finger are pinched together"""
        distance, thumb_pos, index_pos = self.get_pinch_distance(landmarks)
        
        if distance is None:
            return False
        
        # Check if fingers are touching (distance below threshold)
        return distance < PINCH_THRESHOLD
    
    def detect_hand_zone(self, landmarks):
        """Detect which screen zone the hand is in"""
        if landmarks and len(landmarks) > 0:
            # Use wrist position (landmark 0) as hand center
            wrist = landmarks[0]
            x = wrist.x  # 0.0 (left) to 1.0 (right)
            y = wrist.y  # 0.0 (top) to 1.0 (bottom)
            
            # Determine horizontal zone
            if x < ZONE_LEFT_THRESHOLD:
                h_zone = 'left'
            elif x > ZONE_RIGHT_THRESHOLD:
                h_zone = 'right'
            else:
                h_zone = 'center'
            
            # Determine vertical zone
            if y < ZONE_TOP_THRESHOLD:
                v_zone = 'top'
            elif y > ZONE_BOTTOM_THRESHOLD:
                v_zone = 'bottom'
            else:
                v_zone = 'middle'
            
            # Combine zones
            # Top-right = Next slide
            # Top-left = Previous slide
            # Everything else = Neutral
            
            if v_zone == 'top':
                if h_zone == 'right':
                    return 'next'  # Top-right = Next slide
                elif h_zone == 'left':
                    return 'previous'  # Top-left = Previous slide
            
            return 'neutral'
        
        return None
    
    def detect_thumb_direction(self, landmarks):
        """Detect thumb direction (up/down) - fastest method"""
        if landmarks and len(landmarks) > 4:
            thumb_tip = landmarks[4]
            thumb_mcp = landmarks[2]  # Thumb MCP joint
            
            # Calculate vertical difference
            dy = thumb_mcp.y - thumb_tip.y  # Negative if thumb is up
            
            # Thumb is up if tip is significantly above MCP
            if dy > 0.08:  # Thumb pointing up
                return 'up'
            elif dy < -0.08:  # Thumb pointing down
                return 'down'
        
        return None
    
    def detect_pinch_movement(self, landmarks):
        """Detect movement direction while pinched"""
        if not self.is_pinched or len(self.position_history) < 2:
            return None
        
        # Get center position of pinch (average of thumb and index)
        distance, thumb_pos, index_pos = self.get_pinch_distance(landmarks)
        if thumb_pos is None or index_pos is None:
            return None
        
        current_center = ((thumb_pos[0] + index_pos[0]) / 2, (thumb_pos[1] + index_pos[1]) / 2)
        
        # Compare with starting position
        if self.pinch_start_pos is None:
            self.pinch_start_pos = current_center
            return None
        
        if GESTURE_MODE == 'vertical':
            # Vertical movement (up/down) - faster and more natural
            dy = current_center[1] - self.pinch_start_pos[1]
            
            if abs(dy) > MOVEMENT_THRESHOLD:
                if dy < 0:  # Moving up (y decreases upward)
                    return 'up'  # Next slide
                else:  # Moving down
                    return 'down'  # Previous slide
        
        elif GESTURE_MODE == 'horizontal':
            # Horizontal movement (left/right)
            dx = current_center[0] - self.pinch_start_pos[0]
            
            if abs(dx) > MOVEMENT_THRESHOLD:
                if dx > 0:
                    return 'right'  # Next slide
                else:
                    return 'left'  # Previous slide
        
        return None
    
    def _detect_active_app(self):
        """Detect which presentation app is currently active (macOS)"""
        try:
            script = '''
            tell application "System Events"
                set frontApp to name of first application process whose frontmost is true
                return frontApp
            end tell
            '''
            result = subprocess.run(
                ['osascript', '-e', script],
                capture_output=True,
                text=True,
                timeout=1
            )
            app_name = result.stdout.strip().lower()
            
            if 'keynote' in app_name:
                return 'keynote'
            elif 'powerpoint' in app_name or 'microsoft powerpoint' in app_name:
                return 'powerpoint'
            elif 'google' in app_name and 'slides' in app_name:
                return 'google_slides'
            elif 'prezi' in app_name:
                return 'prezi'
            return None
        except:
            return None
    
    def _advance_slide_applescript(self, app_name):
        """Use AppleScript to advance slide (most reliable on macOS)"""
        scripts = {
            'keynote': '''
                tell application "Keynote"
                    activate
                    tell application "System Events"
                        key code 124 -- Right arrow
                    end tell
                end tell
            ''',
            'powerpoint': '''
                tell application "Microsoft PowerPoint"
                    activate
                    tell application "System Events"
                        key code 124 -- Right arrow
                    end tell
                end tell
            ''',
            'google_slides': '''
                tell application "Google Chrome"
                    activate
                    tell application "System Events"
                        key code 124 -- Right arrow
                    end tell
                end tell
            '''
        }
        
        if app_name in scripts:
            try:
                subprocess.run(
                    ['osascript', '-e', scripts[app_name]],
                    timeout=0.5,
                    check=False
                )
                return True
            except:
                return False
        return False
    
    def _advance_slide_keyboard(self, method='right'):
        """Use keyboard input to advance slide"""
        if method == 'right':
            # Right arrow key - works with most presentation apps
            pyautogui.press('right')
        elif method == 'spacebar':
            # Spacebar - common in many presentation apps
            pyautogui.press('space')
        elif method == 'pagedown':
            # Page Down - alternative method
            pyautogui.press('pagedown')
        elif method == 'down':
            # Down arrow - some apps use this
            pyautogui.press('down')
        elif method == 'left':
            # Left arrow key - go to previous slide
            pyautogui.press('left')
        elif method == 'pageup':
            # Page Up - alternative for previous
            pyautogui.press('pageup')
        elif method == 'up':
            # Up arrow - some apps use this
            pyautogui.press('up')
    
    def _go_to_previous_slide_applescript(self, app_name):
        """Use AppleScript to go to previous slide (macOS)"""
        scripts = {
            'keynote': '''
                tell application "Keynote"
                    activate
                    tell application "System Events"
                        key code 123 -- Left arrow
                    end tell
                end tell
            ''',
            'powerpoint': '''
                tell application "Microsoft PowerPoint"
                    activate
                    tell application "System Events"
                        key code 123 -- Left arrow
                    end tell
                end tell
            ''',
            'google_slides': '''
                tell application "Google Chrome"
                    activate
                    tell application "System Events"
                        key code 123 -- Left arrow
                    end tell
                end tell
            '''
        }
        
        if app_name in scripts:
            try:
                subprocess.run(
                    ['osascript', '-e', scripts[app_name]],
                    timeout=0.5,
                    check=False
                )
                return True
            except:
                return False
        return False
    
    def advance_slide(self):
        """Advance slide using the best available method"""
        success = False
        
        if SLIDE_METHOD == 'applescript' or (SLIDE_METHOD == 'auto' and platform.system() == 'Darwin'):
            # Try AppleScript first if on macOS
            if self.active_app:
                success = self._advance_slide_applescript(self.active_app)
            
            # Fallback to keyboard if AppleScript fails
            if not success:
                self._advance_slide_keyboard('right')
                success = True
        elif SLIDE_METHOD == 'spacebar':
            self._advance_slide_keyboard('spacebar')
            success = True
        elif SLIDE_METHOD == 'keyboard':
            self._advance_slide_keyboard('right')
            success = True
        else:
            # Default: keyboard
            self._advance_slide_keyboard('right')
            success = True
        
        if success:
            method_used = f"{SLIDE_METHOD} ({self.active_app or 'keyboard'})"
            print(f"Next slide! [{method_used}]")
    
    def previous_slide(self):
        """Go to previous slide using the best available method"""
        success = False
        
        if SLIDE_METHOD == 'applescript' or (SLIDE_METHOD == 'auto' and platform.system() == 'Darwin'):
            # Try AppleScript first if on macOS
            if self.active_app:
                success = self._go_to_previous_slide_applescript(self.active_app)
            
            # Fallback to keyboard if AppleScript fails
            if not success:
                self._advance_slide_keyboard('left')
                success = True
        elif SLIDE_METHOD == 'keyboard':
            self._advance_slide_keyboard('left')
            success = True
        else:
            # Default: keyboard
            self._advance_slide_keyboard('left')
            success = True
        
        if success:
            method_used = f"{SLIDE_METHOD} ({self.active_app or 'keyboard'})"
            print(f"Previous slide! [{method_used}]")
    
    def run(self):
        print("Hand Slide Controller Started!")
        
        if GESTURE_MODE == 'zones':
            print("Gesture Mode: HAND POSITION ZONES (Most Reliable)")
            print("Move your hand to specific screen regions:")
            print("  - Top-RIGHT zone = Next slide")
            print("  - Top-LEFT zone = Previous slide")
            print(f"  - Hold hand in zone for {ZONE_HOLD_TIME} frames to trigger")
        elif GESTURE_MODE == 'thumb':
            print("Gesture Mode: THUMB DIRECTION (Fastest)")
            print("  - Thumb UP = Next slide")
            print("  - Thumb DOWN = Previous slide")
        elif GESTURE_MODE == 'vertical':
            print("Gesture Mode: VERTICAL MOVEMENT (Recommended)")
            print("Pinch thumb + index finger, then:")
            print("  - Move UP = Next slide")
            print("  - Move DOWN = Previous slide")
        else:
            print("Gesture Mode: HORIZONTAL MOVEMENT")
            print("Pinch thumb + index finger, then:")
            print("  - Move RIGHT = Next slide")
            print("  - Move LEFT = Previous slide")
        
        print("Press 'q' to quit")
        
        # Show detected app and method
        if self.active_app:
            print(f"Detected presentation app: {self.active_app.title()}")
        print(f"Slide control method: {SLIDE_METHOD}")
        
        # Test camera access
        ret, frame = self.cap.read()
        if not ret or frame is None:
            print("\nERROR: Cannot read from camera!")
            print("Please check:")
            print("1. Camera permissions: System Settings > Privacy & Security > Camera")
            print("2. Make sure Terminal/Python has camera access")
            print("3. Close other apps using the camera")
            self.cap.release()
            return
        
        while True:
            ret, frame = self.cap.read()
            if not ret or frame is None:
                print("Lost connection to camera")
                break
            
            # Flip frame horizontally for mirror effect
            frame = cv2.flip(frame, 1)
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            # Convert to MediaPipe Image
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
            
            # Process hand detection
            detection_result = self.detector.detect(mp_image)
            
            # Draw hand landmarks and process gestures
            if detection_result.hand_landmarks:
                for hand_landmarks in detection_result.hand_landmarks:
                    # Draw landmarks manually
                    h, w, _ = frame.shape
                    for landmark in hand_landmarks:
                        x = int(landmark.x * w)
                        y = int(landmark.y * h)
                        cv2.circle(frame, (x, y), 3, (0, 255, 0), -1)
                    
                    # Draw connections
                    connections = [
                        [0, 1], [1, 2], [2, 3], [3, 4],  # Thumb
                        [0, 5], [5, 6], [6, 7], [7, 8],  # Index
                        [0, 9], [9, 10], [10, 11], [11, 12],  # Middle
                        [0, 13], [13, 14], [14, 15], [15, 16],  # Ring
                        [0, 17], [17, 18], [18, 19], [19, 20],  # Pinky
                        [5, 9], [9, 13], [13, 17]  # Palm
                    ]
                    for connection in connections:
                        start_idx, end_idx = connection
                        if start_idx < len(hand_landmarks) and end_idx < len(hand_landmarks):
                            start = hand_landmarks[start_idx]
                            end = hand_landmarks[end_idx]
                            start_pt = (int(start.x * w), int(start.y * h))
                            end_pt = (int(end.x * w), int(end.y * h))
                            cv2.line(frame, start_pt, end_pt, (0, 255, 0), 2)
                    
                    # Gesture detection based on mode
                    if GESTURE_MODE == 'zones':
                        # Zone-based mode - move hand to specific screen regions
                        zone = self.detect_hand_zone(hand_landmarks)
                        
                        # Highlight wrist position
                        if len(hand_landmarks) > 0:
                            wrist = hand_landmarks[0]
                            wrist_pt = (int(wrist.x * w), int(wrist.y * h))
                            
                            # Color based on zone
                            if zone == 'next':
                                color = (0, 255, 0)  # Green for next
                            elif zone == 'previous':
                                color = (0, 0, 255)  # Red for previous
                            else:
                                color = (128, 128, 128)  # Gray for neutral
                            
                            cv2.circle(frame, wrist_pt, 15, color, -1)
                            cv2.circle(frame, wrist_pt, 20, color, 2)
                        
                        # Track zone hold time
                        if zone == self.current_zone:
                            self.zone_hold_counter += 1
                        else:
                            self.current_zone = zone
                            self.zone_hold_counter = 0
                        
                        # Trigger action if hand stays in zone long enough
                        if self.cooldown_counter > 0:
                            self.cooldown_counter -= 1
                        elif self.zone_hold_counter >= ZONE_HOLD_TIME:
                            if zone == 'next' and self.last_zone_action != 'next':
                                self.advance_slide()
                                self.cooldown_counter = COOLDOWN_FRAMES
                                self.last_zone_action = 'next'
                                self.zone_hold_counter = 0  # Reset counter
                            elif zone == 'previous' and self.last_zone_action != 'previous':
                                self.previous_slide()
                                self.cooldown_counter = COOLDOWN_FRAMES
                                self.last_zone_action = 'previous'
                                self.zone_hold_counter = 0  # Reset counter
                        
                        # Reset last action when leaving zones
                        if zone == 'neutral':
                            self.last_zone_action = None
                    
                    elif GESTURE_MODE == 'thumb':
                        # Thumb direction mode - fastest and most reliable
                        thumb_dir = self.detect_thumb_direction(hand_landmarks)
                        
                        # Highlight thumb
                        if len(hand_landmarks) > 4:
                            thumb = hand_landmarks[4]
                            thumb_pt = (int(thumb.x * w), int(thumb.y * h))
                            color = (0, 255, 0) if thumb_dir else (255, 255, 255)
                            cv2.circle(frame, thumb_pt, 10, color, -1)
                        
                        # Check cooldown and trigger action
                        if self.cooldown_counter > 0:
                            self.cooldown_counter -= 1
                        elif thumb_dir:
                            if thumb_dir == 'up':
                                self.advance_slide()
                                self.cooldown_counter = COOLDOWN_FRAMES
                            elif thumb_dir == 'down':
                                self.previous_slide()
                                self.cooldown_counter = COOLDOWN_FRAMES
                    
                    else:
                        # Pinch + movement mode (vertical or horizontal)
                        is_pinched_now = self.detect_pinch_gesture(hand_landmarks)
                        
                        # Highlight thumb and index finger when pinched
                        if is_pinched_now and len(hand_landmarks) > 8:
                            thumb = hand_landmarks[4]
                            index = hand_landmarks[8]
                            thumb_pt = (int(thumb.x * w), int(thumb.y * h))
                            index_pt = (int(index.x * w), int(index.y * h))
                            
                            # Draw larger circles for pinched fingers
                            cv2.circle(frame, thumb_pt, 8, (0, 0, 255), -1)
                            cv2.circle(frame, index_pt, 8, (0, 0, 255), -1)
                            cv2.line(frame, thumb_pt, index_pt, (0, 0, 255), 3)
                        
                        # Handle pinch state transitions
                        if is_pinched_now and not self.is_pinched:
                            # Just started pinching
                            self.is_pinched = True
                            distance, thumb_pos, index_pos = self.get_pinch_distance(hand_landmarks)
                            if thumb_pos and index_pos:
                                self.pinch_start_pos = ((thumb_pos[0] + index_pos[0]) / 2, 
                                                       (thumb_pos[1] + index_pos[1]) / 2)
                                self.position_history.clear()
                        
                        elif not is_pinched_now and self.is_pinched:
                            # Just released pinch - reset state
                            self.is_pinched = False
                            self.pinch_start_pos = None
                            self.position_history.clear()
                        
                        # Track movement while pinched
                        if self.is_pinched:
                            distance, thumb_pos, index_pos = self.get_pinch_distance(hand_landmarks)
                            if thumb_pos and index_pos:
                                center_pos = ((thumb_pos[0] + index_pos[0]) / 2, 
                                             (thumb_pos[1] + index_pos[1]) / 2)
                                self.position_history.append(center_pos)
                                
                                # Check cooldown
                                if self.cooldown_counter > 0:
                                    self.cooldown_counter -= 1
                                else:
                                    # Detect movement direction
                                    movement = self.detect_pinch_movement(hand_landmarks)
                                    if movement:
                                        if movement in ['right', 'up']:
                                            self.advance_slide()
                                            self.cooldown_counter = COOLDOWN_FRAMES
                                            self.pinch_start_pos = None  # Reset to prevent repeat
                                            self.position_history.clear()
                                        elif movement in ['left', 'down']:
                                            self.previous_slide()
                                            self.cooldown_counter = COOLDOWN_FRAMES
                                            self.pinch_start_pos = None  # Reset to prevent repeat
                                            self.position_history.clear()
            
            # Draw zones visualization (for zones mode)
            if GESTURE_MODE == 'zones':
                h, w, _ = frame.shape
                
                # Draw zone boundaries
                top_y = int(h * ZONE_TOP_THRESHOLD)
                bottom_y = int(h * ZONE_BOTTOM_THRESHOLD)
                left_x = int(w * ZONE_LEFT_THRESHOLD)
                right_x = int(w * ZONE_RIGHT_THRESHOLD)
                
                # Draw top zones
                cv2.rectangle(frame, (0, 0), (left_x, top_y), (0, 0, 255), 2)  # Top-left (Previous)
                cv2.rectangle(frame, (right_x, 0), (w, top_y), (0, 255, 0), 2)  # Top-right (Next)
                
                # Add labels
                cv2.putText(frame, "PREVIOUS", (10, top_y - 10), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
                cv2.putText(frame, "NEXT", (right_x + 10, top_y - 10), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                
                # Show current zone status
                if self.current_zone == 'next':
                    status_text = "Zone: NEXT (Hold to trigger)"
                    status_color = (0, 255, 0)
                elif self.current_zone == 'previous':
                    status_text = "Zone: PREVIOUS (Hold to trigger)"
                    status_color = (0, 0, 255)
                else:
                    status_text = "Move hand to top-left or top-right"
                    status_color = (255, 255, 255)
                
                cv2.putText(frame, status_text, 
                           (10, h - 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, status_color, 2)
                cv2.putText(frame, f"Hold time: {self.zone_hold_counter}/{ZONE_HOLD_TIME}", 
                           (10, h - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            
            # Display instructions based on gesture mode
            elif GESTURE_MODE == 'thumb':
                cv2.putText(frame, "Thumb UP = Next | DOWN = Previous", 
                           (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                cv2.putText(frame, "Mode: THUMB (Fastest)", 
                           (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            elif GESTURE_MODE == 'vertical':
                status_color = (0, 0, 255) if self.is_pinched else (0, 255, 0)
                status_text = "PINCHED - Move UP/DOWN" if self.is_pinched else "Pinch thumb + index finger"
                cv2.putText(frame, status_text, 
                           (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, status_color, 2)
                cv2.putText(frame, "UP = Next | DOWN = Previous", 
                           (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                cv2.putText(frame, "Mode: VERTICAL (Recommended)", 
                           (10, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            else:
                status_color = (0, 0, 255) if self.is_pinched else (0, 255, 0)
                status_text = "PINCHED - Move LEFT/RIGHT" if self.is_pinched else "Pinch thumb + index finger"
                cv2.putText(frame, status_text, 
                           (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, status_color, 2)
                cv2.putText(frame, "Right = Next | Left = Previous", 
                           (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            
            cv2.putText(frame, "Press 'q' to quit", 
                       (10, frame.shape[0] - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            
            # Show frame
            cv2.imshow('Hand Slide Controller', frame)
            
            # Exit on 'q' key
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
        
        # Cleanup
        self.cap.release()
        cv2.destroyAllWindows()
        self.detector.close()

if __name__ == "__main__":
    controller = HandSlideController()
    controller.run()

