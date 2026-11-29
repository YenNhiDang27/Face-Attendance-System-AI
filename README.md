# Hệ thống Điểm danh Sinh viên Tự động bằng Nhận dạng Khuôn mặt (AI)

## Thông tin đồ án
- **Môn học:** Đồ án Cơ sở 2 - Ngành Công nghệ Thông tin
- **Sinh viên thực hiện:** Đặng Thị Yến Nhi
- **Đơn vị:** Khoa Công nghệ Thông tin, Trường Đại học Nam Cần Thơ

## Cấu trúc thư mục
- `app/`: Mã nguồn giao diện ứng dụng Demo (Streamlit / Web / Desktop)
- `data/`: Tập dữ liệu hình ảnh khuôn mặt (`raw` và `processed`)
- `docs/`: Đề cương (G1.1), tài liệu tổng quan phương pháp (G1.2) và báo cáo
- `models/`: Lưu trữ file trọng số sau huấn luyện (`.pt`, `.h5`)
- `notebooks/`: Các file Jupyter Notebook huấn luyện trên Google Colab
- `src/`: Mã nguồn xử lý lõi AI (phát hiện, nhận dạng, kết nối CSDL)

## Hướng dẫn cài đặt môi trường Local
```bash
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python src/test_env.py
**4. File `src/test_env.py`** (kiểm tra thư viện AI và Webcam):
```python
import cv2
import torch
from ultralytics import YOLO

print("PyTorch version:", torch.__version__)
print("CUDA available (GPU):", torch.cuda.is_available())

cap = cv2.VideoCapture(0)
if cap.isOpened():
    ret, frame = cap.read()
    print("Webcam san sang! Kich thuoc khung hinh:", frame.shape if ret else "Loi doc frame")
    cap.release()
else:
    print("Khong mo duoc Webcam! Kiem tra lai quyen Camera tren Windows.")