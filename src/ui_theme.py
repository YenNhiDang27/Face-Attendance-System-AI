import html
import cv2
import numpy as np
import streamlit as st

from time_rules import evaluate_attendance_status, parse_sql_time


ACTION_VI_MAP = {
    "BLINK": ("👁️", "Hãy chớp mắt 1 lần"),
    "MOUTH_OPEN": ("😮", "Hãy mở miệng nhẹ"),
    "TURN_LEFT": ("⬅️", "Hãy quay nhẹ mặt sang TRÁI"),
    "TURN_RIGHT": ("➡️", "Hãy quay nhẹ mặt sang PHẢI"),
}


def _clean_html(raw: str) -> str:
    """Loại bỏ dòng trống và khoảng trắng đầu dòng để Streamlit luôn render HTML/CSS sạch."""
    return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def inject_modern_css():
    """Áp dụng hệ giao diện hiện đại đa sắc hài hòa: Midnight Navy + Royal Blue + Ocean Teal + Gold + Emerald/Amber/Coral."""
    css = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700;800&display=swap');
:root {
    --navy-950: #0B1730;
    --navy-800: #1B365D;
    --royal-600: #2563EB;
    --teal-500: #0D9488;
    --gold-400: #FBBF24;
    --emerald-500: #10B981;
    --amber-500: #F59E0B;
    --coral-500: #F43F5E;
    --bg-canvas: #F3F6FC;
    --card-bg: #FFFFFF;
    --text-main: #0F172A;
    --text-muted: #475569;
    --border-soft: #E2E8F0;
    --shadow-sm: 0 3px 12px rgba(15, 23, 42, 0.05);
    --shadow-md: 0 10px 26px rgba(15, 23, 42, 0.09);
}
html, body, [class*="css"], .stApp {
    font-family: 'Be Vietnam Pro', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
}
.stApp {
    background:
        radial-gradient(circle at 6% 4%, rgba(37, 99, 235, 0.09), transparent 28%),
        radial-gradient(circle at 94% 8%, rgba(13, 148, 136, 0.10), transparent 30%),
        radial-gradient(circle at 86% 90%, rgba(139, 92, 246, 0.07), transparent 28%),
        var(--bg-canvas);
    color: var(--text-main);
}
.block-container {
    padding-top: 1.25rem !important;
    padding-bottom: 2.2rem !important;
    max-width: 1420px;
}
header[data-testid="stHeader"] {
    background: transparent !important;
}
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0B1730 0%, #142B52 55%, #0E304A 100%) !important;
    border-right: 2px solid rgba(251, 191, 36, 0.38);
    box-shadow: 4px 0 24px rgba(11, 23, 48, 0.20);
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] span {
    color: #F1F5F9 !important;
}
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    font-weight: 700 !important;
    font-size: 0.98rem !important;
}
section[data-testid="stSidebar"] hr {
    border-color: rgba(251, 191, 36, 0.28) !important;
    margin: 0.85rem 0 !important;
}
section[data-testid="stSidebar"] [data-baseweb="input"],
section[data-testid="stSidebar"] [data-baseweb="base-input"] {
    background-color: #FFFFFF !important;
    border-radius: 10px !important;
}
section[data-testid="stSidebar"] input {
    background-color: #FFFFFF !important;
    color: #0F172A !important;
    -webkit-text-fill-color: #0F172A !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
}
section[data-testid="stSidebar"] [data-baseweb="input"] svg {
    fill: #0F172A !important;
}
section[data-testid="stSidebar"] div[data-testid="stAlert"] {
    border-radius: 12px !important;
    background: rgba(16, 185, 129, 0.18) !important;
    border: 1px solid rgba(52, 211, 153, 0.45) !important;
}
section[data-testid="stSidebar"] div[data-testid="stAlert"] p {
    color: #ECFDF5 !important;
    font-weight: 700 !important;
}
.sa-sidebar-brand {
    background: linear-gradient(135deg, rgba(255,255,255,0.11), rgba(13,148,136,0.22));
    border: 1px solid rgba(251, 191, 36, 0.45);
    border-radius: 16px;
    padding: 15px 12px;
    margin-bottom: 14px;
    text-align: center;
}
.sa-sidebar-logo {
    font-size: 2rem;
    line-height: 1.1;
    margin-bottom: 4px;
}
.sa-sidebar-title {
    font-size: 1.06rem;
    font-weight: 800;
    color: #FFFFFF;
    letter-spacing: 0.02em;
}
.sa-sidebar-sub {
    font-size: 0.70rem;
    color: #FDE68A;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    margin-top: 3px;
}
.sa-hero {
    background: linear-gradient(122deg, #0B1730 0%, #1B365D 36%, #1D4ED8 70%, #0D9488 100%);
    border-radius: 22px;
    padding: 24px 28px;
    margin-bottom: 18px;
    position: relative;
    overflow: hidden;
    box-shadow: 0 14px 34px rgba(15, 31, 61, 0.22);
    border-bottom: 3px solid #FBBF24;
}
.sa-hero::before {
    content: "";
    position: absolute;
    top: -65px;
    right: -45px;
    width: 240px;
    height: 240px;
    background: radial-gradient(circle, rgba(251, 191, 36, 0.26), transparent 68%);
    border-radius: 50%;
}
.sa-hero::after {
    content: "";
    position: absolute;
    bottom: -85px;
    left: 26%;
    width: 290px;
    height: 220px;
    background: radial-gradient(circle, rgba(34, 211, 238, 0.20), transparent 70%);
    border-radius: 50%;
}
.sa-hero-top {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    position: relative;
    z-index: 2;
}
.sa-hero-eyebrow {
    display: inline-block;
    background: rgba(251, 191, 36, 0.18);
    color: #FDE68A;
    border: 1px solid rgba(251, 191, 36, 0.45);
    padding: 3px 11px;
    border-radius: 999px;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    margin-bottom: 8px;
}
.sa-hero-title {
    margin: 0;
    font-size: 1.72rem;
    font-weight: 800;
    color: #FFFFFF;
    line-height: 1.25;
    letter-spacing: -0.02em;
}
.sa-hero-desc {
    margin: 6px 0 0 0;
    font-size: 0.89rem;
    color: rgba(226, 232, 240, 0.92);
}
.sa-hero-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 14px;
    position: relative;
    z-index: 2;
}
.sa-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 5px 12px;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    background: rgba(255, 255, 255, 0.14);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 0.24);
}
.sa-hero-stats {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
}
.sa-hero-stat-box {
    background: rgba(255, 255, 255, 0.13);
    border: 1px solid rgba(255, 255, 255, 0.24);
    border-radius: 14px;
    padding: 10px 16px;
    min-width: 102px;
    text-align: center;
}
.sa-hero-stat-val {
    font-size: 1.38rem;
    font-weight: 800;
    color: #FFFFFF;
    line-height: 1.15;
}
.sa-hero-stat-lbl {
    font-size: 0.69rem;
    color: #FDE68A;
    font-weight: 700;
    margin-top: 2px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}
