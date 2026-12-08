import io
import os
import sys
import cv2
import time
import pandas as pd
import streamlit as st
from datetime import datetime

sys.path.append(os.path.join(os.path.dirname(__file__), "src"))
from face_engine import FaceAttendanceEngine
from database import AttendanceDB

st.set_page_config(
    page_title="Hệ thống Điểm danh Khuôn mặt AI",
    page_icon="🎓",
    layout="wide",
)


@st.cache_resource
def load_engine():
    return FaceAttendanceEngine(cosine_threshold=0.60)


@st.cache_resource
def load_db(server_name):
    return AttendanceDB(server=server_name, database="FaceAttendanceDB")


# --- SIDEBAR CAU HINH HE THONG ---
st.sidebar.title("⚙️ Cấu hình hệ thống")
server_name = st.sidebar.text_input("SQL Server Instance", value="localhost")
cosine_th = st.sidebar.slider(
    "Ngưỡng Cosine (Unknown Threshold)",
    min_value=0.40,
    max_value=0.85,
    value=0.60,
    step=0.02,
    help="Giá trị tối ưu từ G3.1 là 0.60 (FAR = 0% trên tập kiểm thử).",
)
confirm_frames_req = st.sidebar.slider(
    "Số khung hình xác nhận liên tiếp",
    min_value=1,
    max_value=8,
    value=3,
    help="Chống nhận nhầm thoáng qua trước khi ghi vào CSDL.",
)

# Khoi tao Engine va CSDL
try:
    engine = load_engine()
    engine.cosine_threshold = cosine_th
except Exception as e:
    st.error(f"Lỗi tải mô hình AI: {e}")
    st.stop()

try:
    db = load_db(server_name)
    db.test_connection()
    db.sync_students_from_pkl(engine.students_db)
    st.sidebar.success("Đã kết nối SQL Server: FaceAttendanceDB")
except Exception as e:
    st.sidebar.error("Chưa kết nối được SQL Server")
    st.error(
        f"Lỗi kết nối SQL Server (`{server_name}`): {e}\n\n"
        "Kiểm tra lại tên Server ở thanh bên trái (thử `.\\SQLEXPRESS01`, `.\\SQLEXPRESS` hoặc `localhost`) "
        "và đảm bảo đã chạy script tạo CSDL `FaceAttendanceDB` trong SSMS."
    )
    st.stop()

st.title("🎓 Hệ thống Điểm danh & Giám sát Hiện diện bằng Nhận dạng Khuôn mặt")
st.caption("Kiến trúc 2 giai đoạn: YOLOv8n (Phát hiện) + FaceNet InceptionResnetV1 512-D (Nhận dạng) + SQL Server")

tab1, tab2, tab3 = st.tabs([
    "📷 Điểm danh Thời gian thực",
    "🧑‍🎓 Đăng ký Sinh viên mới",
    "📊 Thống kê & Xuất Báo cáo",
])

