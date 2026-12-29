import os
import sys
import cv2
import time
import pandas as pd
import streamlit as st
from datetime import date, datetime, timedelta, time as dtime

sys.path.append(os.path.join(os.path.dirname(__file__), "src"))
from face_engine import FaceAttendanceEngine
from database import AttendanceDB
from liveness import LivenessDetector, ChallengeSession
from time_rules import (
    SESSION_PRESETS,
    calculate_attendance_windows,
    evaluate_attendance_status,
    format_rules_rows,
    parse_sql_date,
    parse_sql_time,
)
from report_exporter import (
    SYM_ONTIME,
    SYM_LATE,
    SYM_ABSENT,
    build_course_summary,
    export_course_excel,
    export_session_excel,
    sort_df_vietnamese_alpha,
    style_course_matrix_for_ui,
)

st.set_page_config(
    page_title="Hệ thống Điểm danh Khuôn mặt AI (Liveness + Khung Giờ + Tổng Hợp Môn)",
    page_icon="🛡️",
    layout="wide",
)


@st.cache_resource
def load_engine():
    return FaceAttendanceEngine(cosine_threshold=0.60)


@st.cache_resource
def load_liveness():
    return LivenessDetector()


@st.cache_resource
def load_db(server_name):
    return AttendanceDB(server=server_name, database="FaceAttendanceDB")


def get_eval_datetime(session_row, use_test_clock, test_time_val):
    if use_test_clock and test_time_val is not None:
        ngay_hoc = parse_sql_date(session_row.get("NgayHoc")) or date.today()
        return datetime.combine(ngay_hoc, test_time_val)
    return datetime.now()


def render_attendance_panel(
    db, session_id, session_row, course_row, table_placeholder, summary_placeholder, export_placeholder, btn_key
):
    """Cập nhật bảng danh sách đã quét + đếm Đúng giờ/Trễ/Vắng + nút Xuất Excel buổi học."""
    df_scanned = db.get_scanned_attendance(session_id)
    df_report = db.get_attendance_report(session_id)
    df_rules = pd.DataFrame(format_rules_rows(session_row))
    df_spoof = db.get_spoof_logs(session_id)

    table_placeholder.dataframe(
        df_scanned[["Mã SV", "Họ và tên", "Trạng thái", "Thời gian điểm danh", "Ghi chú"]],
        use_container_width=True,
        hide_index=True,
    )

    on_time_cnt = int(df_report["Trạng thái"].isin(["Đúng giờ", "Có mặt"]).sum())
    late_cnt = int((df_report["Trạng thái"] == "Trễ").sum())
    absent_scanned_cnt = int((df_scanned["Trạng thái"] == "Vắng").sum()) if not df_scanned.empty else 0
    absent_total_cnt = int(df_report["Trạng thái"].isin(["Vắng", "Vắng mặt"]).sum())
    not_scanned_cnt = max(0, absent_total_cnt - absent_scanned_cnt)

    with summary_placeholder.container():
        st.markdown("**Ghi nhận theo khung điều kiện điểm danh:**")
        k1, k2, k3 = st.columns(3)
        k1.metric("Đúng giờ", on_time_cnt)
        k2.metric("Trễ", late_cnt)
        k3.metric("Vắng", absent_total_cnt)
        st.caption(
            f"Mục Vắng gồm **{absent_scanned_cnt}** SV quét sau hạn trễ + **{not_scanned_cnt}** SV chưa quét "
            f"(Tổng lớp: **{len(df_report)}** SV)."
        )
        st.dataframe(df_rules, use_container_width=True, hide_index=True)

    # Nút xuất Excel ngay cho 1 buổi học (đặt ngoài vòng lặp camera hoặc tạo lại theo key mới)
    if export_placeholder is not None:
        excel_bytes = export_session_excel(session_row, df_report, df_rules, df_spoof, course_row=course_row)
        so_buoi = session_row.get("SoThuTuBuoi")
        b_tag = f"Buoi{int(so_buoi)}" if pd.notna(so_buoi) else f"MaBuoi{session_id}"
        export_placeholder.download_button(
            label="📥 Xuất Excel thống kê buổi học này (.xlsx)",
            data=excel_bytes,
            file_name=f"ThongKe_{b_tag}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            key=btn_key,
        )


def render_phase_banner(banner_placeholder, session_row, eval_dt, is_test_mode):
    _, note, is_open, phase = evaluate_attendance_status(session_row, eval_dt)
    clock_str = eval_dt.strftime("%H:%M:%S %d/%m/%Y")
    tag = " *(Giờ kiểm thử)*" if is_test_mode else " *(Thời gian thực)*"

    if phase == "ON_TIME":
        banner_placeholder.success(f"🟢 **{clock_str}**{tag} — Khung **ĐÚNG GIỜ**: {note}")
    elif phase == "LATE":
        banner_placeholder.warning(f"🟠 **{clock_str}**{tag} — Khung **TRỄ**: {note}")
    elif phase == "ABSENT":
        banner_placeholder.error(
            f"🔴 **{clock_str}**{tag} — Khung **VẮNG**: {note} *(quét lúc này vẫn lưu vào CSDL là Vắng)*"
        )
    elif phase == "CLOSED":
        banner_placeholder.error(f"⛔ **{clock_str}**{tag} — **ĐÃ ĐÓNG LỚP**: {note}.")
    elif phase == "NOT_STARTED":
        banner_placeholder.info(f"⏳ **{clock_str}**{tag} — {note}.")
    else:
        banner_placeholder.info(f"ℹ️ **{clock_str}**{tag} — {note}.")
    return is_open, phase