div[data-testid="stTabs"] [data-baseweb="tab-list"] {
    background: #FFFFFF;
    padding: 6px;
    border-radius: 16px;
    gap: 8px;
    box-shadow: var(--shadow-sm);
    border: 1px solid var(--border-soft);
    margin-bottom: 14px;
}
div[data-testid="stTabs"] button[data-baseweb="tab"] {
    border-radius: 12px !important;
    padding: 10px 18px !important;
    font-weight: 700 !important;
    font-size: 0.90rem !important;
    color: #334155 !important;
    border: none !important;
    background: transparent !important;
}
div[data-testid="stTabs"] button[data-baseweb="tab"]:hover {
    background: #EFF6FF !important;
    color: #1D4ED8 !important;
}
div[data-testid="stTabs"] button[aria-selected="true"] {
    background: linear-gradient(135deg, #1B365D 0%, #2563EB 58%, #0D9488 100%) !important;
    color: #FFFFFF !important;
    box-shadow: 0 6px 16px rgba(37, 99, 235, 0.28) !important;
}
div[data-testid="stTabs"] [data-baseweb="tab-highlight"] {
    display: none !important;
}
.sa-section-hdr {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 14px;
    background: #FFFFFF;
    border-radius: 14px;
    border: 1px solid var(--border-soft);
    box-shadow: var(--shadow-sm);
    margin-bottom: 10px;
    margin-top: 4px;
}
.sa-section-icon {
    width: 34px;
    height: 34px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.05rem;
    color: #FFFFFF;
    flex-shrink: 0;
}
.sa-section-title {
    font-size: 0.96rem;
    font-weight: 800;
    color: #0F172A;
    line-height: 1.2;
}
.sa-section-sub {
    font-size: 0.75rem;
    color: #64748B;
    margin-top: 1px;
}
.sa-kpi-grid {
    display: grid;
    gap: 10px;
    margin: 8px 0 12px 0;
}
.sa-kpi-card {
    background: #FFFFFF;
    border-radius: 16px;
    padding: 13px 13px 11px 13px;
    border: 1px solid var(--border-soft);
    box-shadow: var(--shadow-sm);
    position: relative;
    overflow: hidden;
}
.sa-kpi-top-bar {
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 4px;
}
.sa-kpi-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 6px;
    gap: 4px;
}
.sa-kpi-label {
    font-size: 0.72rem;
    font-weight: 700;
    color: #475569;
    text-transform: uppercase;
    letter-spacing: 0.02em;
}
.sa-kpi-icon {
    width: 26px;
    height: 26px;
    border-radius: 8px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 0.86rem;
    flex-shrink: 0;
}
.sa-kpi-value {
    font-size: 1.50rem;
    font-weight: 800;
    line-height: 1.1;
}
.sa-kpi-sub {
    font-size: 0.71rem;
    color: #64748B;
    margin-top: 4px;
    font-weight: 500;
}
.sa-phase-banner {
    border-radius: 15px;
    padding: 12px 16px;
    margin-bottom: 10px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    box-shadow: var(--shadow-sm);
}
.sa-phase-left {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
}
.sa-phase-badge {
    padding: 4px 12px;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 800;
    color: #FFFFFF;
    letter-spacing: 0.03em;
}
.sa-phase-text {
    font-size: 0.87rem;
    font-weight: 600;
}
.sa-phase-clock {
    font-size: 0.79rem;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.78);
}
.sa-cam-standby {
    background: linear-gradient(145deg, #0F172A 0%, #1B365D 55%, #0F4C5C 100%);
    border-radius: 20px;
    padding: 58px 26px;
    text-align: center;
    color: #FFFFFF;
    border: 2px dashed rgba(56, 189, 248, 0.50);
    box-shadow: var(--shadow-md);
    margin: 6px 0 12px 0;
}
.sa-cam-standby-icon {
    font-size: 3.1rem;
    margin-bottom: 10px;
}
.sa-cam-standby-title {
    font-size: 1.18rem;
    font-weight: 800;
    color: #FFFFFF;
    margin-bottom: 6px;
}
.sa-cam-standby-sub {
    font-size: 0.86rem;
    color: #CBD5E1;
    max-width: 480px;
    margin: 0 auto;
    line-height: 1.5;
}
.sa-challenge {
    background: linear-gradient(135deg, #FFFBEB 0%, #FEF3C7 100%);
    border: 2px solid #F59E0B;
    border-radius: 16px;
    padding: 13px 15px;
    margin: 8px 0;
    box-shadow: 0 8px 20px rgba(245, 158, 11, 0.16);
}
.sa-ch-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 0.76rem;
    font-weight: 800;
    color: #92400E;
    letter-spacing: 0.02em;
    gap: 8px;
    flex-wrap: wrap;
}
.sa-ch-action {
    display: flex;
    align-items: center;
    gap: 10px;
    margin: 8px 0;
    font-size: 1.02rem;
    font-weight: 800;
    color: #0F172A;
}
.sa-ch-emoji {
    font-size: 1.4rem;
    background: #FFFFFF;
    width: 40px;
    height: 40px;
    border-radius: 12px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 3px 10px rgba(217, 119, 6, 0.22);
    flex-shrink: 0;
}
.sa-ch-track {
    width: 100%;
    height: 8px;
    background: rgba(217, 119, 6, 0.18);
    border-radius: 999px;
    overflow: hidden;
    margin-top: 6px;
}
.sa-ch-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #F59E0B 0%, #EF4444 100%);
}
.sa-rules-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 8px;
    margin: 8px 0 12px 0;
}
.sa-rule-item {
    border-radius: 12px;
    padding: 8px 11px;
    border: 1px solid transparent;
}
.sa-rule-name {
    font-size: 0.78rem;
    font-weight: 800;
}
.sa-rule-time {
    font-size: 0.72rem;
    color: #334155;
    margin-top: 2px;
    font-weight: 600;
}
.sa-legend {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin: 6px 0 10px 0;
}
.sa-leg-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 11px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 700;
}
.sa-progress-card {
    background: #FFFFFF;
    border: 1px solid var(--border-soft);
    border-radius: 14px;
    padding: 10px 14px;
    margin: 6px 0 10px 0;
    box-shadow: var(--shadow-sm);
}
.sa-progress-top {
    display: flex;
    justify-content: space-between;
    font-size: 0.80rem;
    font-weight: 700;
    color: #1E293B;
    margin-bottom: 6px;
}
.sa-progress-track {
    width: 100%;
    height: 10px;
    background: #E2E8F0;
    border-radius: 999px;
    overflow: hidden;
}
.sa-progress-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #2563EB 0%, #0D9488 55%, #10B981 100%);
}
.sa-chart-card {
    background: #FFFFFF;
    border: 1px solid var(--border-soft);
    border-radius: 18px;
    padding: 16px 18px;
    box-shadow: var(--shadow-sm);
    margin-bottom: 12px;
}
.sa-chart-title {
    font-size: 0.89rem;
    font-weight: 800;
    color: #0F172A;
    margin-bottom: 12px;
}
.sa-donut-wrap {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 20px;
    flex-wrap: wrap;
}
.sa-donut-legend {
    display: flex;
    flex-direction: column;
    gap: 8px;
    font-size: 0.83rem;
    font-weight: 600;
    color: #334155;
}
.sa-dot {
    display: inline-block;
    width: 11px;
    height: 11px;
    border-radius: 3px;
    margin-right: 6px;
}
.sa-bar-list {
    display: flex;
    flex-direction: column;
    gap: 7px;
}
.sa-bar-row {
    display: grid;
    grid-template-columns: 60px 1fr 70px;
    align-items: center;
    gap: 10px;
    font-size: 0.77rem;
}
.sa-bar-lbl {
    font-weight: 700;
    color: #1E293B;
}
.sa-bar-track {
    display: flex;
    height: 13px;
    width: 100%;
    background: #F1F5F9;
    border-radius: 999px;
    overflow: hidden;
}
.sa-bar-stat {
    font-weight: 600;
    color: #475569;
    text-align: right;
    font-size: 0.72rem;
}
div[data-testid="stButton"] > button,
div[data-testid="stDownloadButton"] > button {
    border-radius: 12px !important;
    font-weight: 700 !important;
    font-size: 0.88rem !important;
    padding: 0.55rem 1rem !important;
    border: 1px solid #CBD5E1 !important;
}
div[data-testid="stButton"] > button[kind="primary"],
div[data-testid="stDownloadButton"] > button[kind="primary"] {
    background: linear-gradient(135deg, #1D4ED8 0%, #0D9488 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    box-shadow: 0 6px 18px rgba(29, 78, 216, 0.25) !important;
}
div[data-testid="stDownloadButton"] > button {
    background: linear-gradient(135deg, #059669 0%, #0D9488 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    box-shadow: 0 5px 14px rgba(5, 150, 105, 0.22) !important;
}
div[data-testid="stExpander"] {
    background: #FFFFFF !important;
    border: 1px solid var(--border-soft) !important;
    border-radius: 14px !important;
    box-shadow: var(--shadow-sm);
    margin-bottom: 10px;
}
div[data-testid="stDataFrame"] {
    border-radius: 14px !important;
    overflow: hidden !important;
    border: 1px solid var(--border-soft) !important;
    box-shadow: var(--shadow-sm);
}
div[data-testid="stImage"] img {
    border-radius: 16px !important;
    box-shadow: 0 10px 26px rgba(15, 23, 42, 0.14) !important;
    border: 2px solid #FFFFFF !important;
}
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
</style>
"""
    st.markdown(_clean_html(css), unsafe_allow_html=True)


def render_sidebar_brand():
    st.sidebar.markdown(
        _clean_html("""
        <div class="sa-sidebar-brand">
            <div class="sa-sidebar-logo">🎓</div>
            <div class="sa-sidebar-title">SmartAttend AI</div>
            <div class="sa-sidebar-sub">Khoa CNTT • Đại học Nam Cần Thơ</div>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_hero_header(total_students: int, total_courses: int, liveness_on: bool):
    live_badge = "🛡️ Chống giả mạo: BẬT" if liveness_on else "⚠️ Chống giả mạo: TẮT"
    st.markdown(
        _clean_html(f"""
        <div class="sa-hero">
            <div class="sa-hero-top">
                <div>
                    <div class="sa-hero-eyebrow">Đồ án Cơ sở 2 • Nhận dạng khuôn mặt học sâu</div>
                    <h1 class="sa-hero-title">Hệ thống Điểm danh &amp; Giám sát Hiện diện Thông minh</h1>
                    <p class="sa-hero-desc">Nhận diện thời gian thực, xác thực thực thể sống đa lớp, quản lý môn học theo khung giờ và báo cáo Excel tự động.</p>
                </div>
                <div class="sa-hero-stats">
                    <div class="sa-hero-stat-box">
                        <div class="sa-hero-stat-val">{int(total_students)}</div>
                        <div class="sa-hero-stat-lbl">Sinh viên</div>
                    </div>
                    <div class="sa-hero-stat-box">
                        <div class="sa-hero-stat-val">{int(total_courses)}</div>
                        <div class="sa-hero-stat-lbl">Môn học</div>
                    </div>
                </div>
            </div>
            <div class="sa-hero-pills">
                <span class="sa-pill">🎯 YOLOv8n Phát hiện</span>
                <span class="sa-pill">🧠 FaceNet 512-D</span>
                <span class="sa-pill">{live_badge}</span>
                <span class="sa-pill">🕒 Khung Đúng giờ / Trễ / Vắng</span>
                <span class="sa-pill">🗄️ SQL Server</span>
            </div>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_section_header(
    icon: str,
    title: str,
    subtitle: str = "",
    gradient: str = "linear-gradient(135deg,#1D4ED8,#0D9488)",
):
    sub_html = f'<div class="sa-section-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        _clean_html(f"""
        <div class="sa-section-hdr">
            <div class="sa-section-icon" style="background:{gradient};">{icon}</div>
            <div>
                <div class="sa-section-title">{html.escape(title)}</div>
                {sub_html}
            </div>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_kpi_cards(cards, min_col_px: int = 115):
    items = []
    for c in cards:
        sub_html = f'<div class="sa-kpi-sub">{html.escape(str(c.get("sub", "")))}</div>' if c.get("sub") else ""
        items.append(
            f'<div class="sa-kpi-card">'
            f'<div class="sa-kpi-top-bar" style="background:{c["bar_gradient"]};"></div>'
            f'<div class="sa-kpi-head">'
            f'<span class="sa-kpi-label">{html.escape(str(c["label"]))}</span>'
            f'<span class="sa-kpi-icon" style="background:{c["bg_soft"]};color:{c["color"]};">{c["icon"]}</span>'
            f'</div>'
            f'<div class="sa-kpi-value" style="color:{c["color"]};">{html.escape(str(c["value"]))}</div>'
            f'{sub_html}'
            f'</div>'
        )
    st.markdown(
        f'<div class="sa-kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax({int(min_col_px)}px,1fr));">{"".join(items)}</div>',
        unsafe_allow_html=True,
    )


def render_progress_card(label: str, current: int, total: int):
    pct = min(100, int(round((current / max(total, 1)) * 100)))
    st.markdown(
        _clean_html(f"""
        <div class="sa-progress-card">
            <div class="sa-progress-top">
                <span>{html.escape(label)}</span>
                <span style="color:#0D9488;">{int(current)}/{int(total)} buổi ({pct}%)</span>
            </div>
            <div class="sa-progress-track">
                <div class="sa-progress-fill" style="width:{pct}%;"></div>
            </div>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_rules_pills(session_row):
    t_start = parse_sql_time(session_row.get("GioBatDauLop"))
    t_on = parse_sql_time(session_row.get("HanDungGio"))
    t_late = parse_sql_time(session_row.get("HanTre"))
    t_end = parse_sql_time(session_row.get("GioKetThuc"))
    if not all([t_start, t_on, t_late, t_end]):
        st.info("Buổi học cũ chưa đặt giới hạn khung giờ (mặc định ghi nhận Đúng giờ).")
        return
    s, o, l, e = t_start.strftime("%H:%M"), t_on.strftime("%H:%M"), t_late.strftime("%H:%M"), t_end.strftime("%H:%M")
    rules = [
        ("🟢 Đúng giờ", f"Trước {s} – {o}", "#ECFDF5", "#047857", "#A7F3D0"),
        ("🟠 Trễ", f"Sau {o} – {l}", "#FFFBEB", "#B45309", "#FDE68A"),
        ("🔴 Vắng", f"Sau {l} – {e}", "#FFF1F2", "#BE123C", "#FECDD3"),
        ("⛔ Đóng lớp", f"Sau {e}", "#F1F5F9", "#334155", "#CBD5E1"),
    ]
    blocks = [
        f'<div class="sa-rule-item" style="background:{bg};border-color:{bd};">'
        f'<div class="sa-rule-name" style="color:{fg};">{name}</div>'
        f'<div class="sa-rule-time">{txt}</div></div>'
        for name, txt, bg, fg, bd in rules
    ]
    st.markdown(f'<div class="sa-rules-grid">{"".join(blocks)}</div>', unsafe_allow_html=True)


def render_camera_standby(icon: str, title: str, subtitle: str):
    st.markdown(
        _clean_html(f"""
        <div class="sa-cam-standby">
            <div class="sa-cam-standby-icon">{icon}</div>
            <div class="sa-cam-standby-title">{html.escape(title)}</div>
            <div class="sa-cam-standby-sub">{html.escape(subtitle)}</div>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_legend_bar(sym_ontime="✔", sym_late="●", sym_absent="✘"):
    st.markdown(
        _clean_html(f"""
        <div class="sa-legend">
            <span class="sa-leg-pill" style="background:#ECFDF5;color:#047857;border:1px solid #A7F3D0;">{sym_ontime} Đúng giờ</span>
            <span class="sa-leg-pill" style="background:#FFFBEB;color:#B45309;border:1px solid #FDE68A;">{sym_late} Trễ</span>
            <span class="sa-leg-pill" style="background:#FFF1F2;color:#BE123C;border:1px solid #FECDD3;">{sym_absent} Vắng</span>
            <span class="sa-leg-pill" style="background:#F1F5F9;color:#475569;border:1px solid #CBD5E1;">- Buổi chưa mở</span>
            <span class="sa-leg-pill" style="background:#EFF6FF;color:#1D4ED8;border:1px solid #BFDBFE;">🔤 Sắp xếp AlphaB</span>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_phase_banner(banner_placeholder, session_row, eval_dt, is_test_mode):
    _, note, is_open, phase = evaluate_attendance_status(session_row, eval_dt)
    clock_str = eval_dt.strftime("%H:%M:%S • %d/%m/%Y")
    mode_tag = "Kiểm thử" if is_test_mode else "Thời gian thực"
    palette = {
        "ON_TIME": ("ĐÚNG GIỜ", "#ECFDF5", "#10B981", "#065F46", "#A7F3D0"),
        "LATE": ("TRỄ", "#FFFBEB", "#F59E0B", "#92400E", "#FDE68A"),
        "ABSENT": ("VẮNG", "#FFF1F2", "#F43F5E", "#9F1239", "#FECDD3"),
        "CLOSED": ("ĐÃ ĐÓNG LỚP", "#F1F5F9", "#475569", "#1E293B", "#CBD5E1"),
        "NOT_STARTED": ("CHƯA MỞ", "#EFF6FF", "#3B82F6", "#1E3A8A", "#BFDBFE"),
        "LEGACY": ("MỞ TỰ DO", "#ECFEFF", "#06B6D4", "#155E75", "#A5F3FC"),
    }
    badge, bg, bcolor, fg, border = palette.get(phase, palette["LEGACY"])
    extra = " (vẫn ghi nhận Vắng vào CSDL)" if phase == "ABSENT" else ""
    banner_placeholder.markdown(
        _clean_html(f"""
        <div class="sa-phase-banner" style="background:{bg};border:1.5px solid {border};">
            <div class="sa-phase-left">
                <span class="sa-phase-badge" style="background:{bcolor};">{badge}</span>
                <span class="sa-phase-text" style="color:{fg};">{html.escape(note)}{extra}</span>
            </div>
            <span class="sa-phase-clock" style="color:{fg};">🕒 {clock_str} • {mode_tag}</span>
        </div>
        """),
        unsafe_allow_html=True,
    )
    return is_open, phase


def render_challenge_card(placeholder, active_challenge):
    action = active_challenge.current_action
    emoji, vi_text = ACTION_VI_MAP.get(action, ("🛡️", "Thực hiện xác thực khuôn mặt"))
    rem = active_challenge.remaining_time()
    total_sec = max(float(active_challenge.timeout_sec), 1.0)
    pct = max(0, min(100, int(round((rem / total_sec) * 100))))
    step_num = min(active_challenge.current_idx + 1, len(active_challenge.steps))
    placeholder.markdown(
        _clean_html(f"""
        <div class="sa-challenge">
            <div class="sa-ch-head">
                <span>🛡️ Xác thực: {html.escape(str(active_challenge.student_id))} — {html.escape(str(active_challenge.full_name))}</span>
                <span>Bước {step_num}/{len(active_challenge.steps)} • {rem:.1f}s</span>
            </div>
            <div class="sa-ch-action">
                <span class="sa-ch-emoji">{emoji}</span>
                <span>{html.escape(vi_text)}</span>
            </div>
            <div class="sa-ch-track">
                <div class="sa-ch-fill" style="width:{pct}%;"></div>
            </div>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_donut_chart_html(on_time: int, late: int, absent: int, title: str = "Tỷ lệ chuyên cần & cơ cấu trạng thái"):
    total = on_time + late + absent
    circ = 2 * np.pi * 46
    if total == 0:
        seg_o = seg_l = seg_a = 0.0
        rate_str = "0%"
        center_sub = "Chưa có lượt"
    else:
        seg_o = (on_time / total) * circ
        seg_l = (late / total) * circ
        seg_a = (absent / total) * circ
        rate_str = f"{((on_time + late) / total * 100):.1f}%"
        center_sub = "Chuyên cần"
    pct_o = (on_time / total * 100) if total else 0.0
    pct_l = (late / total * 100) if total else 0.0
    pct_a = (absent / total * 100) if total else 0.0
    svg = (
        f'<svg width="136" height="136" viewBox="0 0 120 120">'
        f'<circle cx="60" cy="60" r="46" fill="none" stroke="#E2E8F0" stroke-width="15"/>'
        f'<circle cx="60" cy="60" r="46" fill="none" stroke="#10B981" stroke-width="15" '
        f'stroke-dasharray="{seg_o:.2f} {circ:.2f}" stroke-dashoffset="0" transform="rotate(-90 60 60)"/>'
        f'<circle cx="60" cy="60" r="46" fill="none" stroke="#F59E0B" stroke-width="15" '
        f'stroke-dasharray="{seg_l:.2f} {circ:.2f}" stroke-dashoffset="-{seg_o:.2f}" transform="rotate(-90 60 60)"/>'
        f'<circle cx="60" cy="60" r="46" fill="none" stroke="#F43F5E" stroke-width="15" '
        f'stroke-dasharray="{seg_a:.2f} {circ:.2f}" stroke-dashoffset="-{(seg_o + seg_l):.2f}" transform="rotate(-90 60 60)"/>'
        f'<text x="60" y="57" text-anchor="middle" font-size="16" font-weight="800" fill="#0F172A">{rate_str}</text>'
        f'<text x="60" y="72" text-anchor="middle" font-size="9" font-weight="600" fill="#64748B">{center_sub}</text>'
        f'</svg>'
    )
    return _clean_html(f"""
    <div class="sa-chart-card">
        <div class="sa-chart-title">🍩 {html.escape(title)}</div>
        <div class="sa-donut-wrap">
            {svg}
            <div class="sa-donut-legend">
                <div><span class="sa-dot" style="background:#10B981;"></span>Đúng giờ: <strong>{on_time}</strong> ({pct_o:.1f}%)</div>
                <div><span class="sa-dot" style="background:#F59E0B;"></span>Trễ: <strong>{late}</strong> ({pct_l:.1f}%)</div>
                <div><span class="sa-dot" style="background:#F43F5E;"></span>Vắng: <strong>{absent}</strong> ({pct_a:.1f}%)</div>
            </div>
        </div>
    </div>
    """)


def render_sessions_bar_html(sessions_detail_df):
    rows_html = []
    if sessions_detail_df is not None and not sessions_detail_df.empty:
        for _, r in sessions_detail_df.iterrows():
            buoi = html.escape(str(r["Buổi"]))
            if r["Trạng thái"] != "Đã mở":
                rows_html.append(
                    f'<div class="sa-bar-row">'
                    f'<span class="sa-bar-lbl" style="color:#94A3B8;">{buoi}</span>'
                    f'<div class="sa-bar-track"></div>'
                    f'<span class="sa-bar-stat" style="color:#94A3B8;">Chưa mở</span>'
                    f'</div>'
                )
            else:
                co, cl, ca = int(r["Đúng giờ"]), int(r["Trễ"]), int(r["Vắng"])
                tot = max(co + cl + ca, 1)
                po, pl, pa = co / tot * 100, cl / tot * 100, ca / tot * 100
                rows_html.append(
                    f'<div class="sa-bar-row">'
                    f'<span class="sa-bar-lbl">{buoi}</span>'
                    f'<div class="sa-bar-track">'
                    f'<div style="width:{po:.1f}%;background:#10B981;"></div>'
                    f'<div style="width:{pl:.1f}%;background:#F59E0B;"></div>'
                    f'<div style="width:{pa:.1f}%;background:#F43F5E;"></div>'
                    f'</div>'
                    f'<span class="sa-bar-stat">{co}/{cl}/{ca}</span>'
                    f'</div>'
                )
    return _clean_html(f"""
    <div class="sa-chart-card">
        <div class="sa-chart-title">📊 Phân bố Đúng giờ / Trễ / Vắng theo từng buổi</div>
        <div class="sa-bar-list">{"".join(rows_html) or '<span style="color:#64748B;">Chưa có dữ liệu buổi học.</span>'}</div>
    </div>
    """)


def draw_modern_bbox(frame, x1, y1, x2, y2, label, color_bgr):
    """Vẽ khung Face-ID góc bo sắc nét + nhãn bán trong suốt hiện đại trên luồng webcam."""
    h, w = frame.shape[:2]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w - 1, x2), min(h - 1, y2)
    cv2.rectangle(frame, (x1, y1), (x2, y2), color_bgr, 1, cv2.LINE_AA)
    clen = max(14, min(28, int(min(x2 - x1, y2 - y1) * 0.24)))
    t = 4
    corners = [
        ((x1, y1), (x1 + clen, y1), (x1, y1 + clen)),
        ((x2, y1), (x2 - clen, y1), (x2, y1 + clen)),
        ((x1, y2), (x1 + clen, y2), (x1, y2 - clen)),
        ((x2, y2), (x2 - clen, y2), (x2, y2 - clen)),
    ]
    for p0, px, py in corners:
        cv2.line(frame, p0, px, color_bgr, t, cv2.LINE_AA)
        cv2.line(frame, p0, py, color_bgr, t, cv2.LINE_AA)
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.54, 2)
    ly1 = max(0, y1 - th - 14)
    ly2 = max(th + 14, y1)
    lx2 = min(w - 1, x1 + tw + 14)
    overlay = frame.copy()
    cv2.rectangle(overlay, (x1, ly1), (lx2, ly2), color_bgr, -1)
    cv2.addWeighted(overlay, 0.88, frame, 0.12, 0, frame)
    cv2.putText(
        frame, label, (x1 + 7, ly2 - 6),
        cv2.FONT_HERSHEY_SIMPLEX, 0.54, (255, 255, 255), 2, cv2.LINE_AA,
    )


def draw_hud_overlay(frame, fps: float, liveness_on: bool, phase: str, banner_ascii: str = ""):
    """Vẽ thanh HUD mờ trên cùng và thanh thử thách dưới cùng trên luồng webcam."""
    fh, fw = frame.shape[:2]
    top_ov = frame.copy()
    cv2.rectangle(top_ov, (0, 0), (fw, 38), (18, 28, 52), -1)
    cv2.addWeighted(top_ov, 0.72, frame, 0.28, 0, frame)
    mode_txt = "LIVENESS: ON" if liveness_on else "LIVENESS: OFF"
    hud_txt = f"SmartAttend AI  |  FPS: {fps:.1f}  |  {mode_txt}  |  PHASE: {phase}"
    cv2.putText(
        frame, hud_txt, (14, 25),
        cv2.FONT_HERSHEY_SIMPLEX, 0.56, (255, 240, 180), 2, cv2.LINE_AA,
    )
    if banner_ascii:
        bot_ov = frame.copy()
        cv2.rectangle(bot_ov, (0, fh - 52), (fw, fh), (15, 36, 78), -1)
        cv2.addWeighted(bot_ov, 0.86, frame, 0.14, 0, frame)
        cv2.line(frame, (0, fh - 52), (fw, fh - 52), (56, 200, 255), 2)
        cv2.putText(
            frame, banner_ascii, (16, fh - 18),
            cv2.FONT_HERSHEY_SIMPLEX, 0.68, (110, 245, 255), 2, cv2.LINE_AA,
        )
