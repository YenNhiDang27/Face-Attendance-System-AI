import io
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from time_rules import parse_sql_date, parse_sql_time

VI_CHAR_ORDER = (
    "0123456789"
    "aàáảãạăằắẳẵặâầấẩẫậ"
    "bcdđeèéẻẽẹêềếểễệ"
    "fghiìíỉĩịjklmnoòóỏõọôồốổỗộơờớởỡợ"
    "pqrstuùúủũụưừứửữựvwxyỳýỷỹỵz"
)
VI_RANK = {ch: idx for idx, ch in enumerate(VI_CHAR_ORDER)}

SYM_ONTIME = "✔"
SYM_LATE = "●"
SYM_ABSENT = "✘"
SYM_PENDING = "-"
SYM_EXCUSED = "P"



def _vi_word_key(word):
    return tuple(VI_RANK.get(ch, 999 + ord(ch)) for ch in str(word).lower())


def vietnamese_name_sort_key(full_name, student_id=""):
    """Khóa sắp xếp AlphaB chuẩn tên tiếng Việt: Tên -> Họ & tên đệm -> Mã SV."""
    parts = [p for p in str(full_name or "").strip().split() if p]
    if not parts:
        return (((),), str(student_id or "").lower())
    given = parts[-1]
    family_middle = parts[:-1]
    return (tuple(_vi_word_key(w) for w in ([given] + family_middle)), str(student_id or "").lower())


def sort_df_vietnamese_alpha(df, name_col="Họ và tên", id_col="Mã SV"):
    if df is None or df.empty:
        return df.copy()
    out = df.copy()
    out["_sort_key"] = [
        vietnamese_name_sort_key(n, sid)
        for n, sid in zip(out[name_col], out[id_col])
    ]
    out = out.sort_values("_sort_key").drop(columns=["_sort_key"]).reset_index(drop=True)
    if "STT" in out.columns:
        out["STT"] = range(1, len(out) + 1)
    else:
        out.insert(0, "STT", range(1, len(out) + 1))
    return out


def status_to_symbol(status_val):
    s = str(status_val or "").strip()
    if s in ("Đúng giờ", "Có mặt"):
        return SYM_ONTIME
    if s == "Trễ":
        return SYM_LATE
    if s == "Có phép":
        return SYM_EXCUSED
    return SYM_ABSENT
    


