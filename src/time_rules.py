import math
from datetime import date, time, datetime, timedelta

# Tỷ lệ chuẩn theo ví dụ 07:30 -> 11:30 (240 phút):
# Đúng giờ: +30 phút (30/240 = 1/8 = 12.5%)
# Trễ: sau +30 phút đến +100 phút (100/240 = 5/12 = 41.67%)
# Vắng: sau +100 phút đến hết giờ (140/240 = 7/12 = 58.33%)
ON_TIME_RATIO = 30.0 / 240.0
LATE_RATIO = 100.0 / 240.0

SESSION_PRESETS = {
    "Sáng (07:30 - 11:30)": (time(7, 30), time(11, 30), "Sáng"),
    "Trưa (11:30 - 13:30)": (time(11, 30), time(13, 30), "Trưa"),
    "Chiều (13:00 - 17:00)": (time(13, 0), time(17, 0), "Chiều"),
    "Tối (17:30 - 21:30)": (time(17, 30), time(21, 30), "Tối"),
    "Tùy chỉnh": (time(7, 30), time(11, 30), "Tùy chỉnh"),
}


def _round_half_up(value):
    return int(math.floor(value + 0.5))


def parse_sql_time(val):
    """Chuyển đổi an toàn giá trị TIME từ SQL Server (pyodbc / pandas) sang datetime.time."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    if isinstance(val, time):
        return val
    if isinstance(val, datetime):
        return val.time()
    if isinstance(val, timedelta):
        total_sec = int(val.total_seconds()) % 86400
        return time(total_sec // 3600, (total_sec % 3600) // 60, total_sec % 60)
    s = str(val).strip()
    if not s or s.lower() in ("nat", "none"):
        return None
    s = s.split(".")[0]
    parts = s.split(":")
    if len(parts) >= 2:
        return time(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) >= 3 else 0)
    return None


def parse_sql_date(val):
    """Chuyển đổi an toàn giá trị DATE/DATETIME từ SQL Server sang datetime.date."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()[:10]
    if not s or s.lower() in ("nat", "none"):
        return None
    return datetime.strptime(s, "%Y-%m-%d").date()


def calculate_attendance_windows(start_t, end_t, ref_date=None):
    """
    Tính mốc Đúng giờ, Trễ, Vắng theo đúng tỷ lệ 30/240 và 100/240.
    """
    if ref_date is None:
        ref_date = date.today()
    dt_start = datetime.combine(ref_date, start_t)
    dt_end = datetime.combine(ref_date, end_t)

    if dt_end <= dt_start:
        raise ValueError("Giờ kết thúc phải lớn hơn giờ bắt đầu.")

    total_min = int((dt_end - dt_start).total_seconds() // 60)
    if total_min < 15:
        raise ValueError("Thời lượng buổi học phải tối thiểu 15 phút.")

    on_time_min = max(1, _round_half_up(total_min * ON_TIME_RATIO))
    late_cutoff_min = max(on_time_min + 1, _round_half_up(total_min * LATE_RATIO))
    late_cutoff_min = min(late_cutoff_min, total_min - 1)

    dt_on_time = dt_start + timedelta(minutes=on_time_min)
    dt_late = dt_start + timedelta(minutes=late_cutoff_min)

    return {
        "total_min": total_min,
        "on_time_min": on_time_min,
        "late_window_min": late_cutoff_min - on_time_min,
        "absent_window_min": total_min - late_cutoff_min,
        "start_time": dt_start.time(),
        "on_time_end": dt_on_time.time(),
        "late_end": dt_late.time(),
        "end_time": dt_end.time(),
    }


def evaluate_attendance_status(session_row, now_dt):
    """
    Đánh giá trạng thái điểm danh tại thời điểm now_dt.
    Trả về: (trang_thai_luu_db, ghi_chu, cho_phep_ghi_db, ma_giai_doan)
    ma_giai_doan: 'ON_TIME' | 'LATE' | 'ABSENT' | 'CLOSED' | 'NOT_STARTED' | 'LEGACY'
    """
    ngay_hoc = parse_sql_date(session_row.get("NgayHoc"))
    t_start = parse_sql_time(session_row.get("GioBatDauLop"))
    t_on_time = parse_sql_time(session_row.get("HanDungGio"))
    t_late = parse_sql_time(session_row.get("HanTre"))
    t_end = parse_sql_time(session_row.get("GioKetThuc"))

    if not all([ngay_hoc, t_start, t_on_time, t_late, t_end]):
        return "Đúng giờ", "Buổi học cũ (chưa giới hạn khung giờ)", True, "LEGACY"

    dt_on_time = datetime.combine(ngay_hoc, t_on_time)
    dt_late = datetime.combine(ngay_hoc, t_late)
    dt_end = datetime.combine(ngay_hoc, t_end)

    if now_dt.date() < ngay_hoc:
        return "NOT_STARTED", f"Chưa đến ngày học ({ngay_hoc.strftime('%d/%m/%Y')})", False, "NOT_STARTED"
    if now_dt.date() > ngay_hoc or now_dt > dt_end:
        return "CLOSED", f"Đã hết giờ mở lớp lúc {t_end.strftime('%H:%M')}", False, "CLOSED"

    if now_dt <= dt_on_time:
        return "Đúng giờ", f"Đúng giờ (trước/đến {t_on_time.strftime('%H:%M')})", True, "ON_TIME"

    if now_dt <= dt_late:
        late_min = max(1, math.ceil((now_dt - dt_on_time).total_seconds() / 60))
        return (
            "Trễ",
            f"Trễ {late_min} phút (khung {t_on_time.strftime('%H:%M')}–{t_late.strftime('%H:%M')})",
            True,
            "LATE",
        )

    return (
        "Vắng",
        f"Điểm danh sau {t_late.strftime('%H:%M')} - tính Vắng",
        True,
        "ABSENT",
    )


def format_rules_rows(session_row):
    """Tạo bảng mô tả khung điều kiện điểm danh cho buổi học."""
    t_start = parse_sql_time(session_row.get("GioBatDauLop"))
    t_on_time = parse_sql_time(session_row.get("HanDungGio"))
    t_late = parse_sql_time(session_row.get("HanTre"))
    t_end = parse_sql_time(session_row.get("GioKetThuc"))

    if not all([t_start, t_on_time, t_late, t_end]):
        return [
            {
                "Phân loại": "Chưa giới hạn",
                "Khung thời gian": "Buổi học cũ không có cấu hình giờ",
                "Ghi nhận CSDL": "Đúng giờ",
            }
        ]

    s = t_start.strftime("%H:%M")
    o = t_on_time.strftime("%H:%M")
    l = t_late.strftime("%H:%M")
    e = t_end.strftime("%H:%M")

    return [
        {"Phân loại": "Đúng giờ", "Khung thời gian": f"Trước {s} – {o}", "Ghi nhận CSDL": "Đúng giờ"},
        {"Phân loại": "Trễ", "Khung thời gian": f"Sau {o} – {l}", "Ghi nhận CSDL": "Trễ"},
        {"Phân loại": "Vắng", "Khung thời gian": f"Sau {l} – {e}", "Ghi nhận CSDL": "Vắng"},
        {"Phân loại": "Đóng lớp", "Khung thời gian": f"Sau {e}", "Ghi nhận CSDL": "Ngừng ghi nhận"},
    ]