# --- SIDEBAR CẤU HÌNH HỆ THỐNG ---
st.sidebar.title("⚙️ Cấu hình hệ thống")
server_name = st.sidebar.text_input("SQL Server Instance", value="localhost")
cosine_th = st.sidebar.slider(
    "Ngưỡng Cosine (Unknown Threshold)",
    min_value=0.40,
    max_value=0.85,
    value=0.60,
    step=0.02,
    help="Giá trị tối ưu là 0.60 (FAR = 0% trên tập kiểm thử).",
)
confirm_frames_req = st.sidebar.slider(
    "Số khung hình xác nhận ban đầu",
    min_value=1,
    max_value=6,
    value=3,
)

st.sidebar.divider()
st.sidebar.subheader("🛡️ Chống điểm danh hộ (Liveness)")
enable_liveness = st.sidebar.toggle("Bắt buộc xác thực thực thể sống", value=True)
liveness_steps = st.sidebar.radio("Số bước thử thách ngẫu nhiên", options=[2, 1], index=0, horizontal=True)
liveness_timeout = st.sidebar.slider("Thời gian hoàn thành thử thách (giây)", min_value=6, max_value=20, value=12)

st.sidebar.divider()
st.sidebar.subheader("🕒 Kiểm thử khung giờ")
use_test_clock = st.sidebar.toggle(
    "Giả lập giờ quét (chỉ để test/demo)",
    value=False,
    help="Tắt để dùng giờ thực của máy tính. Bật nếu muốn demo Đúng giờ / Trễ / Vắng / Đóng lớp.",
)
test_time_val = None
if use_test_clock:
    test_time_val = st.sidebar.time_input("Chọn giờ giả lập:", value=dtime(8, 15), step=60)

# Khởi tạo Engine, Liveness và CSDL
try:
    engine = load_engine()
    engine.cosine_threshold = cosine_th
except Exception as e:
    st.error(f"Lỗi tải mô hình AI: {e}")
    st.stop()

liveness_detector = None
if enable_liveness:
    try:
        liveness_detector = load_liveness()
    except Exception as e:
        st.error(f"Lỗi khởi tạo MediaPipe Liveness: {e}")
        st.stop()

try:
    db = load_db(server_name)
    db.test_connection()
    db.sync_students_from_pkl(engine.students_db)
    st.sidebar.success("Đã kết nối SQL Server: FaceAttendanceDB")
except Exception as e:
    st.sidebar.error("Chưa kết nối được SQL Server")
    st.error(f"Lỗi kết nối SQL Server (`{server_name}`): {e}")
    st.stop()

st.title("🛡️ Hệ thống Điểm danh & Giám sát Hiện diện Thông minh")
st.caption(
    "YOLOv8n + FaceNet 512-D + Hybrid Liveness + Quản lý Môn học (10 buổi) & Khung giờ (Đúng giờ / Trễ / Vắng) + SQL Server"
)

tab1, tab2, tab3 = st.tabs([
    "📷 Điểm danh Thời gian thực",
    "🧑‍🎓 Đăng ký Sinh viên mới",
    "📊 Thống kê Buổi học & Tổng hợp Môn học",
])

