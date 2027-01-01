# 🎓 SmartAttend AI — Hệ thống Điểm danh & Giám sát Hiện diện Thông minh

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Web%20Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![YOLOv8n](https://img.shields.io/badge/Detector-YOLOv8n-1D4ED8)](https://github.com/ultralytics/ultralytics)
[![FaceNet](https://img.shields.io/badge/Embedding-FaceNet%20512--D-0D9488)](https://github.com/timesler/facenet-pytorch)
[![SQL Server](https://img.shields.io/badge/Database-SQL%20Server%20(7%20Tables)-CC2927)](https://learn.microsoft.com/en-us/sql/)

> **Đồ án Cơ sở 2 — Ngành Công nghệ Thông tin**  
> **Trường Đại học Nam Cần Thơ — Khoa Công nghệ Thông tin**  
> **Sinh viên thực hiện:** Đặng Thị Yến Nhi — Lớp: `DH23TIN05`

---

## 📌 Tổng quan dự án

**SmartAttend AI** là hệ thống phần mềm điểm danh sinh viên tự động, không tiếp xúc và có khả năng kiểm toán minh bạch dành cho giảng đường đại học. Hệ thống kết hợp kiến trúc thị giác máy tính học sâu hai giai đoạn (**YOLOv8n + FaceNet InceptionResnetV1 512-D**) với cơ chế nhận dạng tập mở (*Open-Set Recognition*), mô-đun chống điểm danh hộ lai 3 lớp (**Hybrid Liveness Detection**), phân quyền bảo mật **RBAC** băm mật mã **PBKDF2-HMAC-SHA256**, cơ sở dữ liệu **Microsoft SQL Server (7 bảng chuẩn hóa 3NF)** và phiên bản trực tuyến đa thiết bị qua **WebRTC + Cloudflare Tunnel**.

---

## ✨ Tính năng nổi bật

- **Nhận dạng khuôn mặt tập mở (Open-Set Recognition):** Phát hiện đa tỷ lệ bằng `YOLOv8n` (`6,5 MB`) kết hợp trích xuất đặc trưng 512 chiều chuẩn hóa L2 từ `FaceNet` (`VGGFace2`), so khớp Cosine tại ngưỡng an toàn `τ = 0,60` (xác nhận `3` khung hình liên tiếp), chủ động từ chối người lạ (`Unknown`).
- **Đăng ký sinh viên tức thời không cần huấn luyện lại:** Lọc mờ tự động bằng phương sai Laplacian (`≥ 25,0`), thu `20` mẫu rõ nét để tạo vector tâm cụm 512-D lưu vào `models/students_embeddings.pkl` và đồng bộ bảng `SinhVien`.
- **Chống điểm danh hộ lai 3 lớp (Hybrid Liveness Detection):**
  - *Lớp 1 — Thử thách chủ động 2 bước:* 468 điểm mốc MediaPipe chọn ngẫu nhiên 1 động tác cơ mặt (`EAR` thích nghi chớp mắt / `MAR > 0,30` mở miệng) + 1 góc xoay 3D (`Yaw < 0,35` hoặc `> 0,65`) trong 12 giây (8 tổ hợp).
  - *Lớp 2 — Khóa danh tính liên tục:* Đối chiếu ngầm FaceNet xuyên suốt phiên thử thách để chặn hành vi tráo khuôn mặt giữa chừng.
  - *Lớp 3 — Giám sát thụ động:* Phát hiện phản chiếu lóa sáng màn hình điện thoại trên không gian màu `HSV` (`R_glare > 0,22` trong `12` khung) và sai phân chuyển động vi mô (`D_motion < 1,5`); tự động lưu ảnh bằng chứng và ghi bảng `CanhBaoGiaMao`.
- **Quản lý học phần N buổi & Khung giờ tự động:** Hỗ trợ 4 ca chuẩn (Sáng, Trưa, Chiều, Tối) và ca tùy chỉnh (`≥ 15` phút), tự động chia mốc **Đúng giờ** (`≤ 12,5%`), **Trễ** (`đến 41,67%`), **Vắng quá hạn** (`58,33%` còn lại) và **Đóng lớp**, kèm công tắc giả lập giờ kiểm thử.
- **Bảo mật RBAC, Duyệt Có phép (P) & Nhật ký kiểm toán (Audit Log):**
  - Cổng đăng nhập bắt buộc trước khi nạp AI; băm mật khẩu `PBKDF2-HMAC-SHA256` (`200.000` vòng + muối `16 byte`, so sánh hằng thời gian `hmac.compare_digest()`).
  - Phân tách 2 vai trò `ADMIN` và `GIANG_VIEN`; hỗ trợ duyệt thủ công trạng thái **Có phép (`P`)** kèm lý do bắt buộc, CRUD hồ sơ đồng bộ xóa 2 chiều `SQL Server ↔ .pkl`, lưu vết đầy đủ trong `NhatKyChinhSua` và xuất `AuditLog_[NgayGio].csv`.
- **Dashboard đa sắc 4 phân hệ & Xuất Excel 5 ký hiệu:** Biểu đồ Donut SVG, cột chồng tiến độ, sắp xếp **AlphaB tên tiếng Việt**, xuất tệp `.xlsx` 3 trang tính đủ 5 ký hiệu (`✔ Đúng giờ` | `● Trễ` | `P Có phép` | `✘ Vắng` | `- Chưa mở`) tách riêng `Có phép` khỏi ngưỡng cảnh báo cấm thi `> 50%` (theo QĐ 81/QĐ-ĐHNCT).
- **Truy cập trực tuyến đa thiết bị (WebRTC):** Hỗ trợ điện thoại Android/iOS và máy tính bảng dùng camera trình duyệt qua `app_web.py` + `cloudflared` HTTPS, bảo vệ đa luồng bằng `MODEL_LOCK`, cập nhật bảng không gián đoạn qua `@st.fragment(run_every=1.5)` và hỗ trợ `Cloudflare Realtime TURN`.

---

## 📊 Kết quả thực nghiệm & Đo hiệu năng phần cứng

| Hạng mục đánh giá | Thiết lập dữ liệu / Phần cứng | Kết quả định lượng |
| :--- | :--- | :--- |
| **Phát hiện khuôn mặt (`YOLOv8n`)** | Roboflow `300` ảnh gốc (70/15/15) → `720` ảnh (`630` train / `45` val / `45` test), 30 epochs trên GPU Tesla T4 | Precision `99,01%` • Recall `100,00%` • mAP@0,5 `100,00%` • mAP@0,5:0,95 `83,25%` • `9,0 ms/ảnh` |
| **Phân loại tập đóng (`FaceNet 512-D`)** | Pins Face Recognition (`1.710` mẫu: 10 lớp SV gồm `1.200` train / `180` val / `180` test + 5 lớp người lạ `150` test) | `SVM Linear` (`0,045 ms/mặt`) & `KNN Cosine` (`0,048 ms/mặt`) đạt `100,00%` Accuracy & Macro F1 |
| **Nhận dạng tập mở (`Cosine`)** | Quét 61 ngưỡng `[0,30; 0,90]` trên `180` mẫu SV & `150` mẫu người lạ | Tại `τ = 0,60`: **FAR = 0,00%** (`0/150`) • **FRR = 2,22%** (`176/180` = `97,78%` SV đúng) |
| **Đo hiệu năng CPU (`benchmark.py`)** | Laptop Windows CPU (`640 × 480`), đo thực tế bằng `benchmark.py` | Tổng nạp 1 lần: **`607,8 ms`** (`AI 427,7 ms` + `MediaPipe 180,1 ms`) • RAM RSS: **`673,5 MB`** (Liveness chỉ thêm **`+28,5 MB`**) |
| **Kiểm thử hệ thống** | Kiểm thử đơn vị + 15 kịch bản tích hợp hộp đen (`TC01`–`TC15`) | `7/7` ca khung giờ đạt chuẩn • `14/15` ca tích hợp đạt hoàn toàn (`TC12` cần TURN trên mạng 4G NAT đối xứng) |

---

## 🗂️ Cấu trúc thư mục dự án

```text
Face-Attendance-System-AI/
├── app.py                        # Ứng dụng chạy cục bộ phòng học (Webcam DirectShow)
├── app_web.py                    # Ứng dụng trực tuyến đa thiết bị (WebRTC + HTTPS)
├── benchmark.py                  # Kịch bản đo thời gian nạp, RAM RSS, độ trễ & FPS
├── requirements.txt              # Danh sách thư viện Python cần thiết
├── .gitignore                    # Chặn đẩy ảnh riêng tư (data/enrolled/, docs/spoof_logs/) & venv/
├── .streamlit/
│   └── config.toml               # Khóa giao diện nền sáng chuẩn #F3F6FC
├── src/                          # 8 mô-đun lõi tái sử dụng chung
│   ├── auth.py                   # Xác thực PBKDF2-HMAC-SHA256 & phân quyền RBAC
│   ├── admin_panel.py            # Tab 4: duyệt Có phép (P), CRUD đồng bộ .pkl & Audit Log
│   ├── face_engine.py            # YOLOv8n + FaceNet 512-D + lọc mờ Laplacian + Cosine
│   ├── liveness.py               # MediaPipe 468 điểm (EAR/MAR/Yaw 3D), khóa danh tính, HSV
│   ├── time_rules.py             # Quy tắc chia khung giờ tự động & đồng hồ giả lập
│   ├── report_exporter.py        # Sắp xếp AlphaB tiếng Việt & xuất Excel 5 ký hiệu
│   ├── ui_theme.py               # Giao diện đa sắc, KPI, Donut SVG, khung Face ID/HUD
│   └── database.py               # Quản trị SQL Server FaceAttendanceDB (7 bảng 3NF)
├── models/
│   ├── G2.3_yolov8n_baseline_best.pt   # Trọng số YOLOv8n (~6,5 MB)
│   ├── face_landmarker.task            # Trọng số MediaPipe 468 điểm (~3,7 MB)
│   └── students_embeddings.pkl         # Kho vector tâm cụm 512-D đồng bộ SQL
├── notebooks/                    # Notebook huấn luyện YOLOv8n & đánh giá nhận dạng tập mở
├── BaoCao/                       # Báo cáo Đồ án Cơ sở 2 hoàn chỉnh (chuẩn QĐ 309 & IEEE)
├── data/                         # Khung dữ liệu (data/enrolled/ lưu cục bộ, bị chặn bởi .gitignore)
└── docs/                         # Kết quả benchmark & tài liệu (spoof_logs/ bị chặn bởi .gitignore)
```

---

## ⚙️ Cài đặt & Khởi chạy

### 1. Yêu cầu hệ thống
- Windows 10/11, Python `3.10+`, RAM khuyến nghị `≥ 8 GB`.
- **Microsoft SQL Server** (`localhost`) đã tạo cơ sở dữ liệu `FaceAttendanceDB` (ứng dụng sẽ tự khởi tạo đủ **7 bảng** qua `ensure_schema()` khi chạy lần đầu) và **ODBC Driver 17/18 for SQL Server**.

### 2. Cài đặt môi trường ảo
```powershell
git clone [https://github.com/YenNhiDang27/Face-Attendance-System-AI.git](https://github.com/YenNhiDang27/Face-Attendance-System-AI.git)
cd Face-Attendance-System-AI
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Khởi chạy ở 3 chế độ

**Chế độ 1 — Vận hành cục bộ tại phòng học (`app.py`):**
```powershell
streamlit run app.py
```
Truy cập `http://localhost:8501`.

**Chế độ 2 — Triển khai trực tuyến đa thiết bị (`app_web.py` + Cloudflare Tunnel):**
```powershell
# Terminal 1 — Khóa IPv4 cố định
streamlit run app_web.py --server.address 127.0.0.1 --server.port 8501 --server.headless true

# Terminal 2 — Mở đường hầm mã hóa HTTPS
cloudflared tunnel --url [http://127.0.0.1:8501](http://127.0.0.1:8501)
```
*(Tùy chọn xuyên NAT trên mạng di động 4G/5G: đặt biến môi trường `$env:CLOUDFLARE_TURN_KEY_ID` và `$env:CLOUDFLARE_TURN_KEY_API_TOKEN` tại Terminal 1 trước khi chạy `app_web.py`.)*

**Chế độ 3 — Đo hiệu năng phần cứng (`benchmark.py`):**
```powershell
python benchmark.py
```

---

## 🔐 Tài khoản mặc định (Khởi tạo lần đầu)

Khi chạy lần đầu trên bảng `NguoiDung` trống, hệ thống tự động tạo 2 tài khoản đã băm bằng `PBKDF2-HMAC-SHA256`:

| Vai trò (`RBAC`) | Tên đăng nhập | Mật khẩu mặc định | Quyền hạn chính |
| :--- | :--- | :--- | :--- |
| **Quản trị viên (`ADMIN`)** | `admin` | `Admin123@` | Toàn quyền vận hành, xóa SV (đồng bộ `.pkl`), xóa buổi học, quản lý tài khoản & xem Audit Log |
| **Giảng viên (`GIANG_VIEN`)** | `giangvien` | `Giangvien123@` | Điểm danh, đăng ký SV, thống kê/xuất Excel, sửa SV, duyệt **Có phép (`P`)** & xem Audit Log |

> **Lưu ý bảo mật:** Khuyến nghị đổi mật khẩu mặc định ngay trên thanh Sidebar sau lần đăng nhập đầu tiên. Các thư mục ảnh khuôn mặt thật (`data/enrolled/`) và ảnh bằng chứng (`docs/spoof_logs/`) luôn được giữ cục bộ theo `.gitignore`, tuân thủ nguyên tắc bảo vệ dữ liệu cá nhân sinh trắc học theo Nghị định số 13/2023/NĐ-CP.
