USE FaceAttendanceDB;
GO

IF OBJECT_ID('NguoiDung', 'U') IS NULL
BEGIN
    CREATE TABLE NguoiDung (
        MaNguoiDung INT IDENTITY(1,1) PRIMARY KEY,
        TenDangNhap NVARCHAR(50) NOT NULL UNIQUE,
        HoTen NVARCHAR(100) NOT NULL,
        MatKhauHash NVARCHAR(256) NOT NULL,
        VaiTro NVARCHAR(20) NOT NULL,
        TrangThai BIT NOT NULL DEFAULT 1,
        NgayTao DATETIME DEFAULT GETDATE()
    );
END
GO

IF OBJECT_ID('NhatKyChinhSua', 'U') IS NULL
BEGIN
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
END
GO
