import pyodbc
import pandas as pd


class AttendanceDB:
    def __init__(self, server="localhost", database="FaceAttendanceDB"):
        self.server = server
        self.database = database
        self.driver = self._detect_driver()
        self.conn_str = (
            f"DRIVER={{{self.driver}}};"
            f"SERVER={self.server};"
            f"DATABASE={self.database};"
            "Trusted_Connection=yes;"
            "TrustServerCertificate=yes;"
        )

    @staticmethod
    def _detect_driver():
        installed = pyodbc.drivers()
        for drv in [
            "ODBC Driver 18 for SQL Server",
            "ODBC Driver 17 for SQL Server",
            "SQL Server Native Client 11.0",
            "SQL Server",
        ]:
            if drv in installed:
                return drv
        raise RuntimeError(
            "Khong tim thay ODBC Driver cho SQL Server. "
            "Hay cai 'ODBC Driver 17 for SQL Server' cua Microsoft."
        )

    def get_connection(self):
        return pyodbc.connect(self.conn_str, timeout=5)

    def test_connection(self):
        with self.get_connection() as conn:
            conn.cursor().execute("SELECT 1")
        self.ensure_schema()
        return True

    def ensure_schema(self):
        """Tự động đảm bảo đủ 7 bảng: MonHoc, SinhVien, BuoiHoc, DiemDanh, CanhBaoGiaMao, NguoiDung, NhatKyChinhSua."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                IF OBJECT_ID('MonHoc', 'U') IS NULL
                    CREATE TABLE MonHoc (
                        MaMon INT IDENTITY(1,1) PRIMARY KEY,
                        TenMonHoc NVARCHAR(150) NOT NULL,
                        NgayBatDau DATE NOT NULL,
                        NgayKetThuc DATE NOT NULL,
                        TongSoBuoi INT NOT NULL DEFAULT 10,
                        NgayTao DATETIME DEFAULT GETDATE()
                    );
                """
            )
            cur.execute("IF COL_LENGTH('BuoiHoc', 'MaMon') IS NULL ALTER TABLE BuoiHoc ADD MaMon INT NULL;")
            cur.execute("IF COL_LENGTH('BuoiHoc', 'SoThuTuBuoi') IS NULL ALTER TABLE BuoiHoc ADD SoThuTuBuoi INT NULL;")
            cur.execute(
                """
                IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_BuoiHoc_MonHoc')
                    ALTER TABLE BuoiHoc ADD CONSTRAINT FK_BuoiHoc_MonHoc FOREIGN KEY (MaMon) REFERENCES MonHoc(MaMon);
                """
            )
            cur.execute("IF COL_LENGTH('BuoiHoc', 'CaHoc') IS NULL ALTER TABLE BuoiHoc ADD CaHoc NVARCHAR(30) NULL;")
            cur.execute("IF COL_LENGTH('BuoiHoc', 'GioBatDauLop') IS NULL ALTER TABLE BuoiHoc ADD GioBatDauLop TIME NULL;")
            cur.execute("IF COL_LENGTH('BuoiHoc', 'GioKetThuc') IS NULL ALTER TABLE BuoiHoc ADD GioKetThuc TIME NULL;")
            cur.execute("IF COL_LENGTH('BuoiHoc', 'HanDungGio') IS NULL ALTER TABLE BuoiHoc ADD HanDungGio TIME NULL;")
            cur.execute("IF COL_LENGTH('BuoiHoc', 'HanTre') IS NULL ALTER TABLE BuoiHoc ADD HanTre TIME NULL;")
            cur.execute("IF COL_LENGTH('BuoiHoc', 'ThoiLuongPhut') IS NULL ALTER TABLE BuoiHoc ADD ThoiLuongPhut INT NULL;")
            cur.execute("IF COL_LENGTH('DiemDanh', 'GhiChu') IS NULL ALTER TABLE DiemDanh ADD GhiChu NVARCHAR(250) NULL;")
            cur.execute(
                """
                IF COL_LENGTH('DiemDanh', 'PhuongThucXacThuc') IS NULL
                    ALTER TABLE DiemDanh ADD PhuongThucXacThuc NVARCHAR(80) DEFAULT N'Khuôn mặt + Liveness';
                """
            )
            cur.execute(
                """
                IF OBJECT_ID('CanhBaoGiaMao', 'U') IS NULL
                    CREATE TABLE CanhBaoGiaMao (
                        MaCanhBao INT IDENTITY(1,1) PRIMARY KEY,
                        MaBuoi INT NOT NULL FOREIGN KEY REFERENCES BuoiHoc(MaBuoi),
                        MaSV_NghiNgo NVARCHAR(30) NULL,
                        LyDo NVARCHAR(250) NOT NULL,
                        DuongDanAnh NVARCHAR(300) NULL,
                        ThoiGian DATETIME DEFAULT GETDATE()
                    );
                """
            )
            cur.execute(
                """
                IF OBJECT_ID('NguoiDung', 'U') IS NULL
                    CREATE TABLE NguoiDung (
                        MaNguoiDung INT IDENTITY(1,1) PRIMARY KEY,
                        TenDangNhap NVARCHAR(50) NOT NULL UNIQUE,
                        HoTen NVARCHAR(100) NOT NULL,
                        MatKhauHash NVARCHAR(256) NOT NULL,
                        VaiTro NVARCHAR(20) NOT NULL,
                        TrangThai BIT NOT NULL DEFAULT 1,
                        NgayTao DATETIME DEFAULT GETDATE()
                    );
                """
            )
            cur.execute(
                """
                IF OBJECT_ID('NhatKyChinhSua', 'U') IS NULL
                    CREATE TABLE NhatKyChinhSua (
                        MaLog INT IDENTITY(1,1) PRIMARY KEY,
                        ThoiGian DATETIME DEFAULT GETDATE(),
                        NguoiThucHien NVARCHAR(50) NOT NULL,
                        VaiTro NVARCHAR(20) NOT NULL,
                        HanhDong NVARCHAR(80) NOT NULL,
                        DoiTuong NVARCHAR(100) NOT NULL,
                        GiaTriCu NVARCHAR(250) NULL,
                        GiaTriMoi NVARCHAR(250) NULL,
                        LyDo NVARCHAR(250) NULL
                    );
                """
            )
            conn.commit()

    # -------------------- SINH VIÊN --------------------
    def sync_students_from_pkl(self, students_dict):
        if not students_dict:
            return
        with self.get_connection() as conn:
            cur = conn.cursor()
            for sid, info in students_dict.items():
                cur.execute(
                    """
                    IF NOT EXISTS (SELECT 1 FROM SinhVien WHERE MaSV = ?)
                        INSERT INTO SinhVien (MaSV, HoTen) VALUES (?, ?)
                    """,
                    (sid, sid, info.get("full_name", sid)),
                )
            conn.commit()

    def upsert_student(self, student_id, full_name, class_name="DH23TIN05"):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                IF EXISTS (SELECT 1 FROM SinhVien WHERE MaSV = ?)
                    UPDATE SinhVien SET HoTen = ?, Lop = ? WHERE MaSV = ?
                ELSE
                    INSERT INTO SinhVien (MaSV, HoTen, Lop) VALUES (?, ?, ?)
                """,
                (student_id, full_name, class_name, student_id, student_id, full_name, class_name),
            )
            conn.commit()

    def update_student(self, student_id, full_name, class_name, actor_user="system", actor_role="ADMIN", reason="Cập nhật hồ sơ"):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT HoTen, Lop FROM SinhVien WHERE MaSV = ?", (student_id,))
            row = cur.fetchone()
            old_val = f"{row[0]} ({row[1]})" if row else "-"
            cur.execute(
                "UPDATE SinhVien SET HoTen = ?, Lop = ? WHERE MaSV = ?",
                (full_name, class_name, student_id),
            )
            conn.commit()
        self.log_audit(actor_user, actor_role, "SUA_SINH_VIEN", student_id, old_val, f"{full_name} ({class_name})", reason)

    def delete_student(self, student_id, actor_user="system", actor_role="ADMIN", reason="Xóa hồ sơ"):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT HoTen, Lop FROM SinhVien WHERE MaSV = ?", (student_id,))
            row = cur.fetchone()
            old_val = f"{row[0]} ({row[1]})" if row else student_id
            cur.execute("DELETE FROM DiemDanh WHERE MaSV = ?", (student_id,))
            cur.execute("DELETE FROM SinhVien WHERE MaSV = ?", (student_id,))
            conn.commit()
        self.log_audit(actor_user, actor_role, "XOA_SINH_VIEN", student_id, old_val, "Đã xóa", reason)

    def get_all_students(self):
        query = "SELECT MaSV, HoTen, Lop, NgayDangKy FROM SinhVien ORDER BY MaSV"
        with self.get_connection() as conn:
            return pd.read_sql(query, conn)

    # -------------------- MÔN HỌC (KHUNG N BUỔI) --------------------
    def create_course(self, ten_mon, ngay_bat_dau, ngay_ket_thuc, tong_so_buoi=10):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO MonHoc (TenMonHoc, NgayBatDau, NgayKetThuc, TongSoBuoi)
                OUTPUT INSERTED.MaMon
                VALUES (?, ?, ?, ?)
                """,
                (
                    ten_mon,
                    ngay_bat_dau.strftime("%Y-%m-%d"),
                    ngay_ket_thuc.strftime("%Y-%m-%d"),
                    int(tong_so_buoi),
                ),
            )
            new_id = int(cur.fetchone()[0])
            conn.commit()
            return new_id

    def get_courses(self):
        query = """
            SELECT
                m.MaMon, m.TenMonHoc, m.NgayBatDau, m.NgayKetThuc, m.TongSoBuoi,
                COUNT(b.MaBuoi) AS SoBuoiDaTao
            FROM MonHoc m
            LEFT JOIN BuoiHoc b ON m.MaMon = b.MaMon
            GROUP BY m.MaMon, m.TenMonHoc, m.NgayBatDau, m.NgayKetThuc, m.TongSoBuoi
            ORDER BY m.MaMon DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn)

    def get_next_session_number(self, course_id, total_sessions=10):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT SoThuTuBuoi FROM BuoiHoc WHERE MaMon = ? AND SoThuTuBuoi IS NOT NULL",
                (course_id,),
            )
            used = {int(r[0]) for r in cur.fetchall()}
        for i in range(1, int(total_sessions) + 1):
            if i not in used:
                return i
        return None

    # -------------------- BUỔI HỌC --------------------
    def create_session(
        self, subject_name, ngay_hoc, ca_hoc, start_t, end_t,
        on_time_end_t, late_end_t, total_min, course_id=None, session_order=None,
    ):
        with self.get_connection() as conn:
            cur = conn.cursor()
            if course_id is not None and session_order is not None:
                cur.execute(
                    "SELECT 1 FROM BuoiHoc WHERE MaMon = ? AND SoThuTuBuoi = ?",
                    (course_id, int(session_order)),
                )
                if cur.fetchone():
                    raise ValueError(f"Buổi {session_order} của môn học này đã tồn tại!")

            cur.execute(
                """
                INSERT INTO BuoiHoc (
                    TenMonHoc, NgayHoc, CaHoc,
                    GioBatDauLop, GioKetThuc, HanDungGio, HanTre, ThoiLuongPhut,
                    MaMon, SoThuTuBuoi
                )
                OUTPUT INSERTED.MaBuoi
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    subject_name,
                    ngay_hoc.strftime("%Y-%m-%d"),
                    ca_hoc,
                    start_t.strftime("%H:%M:%S"),
                    end_t.strftime("%H:%M:%S"),
                    on_time_end_t.strftime("%H:%M:%S"),
                    late_end_t.strftime("%H:%M:%S"),
                    int(total_min),
                    int(course_id) if course_id is not None else None,
                    int(session_order) if session_order is not None else None,
                ),
            )
            new_id = int(cur.fetchone()[0])
            conn.commit()
            return new_id

    def delete_session(self, session_id, actor_user="system", actor_role="ADMIN", reason="Xóa buổi học"):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT TenMonHoc FROM BuoiHoc WHERE MaBuoi = ?", (int(session_id),))
            row = cur.fetchone()
            old_val = row[0] if row else f"Buổi #{session_id}"
            cur.execute("DELETE FROM CanhBaoGiaMao WHERE MaBuoi = ?", (int(session_id),))
            cur.execute("DELETE FROM DiemDanh WHERE MaBuoi = ?", (int(session_id),))
            cur.execute("DELETE FROM BuoiHoc WHERE MaBuoi = ?", (int(session_id),))
            conn.commit()
        self.log_audit(actor_user, actor_role, "XOA_BUOI_HOC", f"Buoi #{session_id}", old_val, "Đã xóa", reason)

    def get_sessions(self, course_id=None):
        if course_id is not None:
            query = """
                SELECT
                    MaBuoi, TenMonHoc, NgayHoc, GioBatDau,
                    CaHoc, GioBatDauLop, GioKetThuc, HanDungGio, HanTre, ThoiLuongPhut,
                    MaMon, SoThuTuBuoi
                FROM BuoiHoc
                WHERE MaMon = ?
                ORDER BY ISNULL(SoThuTuBuoi, 999) ASC, MaBuoi ASC
            """
            with self.get_connection() as conn:
                return pd.read_sql(query, conn, params=[int(course_id)])

        query = """
            SELECT
                MaBuoi, TenMonHoc, NgayHoc, GioBatDau,
                CaHoc, GioBatDauLop, GioKetThuc, HanDungGio, HanTre, ThoiLuongPhut,
                MaMon, SoThuTuBuoi
            FROM BuoiHoc
            ORDER BY MaBuoi DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn)

    # -------------------- ĐIỂM DANH & CHỈNH SỬA THỦ CÔNG --------------------
    def get_marked_status_map(self, session_id):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT MaSV, TrangThai FROM DiemDanh WHERE MaBuoi = ?", (session_id,))
            return {row[0]: row[1] for row in cur.fetchall()}

    def mark_attendance(
        self, session_id, student_id, confidence,
        trang_thai="Đúng giờ", auth_method="Khuôn mặt + Liveness", note=None, scanned_at=None,
    ):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT TrangThai FROM DiemDanh WHERE MaBuoi = ? AND MaSV = ?",
                (session_id, student_id),
            )
            existing = cur.fetchone()
            if existing:
                return False, f"Đã ghi nhận trước đó ({existing[0]})"

            if scanned_at is not None:
                cur.execute(
                    """
                    INSERT INTO DiemDanh (
                        MaBuoi, MaSV, DoTinCay, TrangThai, PhuongThucXacThuc, GhiChu, ThoiGianDiemDanh
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (session_id, student_id, round(float(confidence), 4), trang_thai, auth_method, note, scanned_at),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO DiemDanh (
                        MaBuoi, MaSV, DoTinCay, TrangThai, PhuongThucXacThuc, GhiChu
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (session_id, student_id, round(float(confidence), 4), trang_thai, auth_method, note),
                )
            conn.commit()
            return True, f"Ghi nhận: {trang_thai}"

    def manual_update_attendance(self, session_id, student_id, new_status, reason, actor_user, actor_role):
        """Chuyển trạng thái thủ công (VD: Có phép) có ghi Audit Log."""
        note_txt = f"[Thủ công bởi {actor_user}] {reason}"
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT TrangThai FROM DiemDanh WHERE MaBuoi = ? AND MaSV = ?",
                (int(session_id), student_id),
            )
            existing = cur.fetchone()
            old_status = existing[0] if existing else "Chưa điểm danh"
            if existing:
                cur.execute(
                    """
                    UPDATE DiemDanh
                    SET TrangThai = ?, PhuongThucXacThuc = N'Cập nhật thủ công', GhiChu = ?
                    WHERE MaBuoi = ? AND MaSV = ?
                    """,
                    (new_status, note_txt, int(session_id), student_id),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO DiemDanh (MaBuoi, MaSV, DoTinCay, TrangThai, PhuongThucXacThuc, GhiChu)
                    VALUES (?, ?, 0.0, ?, N'Cập nhật thủ công', ?)
                    """,
                    (int(session_id), student_id, new_status, note_txt),
                )
            conn.commit()

        action = "CAP_NHAT_CO_PHEP" if new_status == "Có phép" else "SUA_DIEM_DANH"
        self.log_audit(actor_user, actor_role, action, f"Buoi #{session_id} - {student_id}", old_status, new_status, reason)
        return old_status

    def get_scanned_attendance(self, session_id):
        query = """
            SELECT
                sv.MaSV AS [Mã SV],
                sv.HoTen AS [Họ và tên],
                dd.TrangThai AS [Trạng thái],
                dd.ThoiGianDiemDanh AS [Thời gian điểm danh],
                ISNULL(dd.GhiChu, N'-') AS [Ghi chú]
            FROM DiemDanh dd
            INNER JOIN SinhVien sv ON dd.MaSV = sv.MaSV
            WHERE dd.MaBuoi = ?
            ORDER BY dd.ThoiGianDiemDanh DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn, params=[session_id])

    def get_attendance_report(self, session_id):
        query = """
            SELECT
                sv.MaSV AS [Mã SV],
                sv.HoTen AS [Họ và tên],
                sv.Lop AS [Lớp],
                ISNULL(dd.TrangThai, N'Vắng') AS [Trạng thái],
                dd.ThoiGianDiemDanh AS [Thời gian điểm danh],
                dd.DoTinCay AS [Độ tin cậy Cosine],
                ISNULL(dd.PhuongThucXacThuc, N'-') AS [Xác thực],
                CASE
                    WHEN dd.MaSV IS NULL THEN N'Chưa điểm danh'
                    ELSE ISNULL(dd.GhiChu, N'-')
                END AS [Ghi chú]
            FROM SinhVien sv
            LEFT JOIN DiemDanh dd
                ON sv.MaSV = dd.MaSV AND dd.MaBuoi = ?
            ORDER BY sv.MaSV
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn, params=[session_id])

    def get_course_attendance_raw(self, course_id):
        query = """
            SELECT dd.MaBuoi, dd.MaSV, dd.TrangThai, dd.ThoiGianDiemDanh, dd.GhiChu
            FROM DiemDanh dd
            INNER JOIN BuoiHoc bh ON dd.MaBuoi = bh.MaBuoi
            WHERE bh.MaMon = ?
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn, params=[int(course_id)])

    # -------------------- CẢNH BÁO GIẢ MẠO --------------------
    def log_spoof_attempt(self, session_id, student_id, reason, evidence_path=None):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO CanhBaoGiaMao (MaBuoi, MaSV_NghiNgo, LyDo, DuongDanAnh)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, student_id, reason, evidence_path),
            )
            conn.commit()

    def get_spoof_logs(self, session_id):
        query = """
            SELECT
                ThoiGian AS [Thời gian],
                ISNULL(MaSV_NghiNgo, N'Không rõ') AS [Mã SV nghi ngờ],
                LyDo AS [Lý do cảnh báo],
                DuongDanAnh AS [Ảnh bằng chứng]
            FROM CanhBaoGiaMao
            WHERE MaBuoi = ?
            ORDER BY ThoiGian DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn, params=[session_id])

    def get_spoof_logs_by_course(self, course_id):
        query = """
            SELECT
                CONCAT(N'Buổi ', ISNULL(CAST(bh.SoThuTuBuoi AS NVARCHAR(10)), CAST(bh.MaBuoi AS NVARCHAR(10)))) AS [Buổi học],
                cb.ThoiGian AS [Thời gian],
                ISNULL(cb.MaSV_NghiNgo, N'Không rõ') AS [Mã SV nghi ngờ],
                cb.LyDo AS [Lý do cảnh báo],
                cb.DuongDanAnh AS [Ảnh bằng chứng]
            FROM CanhBaoGiaMao cb
            INNER JOIN BuoiHoc bh ON cb.MaBuoi = bh.MaBuoi
            WHERE bh.MaMon = ?
            ORDER BY cb.ThoiGian DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn, params=[int(course_id)])

    # -------------------- NGƯỜI DÙNG & PHÂN QUYỀN (RBAC) --------------------
    def ensure_default_users(self, hash_fn):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM NguoiDung")
            if int(cur.fetchone()[0]) == 0:
                cur.execute(
                    "INSERT INTO NguoiDung (TenDangNhap, HoTen, MatKhauHash, VaiTro, TrangThai) VALUES (?, ?, ?, ?, 1)",
                    ("admin", "Quản trị viên Hệ thống", hash_fn("Admin@123"), "ADMIN"),
                )
                cur.execute(
                    "INSERT INTO NguoiDung (TenDangNhap, HoTen, MatKhauHash, VaiTro, TrangThai) VALUES (?, ?, ?, ?, 1)",
                    ("giangvien", "Giảng viên Phụ trách", hash_fn("GV@12345"), "GIANG_VIEN"),
                )
                conn.commit()

    def authenticate_user(self, username, password, verify_fn):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT TenDangNhap, HoTen, MatKhauHash, VaiTro, TrangThai FROM NguoiDung WHERE TenDangNhap = ?",
                (username,),
            )
            row = cur.fetchone()
        if not row or not bool(row[4]):
            return None
        if verify_fn(password, row[2]):
            return {"username": row[0], "full_name": row[1], "role": row[3]}
        return None

    def create_user(self, username, full_name, password_hash, role, actor_user="admin", actor_role="ADMIN"):
        try:
            with self.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO NguoiDung (TenDangNhap, HoTen, MatKhauHash, VaiTro, TrangThai) VALUES (?, ?, ?, ?, 1)",
                    (username, full_name, password_hash, role),
                )
                conn.commit()
            self.log_audit(actor_user, actor_role, "TAO_TAI_KHOAN", username, "-", role, f"Tạo tài khoản {full_name}")
            return True, f"Đã tạo tài khoản **{username}**."
        except Exception as e:
            return False, f"Không tạo được tài khoản (có thể tên đăng nhập đã tồn tại): {e}"

    def get_users(self):
        query = """
            SELECT TenDangNhap AS [Tên đăng nhập], HoTen AS [Họ và tên],
                   VaiTro AS [Vai trò], TrangThai AS [Trạng thái], NgayTao AS [Ngày tạo]
            FROM NguoiDung
            ORDER BY MaNguoiDung ASC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn)

    def update_user_password(self, username, new_hash):
        with self.get_connection() as conn:
            conn.cursor().execute(
                "UPDATE NguoiDung SET MatKhauHash = ? WHERE TenDangNhap = ?",
                (new_hash, username),
            )
            conn.commit()

    def set_user_active(self, username, active, actor_user="admin", actor_role="ADMIN"):
        with self.get_connection() as conn:
            conn.cursor().execute(
                "UPDATE NguoiDung SET TrangThai = ? WHERE TenDangNhap = ?",
                (1 if active else 0, username),
            )
            conn.commit()
        lbl = "Mở khóa" if active else "Khóa"
        self.log_audit(actor_user, actor_role, "CAP_NHAT_TAI_KHOAN", username, "-", lbl, f"{lbl} tài khoản")

    # -------------------- NHẬT KÝ KIỂM TOÁN (AUDIT LOG) --------------------
    def log_audit(self, actor_user, actor_role, action, target, old_val, new_val, reason=None):
        with self.get_connection() as conn:
            conn.cursor().execute(
                """
                INSERT INTO NhatKyChinhSua (
                    NguoiThucHien, VaiTro, HanhDong, DoiTuong, GiaTriCu, GiaTriMoi, LyDo
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(actor_user),
                    str(actor_role),
                    str(action),
                    str(target),
                    str(old_val) if old_val is not None else None,
                    str(new_val) if new_val is not None else None,
                    str(reason) if reason is not None else None,
                ),
            )
            conn.commit()

    def get_audit_logs(self, limit=100):
        query = f"""
            SELECT TOP ({int(limit)})
                ThoiGian AS [Thời gian],
                NguoiThucHien AS [Người thực hiện],
                VaiTro AS [Vai trò],
                HanhDong AS [Hành động],
                DoiTuong AS [Đối tượng],
                ISNULL(GiaTriCu, N'-') AS [Giá trị cũ],
                ISNULL(GiaTriMoi, N'-') AS [Giá trị mới],
                ISNULL(LyDo, N'-') AS [Lý do]
            FROM NhatKyChinhSua
            ORDER BY MaLog DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn)