# =========================================================
# TAB 1: ĐIỂM DANH REAL-TIME (KHUNG MÔN HỌC -> KHUNG BUỔI HỌC)
# =========================================================
with tab1:
    col_left, col_right = st.columns([1.8, 1.2])

    with col_right:
        st.subheader("1. Quản lý Môn học & Buổi học")

        # --- KHUNG TẠO MÔN HỌC (VD: Trí tuệ nhân tạo, 01/03/2026 - 01/06/2026, 10 buổi) ---
        with st.expander("➕ Tạo khung Môn học mới (VD: 10 buổi học)"):
            c_ten_mon = st.text_input("Tên môn học *", placeholder="VD: Trí tuệ nhân tạo", key="new_course_name")
            cc1, cc2 = st.columns(2)
            c_ngay_bd = cc1.date_input("Ngày bắt đầu môn", value=date.today(), key="new_course_start")
            c_ngay_kt = cc2.date_input(
                "Ngày kết thúc môn",
                value=date.today() + timedelta(days=90),
                key="new_course_end",
            )
            c_so_buoi = st.number_input("Tổng số buổi học của môn", min_value=1, max_value=30, value=10, step=1)
            if st.button("Tạo khung Môn học", type="primary", use_container_width=True):
                if not c_ten_mon.strip():
                    st.warning("Vui lòng nhập tên môn học.")
                elif c_ngay_kt < c_ngay_bd:
                    st.error("Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu.")
                else:
                    db.create_course(c_ten_mon.strip(), c_ngay_bd, c_ngay_kt, int(c_so_buoi))
                    st.success(f"Đã tạo môn **{c_ten_mon.strip()}** ({int(c_so_buoi)} buổi)!")
                    st.rerun()

        courses_df = db.get_courses()
        selected_course_row = None
        selected_course_id = None

        if not courses_df.empty:
            course_options = {}
            course_map = {}
            for _, crow in courses_df.iterrows():
                cid = int(crow["MaMon"])
                dbd = parse_sql_date(crow["NgayBatDau"])
                dkt = parse_sql_date(crow["NgayKetThuc"])
                lbl = (
                    f"{crow['TenMonHoc']} ({int(crow['SoBuoiDaTao'])}/{int(crow['TongSoBuoi'])} buổi | "
                    f"{dbd.strftime('%d/%m/%Y') if dbd else '-'}–{dkt.strftime('%d/%m/%Y') if dkt else '-'})"
                )
                course_options[lbl] = cid
                course_map[cid] = crow.to_dict()

            sel_course_lbl = st.selectbox("Chọn Môn học:", list(course_options.keys()), key="tab1_course_sel")
            selected_course_id = course_options[sel_course_lbl]
            selected_course_row = course_map[selected_course_id]

            # --- KHUNG NHỎ TẠO BUỔI ĐIỂM DANH CHO MÔN ĐÃ CHỌN ---
            total_b = int(selected_course_row["TongSoBuoi"])
            next_order = db.get_next_session_number(selected_course_id, total_b)

            if next_order is None:
                st.success(
                    f"✅ Đã tạo đủ **{total_b}/{total_b} buổi** cho môn **{selected_course_row['TenMonHoc']}**. "
                    "Vào **Tab 3** để xuất file Excel tổng hợp môn học!"
                )
            else:
                with st.expander(
                    f"➕ Mở buổi điểm danh mới (Gợi ý: Buổi {next_order}/{total_b})",
                    expanded=(int(selected_course_row["SoBuoiDaTao"]) == 0),
                ):
                    c_ord, c_date = st.columns([0.8, 1.2])
                    so_buoi_chon = c_ord.number_input(
                        "Buổi số",
                        min_value=1,
                        max_value=total_b,
                        value=next_order,
                        step=1,
                        key=f"ord_{selected_course_id}",
                    )
                    ngay_hoc_new = c_date.date_input("Ngày học", value=date.today(), key=f"dt_{selected_course_id}")

                    c_bd_mon = parse_sql_date(selected_course_row["NgayBatDau"])
                    c_kt_mon = parse_sql_date(selected_course_row["NgayKetThuc"])
                    if c_bd_mon and c_kt_mon and not (c_bd_mon <= ngay_hoc_new <= c_kt_mon):
                        st.caption(
                            f"⚠️ Lưu ý: Ngày chọn đang ngoài khung môn học "
                            f"({c_bd_mon.strftime('%d/%m/%Y')} – {c_kt_mon.strftime('%d/%m/%Y')})."
                        )

                    preset_label = st.selectbox(
                        "Ca học",
                        list(SESSION_PRESETS.keys()),
                        key=f"preset_{selected_course_id}",
                    )
                    def_start, def_end, ca_hoc_name = SESSION_PRESETS[preset_label]
                    c_t1, c_t2 = st.columns(2)
                    gio_bd_new = c_t1.time_input(
                        "Giờ bắt đầu",
                        value=def_start,
                        step=60,
                        key=f"st_{selected_course_id}_{ca_hoc_name}",
                    )
                    gio_kt_new = c_t2.time_input(
                        "Giờ kết thúc",
                        value=def_end,
                        step=60,
                        key=f"en_{selected_course_id}_{ca_hoc_name}",
                    )

                    calc_win = None
                    try:
                        calc_win = calculate_attendance_windows(gio_bd_new, gio_kt_new, ngay_hoc_new)
                        st.caption(
                            f"Khung tự động ({calc_win['total_min']}p): "
                            f"🟢 Đúng giờ ≤ **{calc_win['on_time_end'].strftime('%H:%M')}** | "
                            f"🟠 Trễ đến **{calc_win['late_end'].strftime('%H:%M')}** | "
                            f"🔴 Vắng sau **{calc_win['late_end'].strftime('%H:%M')}**"
                        )
                    except ValueError as ve:
                        st.error(str(ve))

                    if st.button("Tạo buổi điểm danh", use_container_width=True, disabled=(calc_win is None)):
                        try:
                            db.create_session(
                                subject_name=f"{selected_course_row['TenMonHoc']} - Buổi {int(so_buoi_chon)}",
                                ngay_hoc=ngay_hoc_new,
                                ca_hoc=ca_hoc_name,
                                start_t=calc_win["start_time"],
                                end_t=calc_win["end_time"],
                                on_time_end_t=calc_win["on_time_end"],
                                late_end_t=calc_win["late_end"],
                                total_min=calc_win["total_min"],
                                course_id=selected_course_id,
                                session_order=int(so_buoi_chon),
                            )
                            st.success(f"Đã mở **Buổi {int(so_buoi_chon)}/{total_b}**!")
                            st.rerun()
                        except ValueError as ve:
                            st.error(str(ve))

            sessions_df = db.get_sessions(course_id=selected_course_id)
        else:
            st.info("Hãy bấm **➕ Tạo khung Môn học mới** ở trên (ví dụ: Trí tuệ nhân tạo - 10 buổi) để bắt đầu.")
            sessions_df = db.get_sessions()

        if sessions_df.empty:
            st.warning("Môn học này chưa có buổi điểm danh nào. Hãy mở **Buổi 1** ở khung trên.")
            st.stop()

        session_options = {}
        session_map = {}
        for _, row in sessions_df.iterrows():
            sid_int = int(row["MaBuoi"])
            ts_bd = parse_sql_time(row.get("GioBatDauLop"))
            ts_kt = parse_sql_time(row.get("GioKetThuc"))
            ng = parse_sql_date(row.get("NgayHoc"))
            ng_str = ng.strftime("%d/%m/%Y") if ng else str(row.get("NgayHoc"))
            ca_str = row.get("CaHoc") if pd.notna(row.get("CaHoc")) else ""
            ord_s = f"Buổi {int(row['SoThuTuBuoi'])}" if pd.notna(row.get("SoThuTuBuoi")) else f"Buổi #{sid_int}"
            if ts_bd and ts_kt:
                lbl = f"{ord_s} | {ca_str} {ts_bd.strftime('%H:%M')}–{ts_kt.strftime('%H:%M')} ({ng_str})"
            else:
                lbl = f"{ord_s} - {row['TenMonHoc']} ({ng_str})"
            session_options[lbl] = sid_int
            session_map[sid_int] = row.to_dict()

        # Mặc định chọn buổi mới nhất vừa tạo
        default_idx = len(session_options) - 1 if selected_course_id is not None else 0
        selected_label = st.selectbox(
            "Chọn buổi điểm danh:",
            list(session_options.keys()),
            index=default_idx,
            key="tab1_sess_sel",
        )
        session_id = session_options[selected_label]
        session_row = session_map[session_id]

        run_cam = st.toggle("🟢 Bật Camera Điểm danh", value=False)
        challenge_box = st.empty()
        status_placeholder = st.empty()
        st.divider()
        st.subheader("2. Danh sách đã điểm danh")
        table_placeholder = st.empty()
        summary_placeholder = st.empty()
        export_session_placeholder = st.empty()

    with col_left:
        phase_banner_placeholder = st.empty()
        eval_dt_now = get_eval_datetime(session_row, use_test_clock, test_time_val)
        is_session_open, session_phase = render_phase_banner(
            phase_banner_placeholder, session_row, eval_dt_now, use_test_clock
        )

        frame_placeholder = st.empty()
        render_attendance_panel(
            db,
            session_id,
            session_row,
            selected_course_row,
            table_placeholder,
            summary_placeholder,
            export_session_placeholder,
            btn_key=f"dl_sess_init_{session_id}",
        )

        if not run_cam:
            if is_session_open:
                st.info(
                    "Bật công tắc **Bật Camera Điểm danh** ở cột bên phải. "
                    "Sau khi quét xong, bấm **📥 Xuất Excel thống kê buổi học này (.xlsx)** ngay dưới bảng."
                )
            else:
                st.warning("Buổi học hiện không nằm trong khung giờ mở lớp. Bạn có thể chọn buổi khác hoặc bật Giả lập giờ để test.")
        else:
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if not cap.isOpened():
                st.error("Không mở được Webcam! Kiểm tra quyền Camera hoặc đóng các app đang dùng Camera.")
            else:
                os.makedirs(os.path.join("docs", "spoof_logs"), exist_ok=True)
                marked_status_map = db.get_marked_status_map(session_id)
                confirm_counter = {}
                last_detections = []
                active_challenge = None
                cooldown_until = 0.0
                frame_idx = 0
                prev_time = time.time()
                last_banner_refresh = 0.0
                update_ver = 0

                while run_cam:
                    ret, frame = cap.read()
                    if not ret:
                        st.warning("Mất tín hiệu Webcam.")
                        break

                    frame = cv2.flip(frame, 1)
                    frame_idx += 1
                    now_mono = time.time()
                    eval_dt = get_eval_datetime(session_row, use_test_clock, test_time_val)

                    if now_mono - last_banner_refresh >= 1.0:
                        is_session_open, session_phase = render_phase_banner(
                            phase_banner_placeholder, session_row, eval_dt, use_test_clock
                        )
                        last_banner_refresh = now_mono

                    if not is_session_open and active_challenge is not None:
                        active_challenge = None
                        challenge_box.empty()

                    if frame_idx % 2 == 1:
                        last_detections = engine.process_frame(frame)

                        if is_session_open and active_challenge is None and now_mono >= cooldown_until:
                            seen_ids = set()
                            for det in last_detections:
                                if det["is_known"]:
                                    sid = det["student_id"]
                                    seen_ids.add(sid)
                                    confirm_counter[sid] = confirm_counter.get(sid, 0) + 1

                                    if confirm_counter[sid] >= confirm_frames_req and sid not in marked_status_map:
                                        if not enable_liveness:
                                            tr_thai, note_txt, can_write, _ = evaluate_attendance_status(
                                                session_row, eval_dt
                                            )
                                            if can_write:
                                                if use_test_clock:
                                                    note_txt = f"{note_txt} [Kiểm thử]"
                                                ok, _ = db.mark_attendance(
                                                    session_id,
                                                    sid,
                                                    det["similarity"],
                                                    trang_thai=tr_thai,
                                                    auth_method="Khuôn mặt (Không Liveness)",
                                                    note=note_txt,
                                                    scanned_at=eval_dt if use_test_clock else None,
                                                )
                                                marked_status_map[sid] = tr_thai
                                                if ok:
                                                    update_ver += 1
                                                    if tr_thai == "Đúng giờ":
                                                        status_placeholder.success(f"✅ **{sid} - {det['full_name']}**: {note_txt}")
                                                    elif tr_thai == "Trễ":
                                                        status_placeholder.warning(f"🟠 **{sid} - {det['full_name']}**: {note_txt}")
                                                    else:
                                                        status_placeholder.error(f"🔴 **{sid} - {det['full_name']}**: {note_txt}")
                                                    render_attendance_panel(
                                                        db,
                                                        session_id,
                                                        session_row,
                                                        selected_course_row,
                                                        table_placeholder,
                                                        summary_placeholder,
                                                        export_session_placeholder,
                                                        btn_key=f"dl_sess_live_{session_id}_{update_ver}",
                                                    )
                                            else:
                                                status_placeholder.error(f"⛔ {note_txt}")
                                        else:
                                            active_challenge = ChallengeSession(
                                                student_id=sid,
                                                full_name=det["full_name"],
                                                initial_similarity=det["similarity"],
                                                num_steps=liveness_steps,
                                                timeout_sec=float(liveness_timeout),
                                            )
                                            confirm_counter[sid] = 0
                                            break

                            for sid in list(confirm_counter.keys()):
                                if sid not in seen_ids:
                                    confirm_counter[sid] = 0

                    banner_ascii = ""
                    if active_challenge is not None:
                        target_det = None
                        if last_detections:
                            target_det = max(
                                last_detections,
                                key=lambda d: (d["bbox"][2] - d["bbox"][0]) * (d["bbox"][3] - d["bbox"][1]),
                            )

                        if target_det is None:
                            if now_mono - active_challenge.last_seen_time > 1.8:
                                challenge_box.warning("⚠️ Mất khuôn mặt trong quá trình xác thực. Phiên đã hủy.")
                                active_challenge = None
                        else:
                            identity_tampered = False
                            if frame_idx % 2 == 1:
                                is_turning = active_challenge.current_action in ("TURN_LEFT", "TURN_RIGHT")
                                min_lock_sim = max(0.42, engine.cosine_threshold - (0.18 if is_turning else 0.10))
                                same_person_score = (
                                    target_det["similarity"]
                                    if target_det["student_id"] == active_challenge.student_id
                                    else 0.0
                                )
                                if target_det["is_known"] and target_det["student_id"] != active_challenge.student_id:
                                    identity_tampered = True
                                elif (not is_turning) and same_person_score < min_lock_sim:
                                    identity_tampered = True

                            if identity_tampered:
                                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                                ev_path = os.path.join("docs", "spoof_logs", f"swap_{active_challenge.student_id}_{ts}.jpg")
                                cv2.imwrite(ev_path, frame)
                                reason = "Phát hiện nghi ngờ tráo khuôn mặt trong lúc xác thực Liveness"
                                db.log_spoof_attempt(session_id, active_challenge.student_id, reason, ev_path)
                                status_placeholder.error(f"🚨 CẢNH BÁO GIẢ MẠO ({active_challenge.student_id}): {reason}")
                                challenge_box.empty()
                                active_challenge = None
                                cooldown_until = now_mono + 2.5
                            else:
                                metrics = liveness_detector.compute_metrics(frame, target_det["bbox"])
                                state, reason = active_challenge.update(metrics)

                                if state == "PASSED":
                                    tr_thai, note_txt, can_write, _ = evaluate_attendance_status(session_row, eval_dt)
                                    challenge_box.empty()
                                    if not can_write:
                                        status_placeholder.error(f"⛔ Không thể ghi nhận ({active_challenge.student_id}): {note_txt}")
                                    else:
                                        if use_test_clock:
                                            note_txt = f"{note_txt} [Kiểm thử]"
                                        auth_tag = f"Liveness {liveness_steps} bước ({'+'.join(active_challenge.steps)})"
                                        ok, _ = db.mark_attendance(
                                            session_id,
                                            active_challenge.student_id,
                                            active_challenge.initial_similarity,
                                            trang_thai=tr_thai,
                                            auth_method=auth_tag,
                                            note=note_txt,
                                            scanned_at=eval_dt if use_test_clock else None,
                                        )
                                        marked_status_map[active_challenge.student_id] = tr_thai
                                        if ok:
                                            update_ver += 1
                                            msg_head = (
                                                f"**{active_challenge.student_id} - {active_challenge.full_name}** "
                                                f"(Cosine: {active_challenge.initial_similarity:.2f}) — **{tr_thai}** ({note_txt})"
                                            )
                                            if tr_thai == "Đúng giờ":
                                                status_placeholder.success(f"✅ {msg_head}")
                                            elif tr_thai == "Trễ":
                                                status_placeholder.warning(f"🟠 {msg_head}")
                                            else:
                                                status_placeholder.error(f"🔴 {msg_head}")
                                            render_attendance_panel(
                                                db,
                                                session_id,
                                                session_row,
                                                selected_course_row,
                                                table_placeholder,
                                                summary_placeholder,
                                                export_session_placeholder,
                                                btn_key=f"dl_sess_live_{session_id}_{update_ver}",
                                            )
                                    active_challenge = None
                                    cooldown_until = now_mono + 1.5

                                elif state == "FAILED":
                                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                                    ev_path = os.path.join("docs", "spoof_logs", f"spoof_{active_challenge.student_id}_{ts}.jpg")
                                    cv2.imwrite(ev_path, frame)
                                    db.log_spoof_attempt(session_id, active_challenge.student_id, reason, ev_path)
                                    status_placeholder.error(f"🚨 TỪ CHỐI ĐIỂM DANH ({active_challenge.student_id}): {reason}")
                                    challenge_box.empty()
                                    active_challenge = None
                                    cooldown_until = now_mono + 2.5

                                else:
                                    banner_ascii, prompt_vi = active_challenge.get_prompt()
                                    challenge_box.warning(
                                        f"🛡️ **Đang xác thực: {active_challenge.student_id} - {active_challenge.full_name}**\n\n"
                                        f"{prompt_vi}"
                                    )

                    for det in last_detections:
                        x1, y1, x2, y2 = det["bbox"]
                        sim = det["similarity"]
                        if active_challenge is not None and det["student_id"] == active_challenge.student_id:
                            color = (0, 180, 255)
                            label = f"{det['student_id']} - DANG XAC THUC LIVENESS"
                        elif det["is_known"]:
                            sid = det["student_id"]
                            if sid in marked_status_map:
                                st_val = marked_status_map[sid]
                                if st_val in ("Đúng giờ", "Có mặt"):
                                    color = (0, 190, 0)
                                    label = f"{sid} ({sim:.2f}) - DUNG GIO"
                                elif st_val == "Trễ":
                                    color = (0, 140, 255)
                                    label = f"{sid} ({sim:.2f}) - TRE"
                                else:
                                    color = (0, 0, 220)
                                    label = f"{sid} ({sim:.2f}) - VANG (QUA HAN)"
                            elif not is_session_open:
                                color = (100, 100, 100)
                                label = f"{sid} - LOP DA DONG"
                            else:
                                color = (255, 170, 0)
                                label = f"{sid} ({sim:.2f}) - Nhan dien {confirm_counter.get(sid, 0)}/{confirm_frames_req}"
                        else:
                            color = (0, 0, 230)
                            label = f"Unknown ({sim:.2f})"

                        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
                        cv2.rectangle(frame, (x1, max(0, y1 - th - 10)), (x1 + tw + 6, y1), color, -1)
                        cv2.putText(
                            frame, label, (x1 + 3, max(15, y1 - 5)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2,
                        )

                    if banner_ascii:
                        fh, fw = frame.shape[:2]
                        cv2.rectangle(frame, (0, fh - 48), (fw, fh), (20, 40, 90), -1)
                        cv2.putText(
                            frame, banner_ascii, (15, fh - 16),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.72, (0, 255, 255), 2,
                        )

                    curr_time = time.time()
                    fps = 1.0 / max(curr_time - prev_time, 1e-6)
                    prev_time = curr_time
                    mode_tag = "Liveness: ON" if enable_liveness else "Liveness: OFF"
                    cv2.putText(
                        frame,
                        f"FPS: {fps:.1f} | {mode_tag} | Phase: {session_phase}",
                        (15, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 0), 2,
                    )

                    frame_placeholder.image(
                        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB),
                        channels="RGB",
                        use_container_width=True,
                    )

                cap.release()

