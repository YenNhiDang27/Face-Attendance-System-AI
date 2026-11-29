import cv2
import torch
from ultralytics import YOLO

print("PyTorch version:", torch.__version__)
print("CUDA available (Local GPU):", torch.cuda.is_available())

cap = cv2.VideoCapture(0)
if cap.isOpened():
    ret, frame = cap.read()
    print("Webcam hoat dong tot! Kich thuoc khung hinh:", frame.shape if ret else "Loi doc frame")
    cap.release()
else:
    print("Khong mo duoc Webcam! Hay kiem tra quyen truy cap Camera.")