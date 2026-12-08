import pyodbc
import pandas as pd


class AttendanceDB:
    def __init__(self, server=r".\SQLEXPRESS01", database="FaceAttendanceDB"):
        """
        Kiem tra lai ten Server trong SSMS (thuong la .\SQLEXPRESS01, .\SQLEXPRESS hoac localhost)
        neu ket noi bao loi khong tim thay server.
        """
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
        return True

    def sync_students_from_pkl(self, students_dict):
        """Dong bo sinh vien tu file models/students_embeddings.pkl vao bang SinhVien."""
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

    def create_session(self, subject_name):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO BuoiHoc (TenMonHoc) OUTPUT INSERTED.MaBuoi VALUES (?)",
                (subject_name,),
            )
            new_id = int(cur.fetchone()[0])
            conn.commit()
            return new_id

    def get_sessions(self):
        query = """
            SELECT MaBuoi, TenMonHoc, NgayHoc, GioBatDau
            FROM BuoiHoc
            ORDER BY MaBuoi DESC
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn)

    def get_marked_student_ids(self, session_id):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT MaSV FROM DiemDanh WHERE MaBuoi = ?", (session_id,))
            return {row[0] for row in cur.fetchall()}

    def mark_attendance(self, session_id, student_id, confidence):
        """Ghi nhan diem danh, tu dong bo qua neu sinh vien da diem danh trong buoi nay."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT 1 FROM DiemDanh WHERE MaBuoi = ? AND MaSV = ?",
                (session_id, student_id),
            )
            if cur.fetchone():
                return False, "Đã điểm danh trước đó"

            cur.execute(
                """
                INSERT INTO DiemDanh (MaBuoi, MaSV, DoTinCay, TrangThai)
                VALUES (?, ?, ?, N'Có mặt')
                """,
                (session_id, student_id, round(float(confidence), 4)),
            )
            conn.commit()
            return True, "Điểm danh thành công"

    def get_attendance_report(self, session_id):
        """Xuat bang tong hop gom ca sinh vien Co mat va Vang mat trong buoi hoc."""
        query = """
            SELECT
                sv.MaSV AS [Mã SV],
                sv.HoTen AS [Họ và tên],
                sv.Lop AS [Lớp],
                ISNULL(dd.TrangThai, N'Vắng mặt') AS [Trạng thái],
                dd.ThoiGianDiemDanh AS [Thời gian điểm danh],
                dd.DoTinCay AS [Độ tin cậy Cosine]
            FROM SinhVien sv
            LEFT JOIN DiemDanh dd
                ON sv.MaSV = dd.MaSV AND dd.MaBuoi = ?
            ORDER BY sv.MaSV
        """
        with self.get_connection() as conn:
            return pd.read_sql(query, conn, params=[session_id])