# =========================================================
# TAB 2: ĐĂNG KÝ SINH VIÊN MỚI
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
        st.subheader("Danh sách sinh viên trong SQL Server (xếp AlphaB)")
        stu_all = db.get_all_students()
        if not stu_all.empty:
            stu_disp = sort_df_vietnamese_alpha(
                stu_all.rename(columns={"MaSV": "Mã SV", "HoTen": "Họ và tên", "Lop": "Lớp", "NgayDangKy": "Ngày đăng ký"}),
                name_col="Họ và tên",
                id_col="Mã SV",
            )
            st.dataframe(stu_disp, use_container_width=True, hide_index=True)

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
                            (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 0), 2,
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
# TAB 3: THỐNG KÊ TỔNG HỢP MÔN HỌC (10 BUỔI) & CHI TIẾT 1 BUỔI
# =========================================================
with tab3:
    report_mode = st.radio(
        "Chọn chế độ thống kê:",
        options=[
            "📚 Thống kê Tổng hợp Môn học (đủ các buổi học)",
            "📄 Thống kê chi tiết 1 Buổi học",
        ],
        horizontal=True,
    )
    st.divider()

    # -------- CHẾ ĐỘ 1: TỔNG HỢP MÔN HỌC (10 BUỔI) --------
    if report_mode.startswith("📚"):
        courses_df = db.get_courses()
        if courses_df.empty:
            st.info("Chưa có môn học nào. Hãy tạo khung môn học trong **Tab 1** trước.")
        else:
            c_opts = {}
            c_map = {}
            for _, crow in courses_df.iterrows():
                cid = int(crow["MaMon"])
                dbd = parse_sql_date(crow["NgayBatDau"])
                dkt = parse_sql_date(crow["NgayKetThuc"])
                lbl = (
                    f"{crow['TenMonHoc']} — Tiến độ {int(crow['SoBuoiDaTao'])}/{int(crow['TongSoBuoi'])} buổi "
                    f"({dbd.strftime('%d/%m/%Y') if dbd else '-'} đến {dkt.strftime('%d/%m/%Y') if dkt else '-'})"
                )
                c_opts[lbl] = cid
                c_map[cid] = crow.to_dict()

            sel_c_lbl = st.selectbox("Chọn Môn học cần thống kê tổng hợp:", list(c_opts.keys()), key="tab3_c_sel")
            rep_cid = c_opts[sel_c_lbl]
            rep_course = c_map[rep_cid]

            students_df = db.get_all_students()
            course_sessions_df = db.get_sessions(course_id=rep_cid)
            att_raw_df = db.get_course_attendance_raw(rep_cid)
            spoof_course_df = db.get_spoof_logs_by_course(rep_cid)

            matrix_df, session_cols, sessions_detail_df, num_opened = build_course_summary(
                rep_course, students_df, course_sessions_df, att_raw_df
            )
            total_planned = int(rep_course["TongSoBuoi"])

            if num_opened >= total_planned:
                st.success(f"🎉 Môn **{rep_course['TenMonHoc']}** đã hoàn thành đủ **{num_opened}/{total_planned} buổi** — sẵn sàng xuất báo cáo tổng kết môn!")
            else:
                st.info(
                    f"📌 Tiến độ hiện tại: **{num_opened}/{total_planned} buổi** đã mở "
                    f"(các buổi chưa mở hiển thị dấu `-`; bạn vẫn có thể xem trước và xuất Excel ngay lúc này)."
                )
            st.progress(min(1.0, num_opened / max(total_planned, 1)))

            tot_ontime = int(matrix_df["Đúng giờ"].sum()) if not matrix_df.empty else 0
            tot_late = int(matrix_df["Trễ"].sum()) if not matrix_df.empty else 0
            tot_absent = int(matrix_df["Vắng"].sum()) if not matrix_df.empty else 0
            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("Tổng SV lớp", len(matrix_df))
            k2.metric("Tổng lượt Đúng giờ", tot_ontime)
            k3.metric("Tổng lượt Trễ", tot_late)
            k4.metric("Tổng lượt Vắng", tot_absent)
            k5.metric("Cảnh báo giả mạo", len(spoof_course_df))

            st.caption(
                f"Quy ước ký hiệu theo buổi: "
                f"**{SYM_ONTIME} (Xanh lá)** = Đúng giờ  |  "
                f"**{SYM_LATE} (Cam)** = Trễ  |  "
                f"**{SYM_ABSENT} (Đỏ)** = Vắng  |  "
                f"**-** = Buổi chưa mở  •  *Danh sách xếp theo AlphaB tên tiếng Việt.*"
            )

            st.subheader(f"📋 Bảng tổng hợp điểm danh môn {rep_course['TenMonHoc']} ({total_planned} buổi)")
            st.dataframe(
                style_course_matrix_for_ui(matrix_df, session_cols),
                use_container_width=True,
                hide_index=True,
            )

            course_excel_bytes = export_course_excel(
                rep_course, matrix_df, session_cols, sessions_detail_df, spoof_course_df
            )
            safe_name = "".join(ch if ch.isalnum() else "_" for ch in str(rep_course["TenMonHoc"])).strip("_")
            st.download_button(
                label=f"📥 Xuất Excel Tổng hợp Môn học ({num_opened}/{total_planned} buổi) (.xlsx)",
                data=course_excel_bytes,
                file_name=f"TongHopMon_{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                use_container_width=True,
            )

            with st.expander("🗓️ Bảng chi tiết từng buổi học trong môn"):
                st.dataframe(sessions_detail_df, use_container_width=True, hide_index=True)

            st.subheader("🚨 Nhật ký cảnh báo giả mạo của môn học")
            if spoof_course_df.empty:
                st.success("Chưa ghi nhận cảnh báo giả mạo nào trong môn học này.")
            else:
                st.dataframe(spoof_course_df, use_container_width=True, hide_index=True)

    # -------- CHẾ ĐỘ 2: CHI TIẾT 1 BUỔI HỌC --------
    else:
        sessions_df = db.get_sessions()
        if sessions_df.empty:
            st.info("Chưa có dữ liệu buổi học.")
        else:
            courses_df = db.get_courses()
            course_lookup = {int(r["MaMon"]): r.to_dict() for _, r in courses_df.iterrows()} if not courses_df.empty else {}

            rep_options = {}
            rep_map = {}
            for _, row in sessions_df.iterrows():
                sid_int = int(row["MaBuoi"])
                ts_bd = parse_sql_time(row.get("GioBatDauLop"))
                ts_kt = parse_sql_time(row.get("GioKetThuc"))
                ng = parse_sql_date(row.get("NgayHoc"))
                ng_str = ng.strftime("%d/%m/%Y") if ng else str(row.get("NgayHoc"))
                ca_str = row.get("CaHoc") if pd.notna(row.get("CaHoc")) else ""
                if ts_bd and ts_kt:
                    lbl = f"Buổi #{sid_int} - {row['TenMonHoc']} | {ca_str} {ts_bd.strftime('%H:%M')}–{ts_kt.strftime('%H:%M')} ({ng_str})"
                else:
                    lbl = f"Buổi #{sid_int} - {row['TenMonHoc']} ({ng_str})"
                rep_options[lbl] = sid_int
                rep_map[sid_int] = row.to_dict()

            rep_label = st.selectbox("Chọn buổi học cần xem báo cáo:", list(rep_options.keys()), key="rep_sel")
            rep_session_id = rep_options[rep_label]
            rep_session_row = rep_map[rep_session_id]
            ma_mon_val = rep_session_row.get("MaMon")
            rep_course_row = course_lookup.get(int(ma_mon_val)) if pd.notna(ma_mon_val) else None

            df_report = sort_df_vietnamese_alpha(db.get_attendance_report(rep_session_id), name_col="Họ và tên", id_col="Mã SV")
            df_spoof = db.get_spoof_logs(rep_session_id)
            df_rules = pd.DataFrame(format_rules_rows(rep_session_row))

            total_sv = len(df_report)
            on_time_sv = int(df_report["Trạng thái"].isin(["Đúng giờ", "Có mặt"]).sum())
            late_sv = int((df_report["Trạng thái"] == "Trễ").sum())
            absent_sv = int(df_report["Trạng thái"].isin(["Vắng", "Vắng mặt"]).sum())
            rate = ((on_time_sv + late_sv) / total_sv * 100) if total_sv > 0 else 0.0

            m1, m2, m3, m4, m5, m6 = st.columns(6)
            m1.metric("Tổng số SV", total_sv)
            m2.metric("Đúng giờ", on_time_sv)
            m3.metric("Trễ", late_sv)
            m4.metric("Vắng", absent_sv)
            m5.metric("Chuyên cần", f"{rate:.1f}%")
            m6.metric("Cảnh báo giả mạo", len(df_spoof))

            with st.expander("🕒 Khung điều kiện điểm danh của buổi học", expanded=True):
                st.dataframe(df_rules, use_container_width=True, hide_index=True)

            st.subheader("📋 Bảng điểm danh buổi học (xếp AlphaB)")
            st.dataframe(df_report, use_container_width=True, hide_index=True)

            ts = datetime.now().strftime("%Y%m%d_%H%M")
            col_dl1, col_dl2 = st.columns(2)

            sess_excel_bytes = export_session_excel(
                rep_session_row, df_report, df_rules, df_spoof, course_row=rep_course_row
            )
            col_dl1.download_button(
                label="📥 Tải báo cáo Excel buổi học (.xlsx)",
                data=sess_excel_bytes,
                file_name=f"BaoCao_Buoi{rep_session_id}_{ts}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )

            csv_bytes = df_report.to_csv(index=False).encode("utf-8-sig")
            col_dl2.download_button(
                label="📥 Tải báo cáo CSV (.csv)",
                data=csv_bytes,
                file_name=f"BaoCao_Buoi{rep_session_id}_{ts}.csv",
                mime="text/csv",
                use_container_width=True,
            )

            st.divider()
            st.subheader("🚨 Nhật ký cảnh báo giả mạo của buổi học")
            if df_spoof.empty:
                st.success("Chưa ghi nhận trường hợp nghi ngờ giả mạo nào trong buổi học này.")
            else:
                st.dataframe(df_spoof, use_container_width=True, hide_index=True)
