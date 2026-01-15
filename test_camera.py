#!/usr/bin/env python3
"""Quick test to check if camera is accessible"""

import cv2
import sys

print("Testing camera access...")
cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("\n❌ Camera failed to open!")
    print("\nTo fix on macOS:")
    print("1. Open System Settings")
    print("2. Go to Privacy & Security > Camera")
    print("3. Enable Terminal (or your IDE)")
    print("4. Try running the script again")
    sys.exit(1)

print("✅ Camera opened successfully!")
ret, frame = cap.read()

if ret and frame is not None:
    print(f"✅ Camera is working! Frame size: {frame.shape}")
    print("You can now run hand_slide_control.py")
else:
    print("❌ Camera opened but cannot read frames")
    print("Make sure no other app is using the camera")

cap.release()


