import os
import sys
import cv2
import time
import threading
import av
import pandas as pd
import streamlit as st
from datetime import date, datetime, timedelta, time as dtime
from streamlit_webrtc import WebRtcMode, webrtc_streamer


sys.path.append(os.path.join(os.path.dirname(__file__), "src"))
from auth import require_login, render_sidebar_user_panel
from admin_panel import render_admin_tab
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
    style_course_matrix_for_ui,
)
from ui_theme import (
    draw_hud_overlay,
    draw_modern_bbox,
    inject_modern_css,
    render_donut_chart_html,
    render_hero_header,
    render_kpi_cards,
    render_legend_bar,
    render_phase_banner,
    render_progress_card,
    render_rules_pills,
    render_section_header,
    render_sessions_bar_html,
    render_sidebar_brand,
)

st.set_page_config(
    page_title="SmartAttend AI — Online Multi-Device",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)
inject_modern_css()

# Khóa dùng chung khi nhiều thiết bị truy cập mô hình AI/MediaPipe đồng thời
MODEL_LOCK = threading.Lock()


def get_rtc_config():
    """Tự dùng Cloudflare Realtime TURN nếu đã set biến môi trường; ngược lại dùng Google STUN."""
    if os.getenv("CLOUDFLARE_TURN_KEY_ID") and os.getenv("CLOUDFLARE_TURN_KEY_API_TOKEN"):
        return None
    return {"iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]}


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


class AttendanceStreamState:
    """Trạng thái riêng cho từng trình duyệt/thiết bị kết nối qua WebRTC."""

    def __init__(self, engine, liveness_detector, db):
        self.lock = threading.Lock()
        self.engine = engine
        self.liveness_detector = liveness_detector
        self.db = db

        self.session_id = None
        self.session_row = {}
        self.cosine_th = 0.60
        self.confirm_frames_req = 3
        self.enable_liveness = True
        self.liveness_steps = 2
        self.liveness_timeout = 12.0
        self.use_test_clock = False
        self.test_time_val = None
        self.mirror_camera = True

        self.frame_idx = 0
        self.prev_time = time.time()
        self.last_detections = []
        self.confirm_counter = {}
        self.marked_status_map = {}
        self.active_challenge = None
        self.cooldown_until = 0.0
        self.last_event = None
        self.current_prompt_info = None

    def configure(self, **kwargs):
        with self.lock:
            changed_session = (
                "session_id" in kwargs and kwargs["session_id"] != self.session_id
            )
            for k, v in kwargs.items():
                setattr(self, k, v)
            if changed_session and self.session_id is not None:
                self.marked_status_map = self.db.get_marked_status_map(self.session_id)
                self.confirm_counter = {}
                self.active_challenge = None
                self.last_event = None
                self.current_prompt_info = None

    def process_frame(self, av_frame: av.VideoFrame) -> av.VideoFrame:
        frame = av_frame.to_ndarray(format="bgr24")
        with self.lock:
            if self.mirror_camera:
                frame = cv2.flip(frame, 1)
            self.frame_idx += 1
            fidx = self.frame_idx
            session_id = self.session_id
            session_row = dict(self.session_row)
            cosine_th = self.cosine_th
            confirm_req = self.confirm_frames_req
            enable_live = self.enable_liveness
            live_steps = self.liveness_steps
            live_timeout = float(self.liveness_timeout)
            use_test = self.use_test_clock
            test_t = self.test_time_val

            eval_dt = get_eval_datetime(session_row, use_test, test_t)
            _, _, is_open, phase = evaluate_attendance_status(session_row, eval_dt)
            now_mono = time.time()

            if not is_open and self.active_challenge is not None:
                self.active_challenge = None
                self.current_prompt_info = None

            if fidx % 2 == 1 and session_id is not None:
                with MODEL_LOCK:
                    self.engine.cosine_threshold = cosine_th
                    self.last_detections = self.engine.process_frame(frame)

                if is_open and self.active_challenge is None and now_mono >= self.cooldown_until:
                    seen_ids = set()
                    for det in self.last_detections:
                        if det["is_known"]:
                            sid = det["student_id"]
                            seen_ids.add(sid)
                            self.confirm_counter[sid] = self.confirm_counter.get(sid, 0) + 1
                            if self.confirm_counter[sid] >= confirm_req and sid not in self.marked_status_map:
                                if not enable_live or self.liveness_detector is None:
                                    tr_thai, note_txt, can_write, _ = evaluate_attendance_status(session_row, eval_dt)
                                    if can_write:
                                        if use_test:
                                            note_txt = f"{note_txt} [Kiểm thử]"
                                        ok, _ = self.db.mark_attendance(
                                            session_id,
                                            sid,
                                            det["similarity"],
                                            trang_thai=tr_thai,
                                            auth_method="WebRTC (Không Liveness)",
                                            note=note_txt,
                                            scanned_at=eval_dt if use_test else None,
                                        )
                                        self.marked_status_map[sid] = tr_thai
                                        if ok:
                                            lvl = "success" if tr_thai == "Đúng giờ" else ("warning" if tr_thai == "Trễ" else "error")
                                            self.last_event = (lvl, f"{sid} - {det['full_name']}: {tr_thai} ({note_txt})")
                                else:
                                    self.active_challenge = ChallengeSession(
                                        student_id=sid,
                                        full_name=det["full_name"],
                                        initial_similarity=det["similarity"],
                                        num_steps=live_steps,
                                        timeout_sec=live_timeout,
                                    )
                                    self.confirm_counter[sid] = 0
                                    break
                    for sid in list(self.confirm_counter.keys()):
                        if sid not in seen_ids:
                            self.confirm_counter[sid] = 0

            banner_ascii = ""
            if self.active_challenge is not None and self.liveness_detector is not None:
                ch = self.active_challenge
                target_det = (
                    max(
                        self.last_detections,
                        key=lambda d: (d["bbox"][2] - d["bbox"][0]) * (d["bbox"][3] - d["bbox"][1]),
                    )
                    if self.last_detections
                    else None
                )

                if target_det is None:
                    if now_mono - ch.last_seen_time > 1.8:
                        self.last_event = ("warning", "Mất khuôn mặt trong lúc xác thực. Phiên đã hủy.")
                        self.active_challenge = None
                        self.current_prompt_info = None
                else:
                    tampered = False
                    if fidx % 2 == 1:
                        is_turning = ch.current_action in ("TURN_LEFT", "TURN_RIGHT")
                        min_lock = max(0.42, cosine_th - (0.18 if is_turning else 0.10))
                        same_score = target_det["similarity"] if target_det["student_id"] == ch.student_id else 0.0
                        if target_det["is_known"] and target_det["student_id"] != ch.student_id:
                            tampered = True
                        elif (not is_turning) and same_score < min_lock:
                            tampered = True

                    if tampered:
                        os.makedirs(os.path.join("docs", "spoof_logs"), exist_ok=True)
                        ev_path = os.path.join("docs", "spoof_logs", f"swap_{ch.student_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
                        cv2.imwrite(ev_path, frame)
                        reason = "Phát hiện nghi ngờ tráo khuôn mặt trong lúc xác thực Liveness"
                        self.db.log_spoof_attempt(session_id, ch.student_id, reason, ev_path)
                        self.last_event = ("error", f"CẢNH BÁO GIẢ MẠO ({ch.student_id}): {reason}")
                        self.active_challenge = None
                        self.current_prompt_info = None
                        self.cooldown_until = now_mono + 2.5
                    else:
                        with MODEL_LOCK:
                            metrics = self.liveness_detector.compute_metrics(frame, target_det["bbox"])
                        state, reason = ch.update(metrics)
                        if state == "PASSED":
                            tr_thai, note_txt, can_write, _ = evaluate_attendance_status(session_row, eval_dt)
                            if can_write:
                                if use_test:
                                    note_txt = f"{note_txt} [Kiểm thử]"
                                auth_tag = f"WebRTC Liveness {live_steps} bước ({'+'.join(ch.steps)})"
                                ok, _ = self.db.mark_attendance(
                                    session_id,
                                    ch.student_id,
                                    ch.initial_similarity,
                                    trang_thai=tr_thai,
                                    auth_method=auth_tag,
                                    note=note_txt,
                                    scanned_at=eval_dt if use_test else None,
                                )
                                self.marked_status_map[ch.student_id] = tr_thai
                                if ok:
                                    lvl = "success" if tr_thai == "Đúng giờ" else ("warning" if tr_thai == "Trễ" else "error")
                                    self.last_event = (lvl, f"{ch.student_id} - {ch.full_name}: {tr_thai} ({note_txt})")
                            self.active_challenge = None
                            self.current_prompt_info = None
                            self.cooldown_until = now_mono + 1.5
                        elif state == "FAILED":
                            os.makedirs(os.path.join("docs", "spoof_logs"), exist_ok=True)
                            ev_path = os.path.join("docs", "spoof_logs", f"spoof_{ch.student_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
                            cv2.imwrite(ev_path, frame)
                            self.db.log_spoof_attempt(session_id, ch.student_id, reason, ev_path)
                            self.last_event = ("error", f"TỪ CHỐI ({ch.student_id}): {reason}")
                            self.active_challenge = None
                            self.current_prompt_info = None
                            self.cooldown_until = now_mono + 2.5
                        else:
                            banner_ascii, prompt_vi = ch.get_prompt()
                            self.current_prompt_info = {
                                "student_id": ch.student_id,
                                "full_name": ch.full_name,
                                "prompt": prompt_vi,
                            }

            for det in self.last_detections:
                x1, y1, x2, y2 = det["bbox"]
                sim = det["similarity"]
                if self.active_challenge is not None and det["student_id"] == self.active_challenge.student_id:
                    color, label = (11, 158, 245), f"{det['student_id']} | DANG XAC THUC"
                elif det["is_known"]:
                    sid = det["student_id"]
                    if sid in self.marked_status_map:
                        sv = self.marked_status_map[sid]
                        if sv in ("Đúng giờ", "Có mặt"):
                            color, label = (129, 185, 16), f"{sid} ({sim:.2f}) | DUNG GIO"
                        elif sv == "Trễ":
                            color, label = (11, 158, 245), f"{sid} ({sim:.2f}) | TRE"
                        else:
                            color, label = (94, 63, 244), f"{sid} ({sim:.2f}) | VANG (QUA HAN)"
                    elif not is_open:
                        color, label = (139, 116, 100), f"{sid} | LOP DA DONG"
                    else:
                        color, label = (235, 99, 37), f"{sid} ({sim:.2f}) | {self.confirm_counter.get(sid, 0)}/{confirm_req}"
                else:
                    color, label = (72, 29, 225), f"Unknown ({sim:.2f})"
                draw_modern_bbox(frame, x1, y1, x2, y2, label, color)

            fps = 1.0 / max(now_mono - self.prev_time, 1e-6)
            self.prev_time = now_mono
            draw_hud_overlay(frame, fps, enable_live, phase, banner_ascii=banner_ascii)

        return av.VideoFrame.from_ndarray(frame, format="bgr24")


class EnrollmentStreamState:
    """Thu mẫu khuôn mặt sắc nét từ camera thiết bị thông minh."""

    def __init__(self, engine):
        self.lock = threading.Lock()
        self.engine = engine
        self.active = False
        self.target_samples = 20
        self.embeddings = []
        self.last_cap = 0.0

    def reset_and_start(self, target_samples=20):
        with self.lock:
            self.active = True
            self.target_samples = int(target_samples)
            self.embeddings = []
            self.last_cap = 0.0

    def stop(self):
        with self.lock:
            self.active = False

    def process_frame(self, av_frame: av.VideoFrame) -> av.VideoFrame:
        frame = cv2.flip(av_frame.to_ndarray(format="bgr24"), 1)
        with self.lock:
            if self.active and len(self.embeddings) < self.target_samples:
                with MODEL_LOCK:
                    boxes = self.engine.detect_faces(frame)
                if boxes:
                    boxes.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
                    x1, y1, x2, y2, _ = boxes[0]
                    crop = frame[y1:y2, x1:x2]
                    sharp = self.engine.is_sharp(crop)
                    color = (129, 185, 16) if sharp else (11, 158, 245)
                    tag = "SHARP - CAPTURING" if sharp else "BLUR - HOLD STILL"
                    draw_modern_bbox(frame, x1, y1, x2, y2, tag, color)
                    if sharp and (time.time() - self.last_cap >= 0.30):
                        with MODEL_LOCK:
                            emb = self.engine.extract_embedding(crop)
                        self.embeddings.append(emb)
                        self.last_cap = time.time()
                if len(self.embeddings) >= self.target_samples:
                    self.active = False
            draw_hud_overlay(frame, 0.0, False, f"ENROLL {len(self.embeddings)}/{self.target_samples}")
        return av.VideoFrame.from_ndarray(frame, format="bgr24")


# =========================================================
# SIDEBAR & KHỞI TẠO
# =========================================================
render_sidebar_brand()
st.sidebar.subheader("⚙️ Cấu hình nhận diện AI")
server_name = st.sidebar.text_input("SQL Server Instance", value=os.getenv("DB_SERVER", "localhost"))
cosine_th = st.sidebar.slider("Ngưỡng Cosine", 0.40, 0.85, 0.60, 0.02)
confirm_frames_req = st.sidebar.slider("Số khung xác nhận ban đầu", 1, 6, 3)

st.sidebar.divider()
st.sidebar.subheader("🛡️ Chống điểm danh hộ (Liveness)")
enable_liveness = st.sidebar.toggle("Bắt buộc xác thực thực thể sống", value=True)
liveness_steps = st.sidebar.radio("Số bước thử thách", [2, 1], index=0, horizontal=True)
liveness_timeout = st.sidebar.slider("Thời gian thử thách (giây)", 6, 20, 12)

st.sidebar.divider()
st.sidebar.subheader("🕒 Kiểm thử khung giờ")
use_test_clock = st.sidebar.toggle("Giả lập giờ quét (test / demo)", value=False)
test_time_val = st.sidebar.time_input("Giờ giả lập:", value=dtime(8, 15), step=60) if use_test_clock else None

try:
    engine = load_engine()
    liveness_detector = load_liveness() if enable_liveness else None
    db = load_db(server_name)
    db.test_connection()
    db.sync_students_from_pkl(engine.students_db)
    st.sidebar.success("Đã kết nối SQL Server: FaceAttendanceDB")
except Exception as e:
    st.error(f"Lỗi khởi tạo hệ thống: {e}")
    st.stop()
current_user = require_login(db)
render_sidebar_user_panel(db, current_user)

# 2. Đăng nhập xong mới nạp YOLOv8n + FaceNet + MediaPipe
try:
    engine = load_engine()
    engine.cosine_threshold = cosine_th
    db.sync_students_from_pkl(engine.students_db)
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

if "att_state" not in st.session_state:
    st.session_state["att_state"] = AttendanceStreamState(engine, liveness_detector, db)
if "enroll_state" not in st.session_state:
    st.session_state["enroll_state"] = EnrollmentStreamState(engine)

att_state = st.session_state["att_state"]
enroll_state = st.session_state["enroll_state"]

all_students_cnt = len(db.get_all_students())
all_courses_df = db.get_courses()
render_hero_header(all_students_cnt, len(all_courses_df), enable_liveness)

tab1, tab2, tab3, tab4 = st.tabs([
    "📷 Điểm danh Thời gian thực",
    "🧑‍🎓 Đăng ký Sinh viên mới",
    "📊 Thống kê & Tổng hợp Môn học",
    "🛠️ Quản trị, Có phép & Nhật ký",
])

# =========================================================
# TAB 1: ĐIỂM DANH BẰNG CAMERA TRÌNH DUYỆT (WEBRTC)
# =========================================================
with tab1:
    col_left, col_right = st.columns([1.7, 1.3], gap="large")
    with col_right:
        render_section_header("📚", "Quản lý Môn học & Buổi học", "Chọn môn và buổi điểm danh trước khi bấm START")
        with st.expander("➕ Tạo khung Môn học mới"):
            c_ten_mon = st.text_input("Tên môn học *", placeholder="VD: Trí tuệ nhân tạo", key="w_course_name")
            cc1, cc2 = st.columns(2)
            c_bd = cc1.date_input("Ngày bắt đầu", value=date.today(), key="w_c_bd")
            c_kt = cc2.date_input("Ngày kết thúc", value=date.today() + timedelta(days=90), key="w_c_kt")
            c_sb = st.number_input("Số buổi", 1, 30, 10, 1, key="w_c_sb")
            if st.button("Tạo khung Môn học", type="primary", use_container_width=True, key="w_btn_c"):
                if c_ten_mon.strip() and c_kt >= c_bd:
                    db.create_course(c_ten_mon.strip(), c_bd, c_kt, int(c_sb))
                    st.rerun()

        courses_df = db.get_courses()
        selected_course_row = None
        selected_course_id = None
        if not courses_df.empty:
            c_opts = {
                f"{r['TenMonHoc']} ({int(r['SoBuoiDaTao'])}/{int(r['TongSoBuoi'])} buổi)": int(r["MaMon"])
                for _, r in courses_df.iterrows()
            }
            c_map = {int(r["MaMon"]): r.to_dict() for _, r in courses_df.iterrows()}
            sel_cl = st.selectbox("Chọn Môn học:", list(c_opts.keys()), key="w_tab1_c")
            selected_course_id = c_opts[sel_cl]
            selected_course_row = c_map[selected_course_id]
            render_progress_card(
                f"Tiến độ {selected_course_row['TenMonHoc']}",
                int(selected_course_row["SoBuoiDaTao"]),
                int(selected_course_row["TongSoBuoi"]),
            )

            total_b = int(selected_course_row["TongSoBuoi"])
            next_ord = db.get_next_session_number(selected_course_id, total_b)
            if next_ord is not None:
                with st.expander(f"➕ Mở buổi điểm danh mới (Buổi {next_ord}/{total_b})"):
                    so_b = st.number_input("Buổi số", 1, total_b, next_ord, 1, key=f"w_ord_{selected_course_id}")
                    ng_b = st.date_input("Ngày học", value=date.today(), key=f"w_dt_{selected_course_id}")
                    pr_lbl = st.selectbox("Ca học", list(SESSION_PRESETS.keys()), key=f"w_pr_{selected_course_id}")
                    ds, de, cname = SESSION_PRESETS[pr_lbl]
                    ct1, ct2 = st.columns(2)
                    g_bd = ct1.time_input("Bắt đầu", ds, step=60, key=f"w_st_{selected_course_id}_{cname}")
                    g_kt = ct2.time_input("Kết thúc", de, step=60, key=f"w_en_{selected_course_id}_{cname}")
                    try:
                        cw = calculate_attendance_windows(g_bd, g_kt, ng_b)
                        if st.button("Tạo buổi điểm danh", use_container_width=True, key="w_btn_s"):
                            db.create_session(
                                f"{selected_course_row['TenMonHoc']} - Buổi {int(so_b)}",
                                ng_b, cname, cw["start_time"], cw["end_time"],
                                cw["on_time_end"], cw["late_end"], cw["total_min"],
                                course_id=selected_course_id, session_order=int(so_b),
                            )
                            st.rerun()
                    except ValueError as ve:
                        st.error(str(ve))
            sessions_df = db.get_sessions(course_id=selected_course_id)
        else:
            sessions_df = db.get_sessions()

        if sessions_df.empty:
            st.warning("Chưa có buổi học nào. Hãy mở Buổi 1 ở trên.")
            st.stop()

        s_opts, s_map = {}, {}
        for _, r in sessions_df.iterrows():
            sid_i = int(r["MaBuoi"])
            ord_s = f"Buổi {int(r['SoThuTuBuoi'])}" if pd.notna(r.get("SoThuTuBuoi")) else f"Buổi #{sid_i}"
            s_opts[f"{ord_s} — {r['TenMonHoc']}"] = sid_i
            s_map[sid_i] = r.to_dict()
        sel_sl = st.selectbox("Chọn buổi điểm danh:", list(s_opts.keys()), index=len(s_opts) - 1, key="w_tab1_s")
        session_id = s_opts[sel_sl]
        session_row = s_map[session_id]

        att_state.configure(
            session_id=session_id,
            session_row=session_row,
            cosine_th=cosine_th,
            confirm_frames_req=confirm_frames_req,
            enable_liveness=enable_liveness,
            liveness_steps=liveness_steps,
            liveness_timeout=liveness_timeout,
            use_test_clock=use_test_clock,
            test_time_val=test_time_val,
            liveness_detector=liveness_detector,
        )

    @st.fragment(run_every=1.5)
    def live_status_panel():
        with att_state.lock:
            ev = att_state.last_event
            prompt = att_state.current_prompt_info
        if prompt:
            st.warning(f"🛡️ **Đang xác thực {prompt['student_id']} — {prompt['full_name']}**: {prompt['prompt']}")
        if ev:
            lvl, msg = ev
            getattr(st, lvl)(msg)

        df_scanned = db.get_scanned_attendance(session_id)
        df_report = db.get_attendance_report(session_id)
        df_rules = pd.DataFrame(format_rules_rows(session_row))
        df_spoof = db.get_spoof_logs(session_id)

        st.dataframe(
            df_scanned[["Mã SV", "Họ và tên", "Trạng thái", "Thời gian điểm danh", "Ghi chú"]],
            use_container_width=True,
            hide_index=True,
        )
        on_t = int(df_report["Trạng thái"].isin(["Đúng giờ", "Có mặt"]).sum())
        lt = int((df_report["Trạng thái"] == "Trễ").sum())
        ab = int(df_report["Trạng thái"].isin(["Vắng", "Vắng mặt"]).sum())
        render_kpi_cards([
            {"label": "Đúng giờ", "value": on_t, "icon": "✔", "color": "#059669", "bg_soft": "#ECFDF5", "bar_gradient": "linear-gradient(90deg,#10B981,#34D399)"},
            {"label": "Trễ", "value": lt, "icon": "●", "color": "#D97706", "bg_soft": "#FFFBEB", "bar_gradient": "linear-gradient(90deg,#F59E0B,#FBBF24)"},
            {"label": "Vắng", "value": ab, "icon": "✘", "color": "#E11D48", "bg_soft": "#FFF1F2", "bar_gradient": "linear-gradient(90deg,#F43F5E,#FB7185)"},
        ], min_col_px=100)
        render_rules_pills(session_row)
        excel_bytes = export_session_excel(session_row, df_report, df_rules, df_spoof, course_row=selected_course_row)
        st.download_button(
            "📥 Xuất Excel thống kê buổi học (.xlsx)",
            data=excel_bytes,
            file_name=f"ThongKe_Buoi{session_id}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            key=f"w_dl_sess_{session_id}",
        )

    with col_left:
        render_section_header("🎥", "Camera Trình duyệt (Điện thoại / Tablet / Laptop)", "Bấm START và cấp quyền camera trên trình duyệt")
        banner_ph = st.empty()
        render_phase_banner(banner_ph, session_row, get_eval_datetime(session_row, use_test_clock, test_time_val), use_test_clock)
        webrtc_streamer(
            key="smartattend-live",
            mode=WebRtcMode.SENDRECV,
            video_frame_callback=att_state.process_frame,
            rtc_configuration=get_rtc_config(),
            media_stream_constraints={"video": {"facingMode": "user"}, "audio": False},
            async_processing=True,
        )

    with col_right:
        render_section_header("📋", "Danh sách đã điểm danh (tự cập nhật)")
        live_status_panel()

# =========================================================
# TAB 2: ĐĂNG KÝ SINH VIÊN BẰNG CAMERA TRÌNH DUYỆT
# =========================================================
with tab2:
    c1, c2 = st.columns([1.05, 1.3], gap="large")
    with c1:
        render_section_header("📝", "Đăng ký sinh viên mới", "Dùng camera điện thoại hoặc laptop để thu 20 mẫu rõ nét")
        reg_sid = st.text_input("Mã sinh viên *", placeholder="VD: DH23TIN05_02", key="w_reg_sid")
        reg_name = st.text_input("Họ và tên *", placeholder="VD: Nguyễn Văn A", key="w_reg_name")
        reg_class = st.text_input("Lớp", value="DH23TIN05", key="w_reg_class")
        num_samples = st.number_input("Số mẫu cần thu", 10, 30, 20, key="w_reg_n")

        b1, b2 = st.columns(2)
        if b1.button("▶️ Bắt đầu thu mẫu", type="primary", use_container_width=True):
            enroll_state.reset_and_start(int(num_samples))
        if b2.button("💾 Lưu hồ sơ sinh viên", use_container_width=True):
            with enroll_state.lock:
                embs = list(enroll_state.embeddings)
            if not reg_sid.strip() or not reg_name.strip():
                st.error("Nhập đủ Mã SV và Họ tên.")
            elif len(embs) < 5:
                st.warning(f"Mới thu được {len(embs)} mẫu. Hãy thu tối thiểu 5–20 mẫu sắc nét.")
            else:
                engine.register_student(reg_sid.strip(), reg_name.strip(), embs)
                db.upsert_student(reg_sid.strip(), reg_name.strip(), reg_class.strip())
                enroll_state.stop()
                st.success(f"✅ Đã lưu {reg_sid.strip()} - {reg_name.strip()} ({len(embs)} mẫu)!")
                st.rerun()

        @st.fragment(run_every=1.0)
        def enroll_progress_view():
            with enroll_state.lock:
                cnt = len(enroll_state.embeddings)
                tgt = max(1, enroll_state.target_samples)
            st.progress(min(1.0, cnt / tgt))
            st.caption(f"Đã thu: **{cnt}/{tgt}** mẫu khuôn mặt rõ nét.")

        enroll_progress_view()

    with c2:
        render_section_header("🎥", "Camera thu mẫu (WebRTC)", "Bấm START rồi bấm 'Bắt đầu thu mẫu' ở cột trái")
        webrtc_streamer(
            key="smartattend-enroll",
            mode=WebRtcMode.SENDRECV,
            video_frame_callback=enroll_state.process_frame,
            rtc_configuration=get_rtc_config(),
           media_stream_constraints={"video": {"facingMode": "user"}, "audio": False},

            async_processing=True,
        )

# =========================================================
# TAB 3: THỐNG KÊ TỔNG HỢP MÔN HỌC
# =========================================================
with tab3:
    courses_df = db.get_courses()
    if courses_df.empty:
        st.info("Chưa có môn học nào.")
    else:
        c_opts = {
            f"{r['TenMonHoc']} ({int(r['SoBuoiDaTao'])}/{int(r['TongSoBuoi'])} buổi)": int(r["MaMon"])
            for _, r in courses_df.iterrows()
        }
        c_map = {int(r["MaMon"]): r.to_dict() for _, r in courses_df.iterrows()}
        sel_c = st.selectbox("Chọn Môn học thống kê tổng hợp:", list(c_opts.keys()), key="w_t3_c")
        rep_cid = c_opts[sel_c]
        rep_course = c_map[rep_cid]

        matrix_df, session_cols, sessions_detail_df, num_opened = build_course_summary(
            rep_course, db.get_all_students(), db.get_sessions(course_id=rep_cid), db.get_course_attendance_raw(rep_cid)
        )
        spoof_df = db.get_spoof_logs_by_course(rep_cid)
        tot_o = int(matrix_df["Đúng giờ"].sum()) if not matrix_df.empty else 0
        tot_l = int(matrix_df["Trễ"].sum()) if not matrix_df.empty else 0
        tot_a = int(matrix_df["Vắng"].sum()) if not matrix_df.empty else 0

        vc1, vc2 = st.columns([1, 1.35])
        vc1.markdown(render_donut_chart_html(tot_o, tot_l, tot_a, "Cơ cấu chuyên cần"), unsafe_allow_html=True)
        vc2.markdown(render_sessions_bar_html(sessions_detail_df), unsafe_allow_html=True)

        render_legend_bar(SYM_ONTIME, SYM_LATE, SYM_ABSENT)
        st.dataframe(style_course_matrix_for_ui(matrix_df, session_cols), use_container_width=True, hide_index=True)

        excel_all = export_course_excel(rep_course, matrix_df, session_cols, sessions_detail_df, spoof_df)
        st.download_button(
            f"📥 Xuất Excel Tổng hợp Môn học ({num_opened}/{int(rep_course['TongSoBuoi'])} buổi)",
            data=excel_all,
            file_name=f"TongHopMon_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
            key=f"w_dl_course_{rep_cid}",
        )
with tab4:
    render_admin_tab(db, engine, current_user)