# =========================================================
# TAB 1: DIEM DANH REAL-TIME QUA WEBCAM
# =========================================================
with tab1:
    col_left, col_right = st.columns([2, 1])

    with col_right:
        st.subheader("1. Quản lý buổi học")
        with st.expander("➕ Tạo buổi học mới"):
            new_subject = st.text_input("Tên môn học / Ca điểm danh", placeholder="VD: Trí tuệ nhân tạo - Ca sáng")
            if st.button("Tạo buổi học", use_container_width=True):
                if new_subject.strip():
                    db.create_session(new_subject.strip())
                    st.success("Đã tạo buổi học mới!")
                    st.rerun()
                else:
                    st.warning("Vui lòng nhập tên môn học.")

        sessions_df = db.get_sessions()
        if sessions_df.empty:
            st.warning("Chưa có buổi học nào. Hãy tạo buổi học mới ở trên.")
            st.stop()

        session_options = {
            f"Buổi #{row['MaBuoi']} - {row['TenMonHoc']} ({row['NgayHoc']})": int(row["MaBuoi"])
            for _, row in sessions_df.iterrows()
        }
        selected_label = st.selectbox("Chọn buổi điểm danh:", list(session_options.keys()))
        session_id = session_options[selected_label]

        run_cam = st.toggle("🟢 Bật Camera Điểm danh", value=False)
        st.divider()
        st.subheader("2. Danh sách đã điểm danh")
        status_placeholder = st.empty()
        table_placeholder = st.empty()

    with col_left:
        frame_placeholder = st.empty()
        if not run_cam:
            st.info("Bật công tắc **Bật Camera Điểm danh** ở cột bên phải để bắt đầu quét khuôn mặt.")
            report_now = db.get_attendance_report(session_id)
            table_placeholder.dataframe(
                report_now[report_now["Trạng thái"] == "Có mặt"][["Mã SV", "Họ và tên", "Thời gian điểm danh"]],
                use_container_width=True,
                hide_index=True,
            )
        else:
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if not cap.isOpened():
                st.error("Không mở được Webcam! Kiểm tra quyền Camera hoặc đóng các app đang dùng Camera.")
            else:
                marked_ids = db.get_marked_student_ids(session_id)
                confirm_counter = {}
                last_detections = []
                frame_idx = 0
                prev_time = time.time()

                # Hien thi bang ban dau
                report_now = db.get_attendance_report(session_id)
                table_placeholder.dataframe(
                    report_now[report_now["Trạng thái"] == "Có mặt"][["Mã SV", "Họ và tên", "Thời gian điểm danh"]],
                    use_container_width=True,
                    hide_index=True,
                )

                while run_cam:
                    ret, frame = cap.read()
                    if not ret:
                        st.warning("Mất tín hiệu Webcam.")
                        break

                    frame = cv2.flip(frame, 1)
                    frame_idx += 1

                    # Xu ly AI cach 1 khung hinh de tang FPS tren CPU laptop
                    if frame_idx % 2 == 1:
                        last_detections = engine.process_frame(frame)
                        seen_ids_in_frame = set()

                        for det in last_detections:
                            if det["is_known"]:
                                sid = det["student_id"]
                                seen_ids_in_frame.add(sid)
                                confirm_counter[sid] = confirm_counter.get(sid, 0) + 1

                                if confirm_counter[sid] >= confirm_frames_req and sid not in marked_ids:
                                    ok, msg = db.mark_attendance(session_id, sid, det["similarity"])
                                    marked_ids.add(sid)
                                    if ok:
                                        status_placeholder.success(
                                            f"✅ Đã điểm danh: **{sid} - {det['full_name']}** (Cosine: {det['similarity']:.2f})"
                                        )
                                        report_now = db.get_attendance_report(session_id)
                                        table_placeholder.dataframe(
                                            report_now[report_now["Trạng thái"] == "Có mặt"][
                                                ["Mã SV", "Họ và tên", "Thời gian điểm danh"]
                                            ],
                                            use_container_width=True,
                                            hide_index=True,
                                        )

                        # Reset bo dem cho nhung sinh vien khong con trong khung hinh
                        for sid in list(confirm_counter.keys()):
                            if sid not in seen_ids_in_frame:
                                confirm_counter[sid] = 0

                    # Ve khung ket qua len man hinh
                    for det in last_detections:
                        x1, y1, x2, y2 = det["bbox"]
                        sim = det["similarity"]
                        if det["is_known"]:
                            sid = det["student_id"]
                            tag = "DA DIEM DANH" if sid in marked_ids else f"Xac nhan {confirm_counter.get(sid, 0)}/{confirm_frames_req}"
                            color = (0, 200, 0)
                            label = f"{sid} ({sim:.2f}) - {tag}"
                        else:
                            color = (0, 0, 230)
                            label = f"Unknown ({sim:.2f})"

                        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
                        cv2.rectangle(frame, (x1, max(0, y1 - th - 10)), (x1 + tw + 6, y1), color, -1)
                        cv2.putText(
                            frame, label, (x1 + 3, max(15, y1 - 5)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2
                        )

                    curr_time = time.time()
                    fps = 1.0 / max(curr_time - prev_time, 1e-6)
                    prev_time = curr_time
                    cv2.putText(
                        frame, f"FPS: {fps:.1f} | Threshold: {engine.cosine_threshold:.2f}",
                        (15, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2
                    )

                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    frame_placeholder.image(frame_rgb, channels="RGB", use_container_width=True)

                cap.release()

# =========================================================
# TAB 2: DANG KY SINH VIEN MOI
# =========================================================
with tab2:
    c1, c2 = st.columns([1, 1.3])
    with c1:
        st.subheader("Thông tin sinh viên")
        reg_sid = st.text_input("Mã sinh viên *", placeholder="VD: DH23TIN05_02")
        reg_name = st.text_input("Họ và tên *", placeholder="VD: Nguyễn Văn A")
        reg_class = st.text_input("Lớp", value="DH23TIN05")
        num_samples = st.number_input("Số mẫu ảnh khuôn mặt cần thu", min_value=10, max_value=30, value=20)
        start_reg = st.button("📸 Bắt đầu quét khuôn mặt đăng ký", type="primary", use_container_width=True)

        st.divider()
        st.subheader("Danh sách sinh viên trong SQL Server")
        st.dataframe(db.get_all_students(), use_container_width=True, hide_index=True)

    with c2:
        reg_cam_placeholder = st.empty()
        reg_progress = st.progress(0)
        reg_status = st.empty()

        if start_reg:
            if not reg_sid.strip() or not reg_name.strip():
                st.error("Vui lòng nhập đầy đủ Mã sinh viên và Họ tên.")
            else:
                cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    st.error("Không mở được Webcam!")
                else:
                    embeddings = []
                    last_cap = 0.0
                    save_dir = os.path.join("data", "enrolled", reg_sid.strip())
                    os.makedirs(save_dir, exist_ok=True)
                    reg_status.info("Hãy nhìn thẳng vào camera và xoay nhẹ trái/phải...")

                    timeout_start = time.time()
                    while len(embeddings) < num_samples:
                        if time.time() - timeout_start > 40:
                            reg_status.warning("Quá thời gian thu mẫu (40s). Vui lòng thử lại ở nơi đủ sáng.")
                            break

                        ret, frame = cap.read()
                        if not ret:
                            break
                        frame = cv2.flip(frame, 1)
                        display = frame.copy()
                        boxes = engine.detect_faces(frame)

                        if boxes:
                            boxes.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
                            x1, y1, x2, y2, _ = boxes[0]
                            face_crop = frame[y1:y2, x1:x2]
                            sharp = engine.is_sharp(face_crop)
                            color = (0, 255, 0) if sharp else (0, 165, 255)
                            cv2.rectangle(display, (x1, y1), (x2, y2), color, 2)

                            if sharp and (time.time() - last_cap >= 0.25):
                                embeddings.append(engine.extract_embedding(face_crop))
                                cv2.imwrite(
                                    os.path.join(save_dir, f"sample_{len(embeddings):02d}.jpg"),
                                    cv2.resize(face_crop, (160, 160)),
                                )
                                last_cap = time.time()
                                reg_progress.progress(len(embeddings) / num_samples)

                        cv2.putText(
                            display, f"Samples: {len(embeddings)}/{num_samples}",
                            (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 0), 2
                        )
                        reg_cam_placeholder.image(
                            cv2.cvtColor(display, cv2.COLOR_BGR2RGB),
                            channels="RGB",
                            use_container_width=True,
                        )

                    cap.release()
                    if len(embeddings) >= num_samples:
                        engine.register_student(reg_sid.strip(), reg_name.strip(), embeddings)
                        db.upsert_student(reg_sid.strip(), reg_name.strip(), reg_class.strip())
                        reg_status.success(f"✅ Đăng ký thành công {reg_sid.strip()} - {reg_name.strip()}!")
                        time.sleep(1)
                        st.rerun()

# =========================================================
# TAB 3: THONG KE & XUAT BAO CAO EXCEL / CSV
# =========================================================
with tab3:
    sessions_df = db.get_sessions()
    if sessions_df.empty:
        st.info("Chưa có dữ liệu buổi học.")
    else:
        rep_options = {
            f"Buổi #{row['MaBuoi']} - {row['TenMonHoc']} ({row['NgayHoc']})": int(row["MaBuoi"])
            for _, row in sessions_df.iterrows()
        }
        rep_label = st.selectbox("Chọn buổi học cần xem báo cáo:", list(rep_options.keys()), key="rep_sel")
        rep_session_id = rep_options[rep_label]

        df_report = db.get_attendance_report(rep_session_id)
        total_sv = len(df_report)
        present_sv = int((df_report["Trạng thái"] == "Có mặt").sum())
        absent_sv = total_sv - present_sv
        rate = (present_sv / total_sv * 100) if total_sv > 0 else 0.0

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Tổng số sinh viên", total_sv)
        m2.metric("Có mặt", present_sv)
        m3.metric("Vắng mặt", absent_sv)
        m4.metric("Tỷ lệ chuyên cần", f"{rate:.1f}%")

        st.dataframe(df_report, use_container_width=True, hide_index=True)

        ts = datetime.now().strftime("%Y%m%d_%H%M")
        col_dl1, col_dl2 = st.columns(2)

        # Xuat Excel (.xlsx)
        excel_buf = io.BytesIO()
        with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
            df_report.to_excel(writer, index=False, sheet_name="DiemDanh")
        col_dl1.download_button(
            label="📥 Tải báo cáo Excel (.xlsx)",
            data=excel_buf.getvalue(),
            file_name=f"BaoCao_DiemDanh_Buoi{rep_session_id}_{ts}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

        # Xuat CSV (.csv) chuan UTF-8 BOM khong loi font tieng Viet khi mo bang Excel
        csv_bytes = df_report.to_csv(index=False).encode("utf-8-sig")
        col_dl2.download_button(
            label="📥 Tải báo cáo CSV (.csv)",
            data=csv_bytes,
            file_name=f"BaoCao_DiemDanh_Buoi{rep_session_id}_{ts}.csv",
            mime="text/csv",
            use_container_width=True,
        )