def build_course_summary(course_row, students_df, sessions_df, attendance_raw_df):
    """
    Tạo ma trận thống kê tổng hợp 1 môn học (đủ N buổi, sắp xếp AlphaB).
    Trả về: (matrix_df, session_cols, sessions_detail_df, num_opened)
    """
    total_planned = int(course_row.get("TongSoBuoi") or 10)

    if students_df is None or students_df.empty:
        students_sorted = pd.DataFrame(columns=["STT", "Mã SV", "Họ và tên", "Lớp"])
    else:
        renamed = students_df.rename(columns={"MaSV": "Mã SV", "HoTen": "Họ và tên", "Lop": "Lớp"})
        students_sorted = sort_df_vietnamese_alpha(renamed, name_col="Họ và tên", id_col="Mã SV")

    session_by_order = {}
    if sessions_df is not None and not sessions_df.empty:
        fallback_order = 1
        for _, srow in sessions_df.iterrows():
            ord_val = srow.get("SoThuTuBuoi")
            if pd.notna(ord_val):
                ord_int = int(ord_val)
            else:
                while fallback_order in session_by_order:
                    fallback_order += 1
                ord_int = fallback_order
            session_by_order[ord_int] = srow.to_dict()

    max_order = max([total_planned] + list(session_by_order.keys()))
    session_cols = [f"Buổi {i}" for i in range(1, max_order + 1)]
    num_opened = len(session_by_order)

    att_lookup = {}
    if attendance_raw_df is not None and not attendance_raw_df.empty:
        for _, arow in attendance_raw_df.iterrows():
            att_lookup[(int(arow["MaBuoi"]), str(arow["MaSV"]))] = str(arow["TrangThai"])

    rows = []
    for _, stu in students_sorted.iterrows():
        sid = str(stu["Mã SV"])
        row_dict = {
            "STT": int(stu["STT"]),
            "Mã SV": sid,
            "Họ và tên": str(stu["Họ và tên"]),
            "Lớp": str(stu.get("Lớp", "")),
        }
        c_ontime = 0
        c_late = 0
        c_absent = 0

        for idx in range(1, max_order + 1):
            col_name = f"Buổi {idx}"
            if idx not in session_by_order:
                row_dict[col_name] = SYM_PENDING
            else:
                ma_buoi = int(session_by_order[idx]["MaBuoi"])
                st_val = att_lookup.get((ma_buoi, sid), "Vắng")
                sym = status_to_symbol(st_val)
                row_dict[col_name] = sym
                if sym == SYM_ONTIME:
                    c_ontime += 1
                elif sym == SYM_LATE:
                    c_late += 1
                else:
                    c_absent += 1

        rate = ((c_ontime + c_late) / num_opened * 100.0) if num_opened > 0 else 0.0
        absent_ratio = (c_absent / total_planned) if total_planned > 0 else 0.0
        if num_opened == 0:
            eval_note = "Chưa có buổi học"
        elif absent_ratio > 0.5:
            eval_note = "Cảnh báo cấm thi (>50% vắng)"
        else:
            eval_note = "Đủ điều kiện"

        row_dict["Đúng giờ"] = c_ontime
        row_dict["Trễ"] = c_late
        row_dict["Vắng"] = c_absent
        row_dict["Chuyên cần (%)"] = round(rate, 1)
        row_dict["Đánh giá"] = eval_note
        rows.append(row_dict)

    cols = (
        ["STT", "Mã SV", "Họ và tên", "Lớp"]
        + session_cols
        + ["Đúng giờ", "Trễ", "Vắng", "Chuyên cần (%)", "Đánh giá"]
    )
    matrix_df = pd.DataFrame(rows, columns=cols)

    detail_rows = []
    total_sv = len(students_sorted)
    for idx in range(1, max_order + 1):
        if idx in session_by_order:
            sr = session_by_order[idx]
            col_name = f"Buổi {idx}"
            cnt_o = int((matrix_df[col_name] == SYM_ONTIME).sum()) if not matrix_df.empty else 0
            cnt_l = int((matrix_df[col_name] == SYM_LATE).sum()) if not matrix_df.empty else 0
            cnt_a = int((matrix_df[col_name] == SYM_ABSENT).sum()) if not matrix_df.empty else 0
            ng = parse_sql_date(sr.get("NgayHoc"))
            t_bd = parse_sql_time(sr.get("GioBatDauLop"))
            t_kt = parse_sql_time(sr.get("GioKetThuc"))
            t_dg = parse_sql_time(sr.get("HanDungGio"))
            t_tr = parse_sql_time(sr.get("HanTre"))
            detail_rows.append({
                "Buổi": f"Buổi {idx}",
                "Trạng thái": "Đã mở",
                "Ngày học": ng.strftime("%d/%m/%Y") if ng else "-",
                "Ca học": str(sr.get("CaHoc") or "-"),
                "Khung giờ": f"{t_bd.strftime('%H:%M')}–{t_kt.strftime('%H:%M')}" if (t_bd and t_kt) else "-",
                "Hạn đúng giờ": t_dg.strftime("%H:%M") if t_dg else "-",
                "Hạn trễ": t_tr.strftime("%H:%M") if t_tr else "-",
                "Đúng giờ": cnt_o,
                "Trễ": cnt_l,
                "Vắng": cnt_a,
                "Tổng SV": total_sv,
            })
        else:
            detail_rows.append({
                "Buổi": f"Buổi {idx}",
                "Trạng thái": "Chưa mở",
                "Ngày học": "-",
                "Ca học": "-",
                "Khung giờ": "-",
                "Hạn đúng giờ": "-",
                "Hạn trễ": "-",
                "Đúng giờ": 0,
                "Trễ": 0,
                "Vắng": 0,
                "Tổng SV": total_sv,
            })

    sessions_detail_df = pd.DataFrame(detail_rows)
    return matrix_df, session_cols, sessions_detail_df, num_opened


