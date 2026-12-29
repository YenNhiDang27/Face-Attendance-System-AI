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
        """Tự động bổ sung bảng MonHoc, cột khung giờ BuoiHoc, GhiChu DiemDanh và CanhBaoGiaMao."""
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
                m.MaMon,
                m.TenMonHoc,
                m.NgayBatDau,
                m.NgayKetThuc,
                m.TongSoBuoi,
                COUNT(b.MaBuoi) AS SoBuoiDaTao
            FROM MonHoc m
            LEFT JOIN BuoiHoc b ON m.MaMon = b.MaMon
            GROUP BY m.MaMon, m.TenMonHoc, m.NgayBatDau, m.NgayKetThuc, m.TongSoBuoi
            ORDER BY m.MaMon DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn)

    def get_next_session_number(self, course_id, total_sessions=10):
        """Trả về số thứ tự buổi nhỏ nhất chưa tạo trong 1..total_sessions, hoặc None nếu đã đủ."""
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
        self,
        subject_name,
        ngay_hoc,
        ca_hoc,
        start_t,
        end_t,
        on_time_end_t,
        late_end_t,
        total_min,
        course_id=None,
        session_order=None,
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

    # -------------------- ĐIỂM DANH & CẢNH BÁO GIẢ MẠO --------------------
    def get_marked_status_map(self, session_id):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT MaSV, TrangThai FROM DiemDanh WHERE MaBuoi = ?", (session_id,))
            return {row[0]: row[1] for row in cur.fetchall()}

    def mark_attendance(
        self,
        session_id,
        student_id,
        confidence,
        trang_thai="Đúng giờ",
        auth_method="Khuôn mặt + Liveness",
        note=None,
        scanned_at=None,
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
                    (
                        session_id,
                        student_id,
                        round(float(confidence), 4),
                        trang_thai,
                        auth_method,
                        note,
                        scanned_at,
                    ),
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