def style_course_matrix_for_ui(matrix_df, session_cols):
    """Tô màu ô ✔ (xanh), ● (cam), ✘ (đỏ) ngay trên bảng Streamlit."""
    def _color_cell(val):
        if val == SYM_ONTIME:
            return "color: #1E8449; background-color: #E9F7EF; font-weight: 700; text-align: center;"
        if val == SYM_LATE:
            return "color: #D35400; background-color: #FEF5E7; font-weight: 700; text-align: center;"
        if val == SYM_ABSENT:
            return "color: #C0392B; background-color: #FDEDEC; font-weight: 700; text-align: center;"
        if val == SYM_PENDING:
            return "color: #95A5A6; text-align: center;"
        if val == SYM_EXCUSED:
            return "color: #1D4ED8; background-color: #EFF6FF; font-weight: 700; text-align: center;"
        return ""

    styler = matrix_df.style
    if hasattr(styler, "map"):
        return styler.map(_color_cell, subset=session_cols)
    return styler.applymap(_color_cell, subset=session_cols)


def _excel_styles():
    thin = Side(border_style="thin", color="BFBFBF")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    return {
        "border": border_all,
        "fill_header": PatternFill("solid", fgColor="1B365D"),
        "fill_sub": PatternFill("solid", fgColor="EBF1F8"),
        "fill_ontime": PatternFill("solid", fgColor="E9F7EF"),
        "fill_late": PatternFill("solid", fgColor="FEF5E7"),
        "fill_absent": PatternFill("solid", fgColor="FDEDEC"),
        "fill_pending": PatternFill("solid", fgColor="F4F6F7"),
        "fill_total": PatternFill("solid", fgColor="EAECEE"),
        "font_title": Font(name="Times New Roman", size=14, bold=True, color="1B365D"),
        "font_meta": Font(name="Times New Roman", size=11, italic=True, color="333333"),
        "font_header": Font(name="Times New Roman", size=11, bold=True, color="FFFFFF"),
        "font_bold": Font(name="Times New Roman", size=11, bold=True, color="111111"),
        "font_normal": Font(name="Times New Roman", size=11, color="111111"),
        "font_ontime": Font(name="Segoe UI Symbol", size=12, bold=True, color="1E8449"),
        "font_late": Font(name="Segoe UI Symbol", size=12, bold=True, color="D35400"),
        "font_absent": Font(name="Segoe UI Symbol", size=12, bold=True, color="C0392B"),
        "font_pending": Font(name="Times New Roman", size=11, color="7F8C8D"),
        "fill_excused": PatternFill("solid", fgColor="EFF6FF"),
        "font_excused": Font(name="Times New Roman", size=11, bold=True, color="1D4ED8"),

    }


def _auto_fit_columns(ws, min_w=8, max_w=36):
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            if cell.row <= 3:
                continue
            val = "" if cell.value is None else str(cell.value)
            max_len = max(max_len, len(val))
        ws.column_dimensions[col_letter].width = max(min_w, min(max_w, max_len + 4))


def _write_simple_sheet(wb, title, df, styles):
    ws = wb.create_sheet(title=title)
    if df is None or df.empty:
        ws["A1"] = "Không có dữ liệu."
        ws["A1"].font = styles["font_meta"]
        return

    headers = list(df.columns)
    for c_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=c_idx, value=h)
        cell.font = styles["font_header"]
        cell.fill = styles["fill_header"]
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = styles["border"]
    ws.row_dimensions[1].height = 24

    for r_idx, (_, rdata) in enumerate(df.iterrows(), 2):
        for c_idx, h in enumerate(headers, 1):
            val = rdata[h]
            if pd.isna(val):
                val = "-"
            elif isinstance(val, pd.Timestamp):
                val = val.strftime("%d/%m/%Y %H:%M:%S")
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.font = styles["font_normal"]
            cell.border = styles["border"]
            cell.alignment = Alignment(horizontal="center" if c_idx == 1 else "left", vertical="center")
    _auto_fit_columns(ws, min_w=12, max_w=42)


def export_session_excel(session_row, df_report, df_rules, df_spoof, course_row=None):
    """Xuất file Excel thống kê đẹp cho 1 buổi học (xếp AlphaB, tô màu Đúng giờ/Trễ/Vắng)."""
    styles = _excel_styles()
    wb = Workbook()
    ws = wb.active
    ws.title = "ThongKeBuoiHoc"

    df_sorted = sort_df_vietnamese_alpha(df_report, name_col="Họ và tên", id_col="Mã SV")
    if not df_sorted.empty:
        df_sorted.insert(4, "Ký hiệu", [status_to_symbol(s) for s in df_sorted["Trạng thái"]])

    ng = parse_sql_date(session_row.get("NgayHoc"))
    t_bd = parse_sql_time(session_row.get("GioBatDauLop"))
    t_kt = parse_sql_time(session_row.get("GioKetThuc"))
    so_buoi = session_row.get("SoThuTuBuoi")
    ten_mon = course_row["TenMonHoc"] if course_row else session_row.get("TenMonHoc", "")
    buoi_tag = f"Buổi {int(so_buoi)}" if pd.notna(so_buoi) else f"Buổi #{session_row.get('MaBuoi', '')}"
    khung_gio = f"{t_bd.strftime('%H:%M')}–{t_kt.strftime('%H:%M')}" if (t_bd and t_kt) else "Không giới hạn"

    headers = list(df_sorted.columns) if not df_sorted.empty else [
        "STT", "Mã SV", "Họ và tên", "Lớp", "Ký hiệu", "Trạng thái",
        "Thời gian điểm danh", "Độ tin cậy Cosine", "Xác thực", "Ghi chú",
    ]
    last_col = get_column_letter(len(headers))

    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"] = f"BẢNG THỐNG KÊ ĐIỂM DANH BUỔI HỌC — {str(ten_mon).upper()}"
    ws["A1"].font = styles["font_title"]
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(f"A2:{last_col}2")
    ws["A2"] = (
        f"{buoi_tag} | Ngày: {ng.strftime('%d/%m/%Y') if ng else '-'} | "
        f"Ca: {session_row.get('CaHoc') or '-'} ({khung_gio}) | "
        f"Quy ước: {SYM_ONTIME} Đúng giờ   |   {SYM_LATE} Trễ   |   {SYM_ABSENT} Vắng"
    )
    ws["A2"].font = styles["font_meta"]
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

    on_time_cnt = int(df_sorted["Trạng thái"].isin(["Đúng giờ", "Có mặt"]).sum()) if not df_sorted.empty else 0
    late_cnt = int((df_sorted["Trạng thái"] == "Trễ").sum()) if not df_sorted.empty else 0
    absent_cnt = int(df_sorted["Trạng thái"].isin(["Vắng", "Vắng mặt"]).sum()) if not df_sorted.empty else 0
    total_sv = len(df_sorted)
    rate = ((on_time_cnt + late_cnt) / total_sv * 100.0) if total_sv > 0 else 0.0

    ws.merge_cells(f"A3:{last_col}3")
    ws["A3"] = (
        f"Tổng SV: {total_sv}   |   Đúng giờ: {on_time_cnt}   |   "
        f"Trễ: {late_cnt}   |   Vắng: {absent_cnt}   |   Chuyên cần: {rate:.1f}%"
    )
    ws["A3"].font = styles["font_bold"]
    ws["A3"].fill = styles["fill_sub"]
    ws["A3"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[3].height = 22

    header_row = 5
    for c_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=header_row, column=c_idx, value=h)
        cell.font = styles["font_header"]
        cell.fill = styles["fill_header"]
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = styles["border"]
    ws.row_dimensions[header_row].height = 26

    for r_offset, (_, rdata) in enumerate(df_sorted.iterrows(), 1):
        r_num = header_row + r_offset
        st_val = str(rdata.get("Trạng thái", ""))
        for c_idx, h in enumerate(headers, 1):
            val = rdata[h]
            if pd.isna(val):
                val = "-"
            elif isinstance(val, pd.Timestamp):
                val = val.strftime("%d/%m/%Y %H:%M:%S")
            cell = ws.cell(row=r_num, column=c_idx, value=val)
            cell.border = styles["border"]
            cell.font = styles["font_normal"]
            cell.alignment = Alignment(
                horizontal="left" if h in ("Họ và tên", "Xác thực", "Ghi chú") else "center",
                vertical="center",
            )
            if h in ("Ký hiệu", "Trạng thái"):
                if st_val in ("Đúng giờ", "Có mặt"):
                    cell.font = styles["font_ontime"] if h == "Ký hiệu" else Font(name="Times New Roman", size=11, bold=True, color="1E8449")
                    cell.fill = styles["fill_ontime"]
                elif st_val == "Trễ":
                    cell.font = styles["font_late"] if h == "Ký hiệu" else Font(name="Times New Roman", size=11, bold=True, color="D35400")
                    cell.fill = styles["fill_late"]
                else:
                    cell.font = styles["font_absent"] if h == "Ký hiệu" else Font(name="Times New Roman", size=11, bold=True, color="C0392B")
                    cell.fill = styles["fill_absent"]

    _auto_fit_columns(ws, min_w=9, max_w=34)
    _write_simple_sheet(wb, "KhungThoiGian", df_rules, styles)
    if df_spoof is not None and not df_spoof.empty:
        _write_simple_sheet(wb, "CanhBaoGiaMao", df_spoof, styles)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_course_excel(course_row, matrix_df, session_cols, sessions_detail_df, df_spoof_course):
    """
    Xuất file Excel Thống kê Tổng hợp Môn học (đủ 10 buổi):
    - Xếp danh sách SV theo AlphaB tiếng Việt
    - Cột buổi học tô màu ✔ xanh (Đúng giờ), ● cam (Trễ), ✘ đỏ (Vắng), - (Chưa mở)
    - Cột tổng hợp Đúng giờ, Trễ, Vắng, Chuyên cần (%), Đánh giá + hàng tổng kết
    """
    styles = _excel_styles()
    wb = Workbook()
    ws = wb.active
    ws.title = "TongHopMonHoc"

    headers = list(matrix_df.columns)
    last_col = get_column_letter(len(headers))

    d_start = parse_sql_date(course_row.get("NgayBatDau"))
    d_end = parse_sql_date(course_row.get("NgayKetThuc"))
    d_start_s = d_start.strftime("%d/%m/%Y") if d_start else "-"
    d_end_s = d_end.strftime("%d/%m/%Y") if d_end else "-"
    total_planned = int(course_row.get("TongSoBuoi") or len(session_cols))
    opened_cnt = int((sessions_detail_df["Trạng thái"] == "Đã mở").sum()) if not sessions_detail_df.empty else 0

    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"] = f"BẢNG THỐNG KÊ TỔNG HỢP ĐIỂM DANH MÔN HỌC: {str(course_row.get('TenMonHoc', '')).upper()}"
    ws["A1"].font = styles["font_title"]
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(f"A2:{last_col}2")
    ws["A2"] = (
        f"Thời gian học: {d_start_s} – {d_end_s}   |   "
        f"Tiến độ: {opened_cnt}/{total_planned} buổi   |   "
        f"Sắp xếp: Danh sách AlphaB (theo tên tiếng Việt)"
    )
    ws["A2"].font = styles["font_meta"]
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

    ws.merge_cells(f"A3:{last_col}3")
    ws["A3"] = (
        f"Chú thích ký hiệu:   {SYM_ONTIME} (Xanh lá) = Đúng giờ   |   "
        f"{SYM_LATE} (Cam) = Trễ   |   {SYM_ABSENT} (Đỏ) = Vắng   |   "
        f"{SYM_PENDING} = Buổi chưa mở"
    )
    ws["A3"].font = styles["font_bold"]
    ws["A3"].fill = styles["fill_sub"]
    ws["A3"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[3].height = 22

    header_row = 5
    for c_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=header_row, column=c_idx, value=h)
        cell.font = styles["font_header"]
        cell.fill = styles["fill_header"]
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = styles["border"]
    ws.row_dimensions[header_row].height = 28

    session_col_set = set(session_cols)
    for r_offset, (_, rdata) in enumerate(matrix_df.iterrows(), 1):
        r_num = header_row + r_offset
        ws.row_dimensions[r_num].height = 21
        for c_idx, h in enumerate(headers, 1):
            val = rdata[h]
            cell = ws.cell(row=r_num, column=c_idx, value=val)
            cell.border = styles["border"]
            cell.alignment = Alignment(
                horizontal="left" if h in ("Họ và tên", "Đánh giá") else "center",
                vertical="center",
            )
            if h in session_col_set:
                if val == SYM_ONTIME:
                    cell.font = styles["font_ontime"]
                    cell.fill = styles["fill_ontime"]
                elif val == SYM_LATE:
                    cell.font = styles["font_late"]
                    cell.fill = styles["fill_late"]
                elif val == SYM_ABSENT:
                    cell.font = styles["font_absent"]
                    cell.fill = styles["fill_absent"]
                else:
                    cell.font = styles["font_pending"]
                    cell.fill = styles["fill_pending"]
            elif h == "Đúng giờ":
                cell.font = Font(name="Times New Roman", size=11, bold=True, color="1E8449")
                cell.fill = styles["fill_ontime"]
            elif h == "Trễ":
                cell.font = Font(name="Times New Roman", size=11, bold=True, color="D35400")
                cell.fill = styles["fill_late"]
            elif h == "Vắng":
                cell.font = Font(name="Times New Roman", size=11, bold=True, color="C0392B")
                cell.fill = styles["fill_absent"]
            elif h == "Đánh giá" and "Cảnh báo" in str(val):
                cell.font = Font(name="Times New Roman", size=11, bold=True, color="C0392B")
                cell.fill = styles["fill_absent"]
            else:
                cell.font = styles["font_normal"]

    # Hàng tổng kết cuối bảng
    if not matrix_df.empty:
        total_row = header_row + len(matrix_df) + 1
        ws.row_dimensions[total_row].height = 24
        ws.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=4)
        lbl_cell = ws.cell(row=total_row, column=1, value=f"TỔNG CỘNG ({len(matrix_df)} SINH VIÊN)")
        lbl_cell.font = styles["font_bold"]
        lbl_cell.alignment = Alignment(horizontal="center", vertical="center")
        for c in range(1, 5):
            ws.cell(row=total_row, column=c).fill = styles["fill_total"]
            ws.cell(row=total_row, column=c).border = styles["border"]

        for c_idx, h in enumerate(headers, 1):
            if c_idx <= 4:
                continue
            cell = ws.cell(row=total_row, column=c_idx)
            cell.fill = styles["fill_total"]
            cell.border = styles["border"]
            cell.font = styles["font_bold"]
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if h in session_col_set:
                co = int((matrix_df[h] == SYM_ONTIME).sum())
                cl = int((matrix_df[h] == SYM_LATE).sum())
                ca = int((matrix_df[h] == SYM_ABSENT).sum())
                cell.value = f"{co}/{cl}/{ca}" if (co + cl + ca) > 0 else "-"
            elif h in ("Đúng giờ", "Trễ", "Vắng"):
                cell.value = int(matrix_df[h].sum())
            elif h == "Chuyên cần (%)":
                cell.value = f"{matrix_df[h].mean():.1f}%"
            elif h == "Đánh giá":
                cell.value = "ĐG/Trễ/Vắng"

    _auto_fit_columns(ws, min_w=9, max_w=32)
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 26
    ws.column_dimensions["D"].width = 13

    _write_simple_sheet(wb, "ChiTietCacBuoi", sessions_detail_df, styles)
    if df_spoof_course is not None and not df_spoof_course.empty:
        _write_simple_sheet(wb, "CanhBaoGiaMao", df_spoof_course, styles)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
