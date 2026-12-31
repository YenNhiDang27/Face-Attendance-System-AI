import html
import hmac
import hashlib
import secrets
import streamlit as st

ROLE_LABELS = {
    "ADMIN": "Quản trị viên",
    "GIANG_VIEN": "Giảng viên",
}


def _clean_html(raw: str) -> str:
    return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def hash_password(password: str, iterations: int = 200_000) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_s, salt_hex, hash_hex = str(stored_hash).split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iter_s),
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def get_current_user():
    return st.session_state.get("auth_user")


def is_admin() -> bool:
    u = get_current_user()
    return bool(u and u.get("role") == "ADMIN")


def require_login(db):
    """Chặn truy cập Dashboard nếu chưa đăng nhập; tự tạo 2 tài khoản mặc định lần đầu."""
    db.ensure_default_users(hash_password)
    user = get_current_user()
    if user:
        return user

    st.markdown(
        _clean_html("""
        <div style="max-width:460px;margin:28px auto 12px auto;padding:22px 26px;
        background:linear-gradient(135deg,#0B1730 0%,#1B365D 55%,#0D9488 100%);
        border-radius:18px;border-bottom:3px solid #FBBF24;text-align:center;
        box-shadow:0 12px 28px rgba(15,23,42,0.18);">
            <div style="font-size:2.1rem;margin-bottom:4px;">🎓</div>
            <div style="font-size:1.35rem;font-weight:800;color:#FFFFFF;">SmartAttend AI</div>
            <div style="font-size:0.80rem;color:#FDE68A;font-weight:600;margin-top:2px;">
                ĐĂNG NHẬP HỆ THỐNG ĐIỂM DANH &amp; QUẢN TRỊ
            </div>
        </div>
        """),
        unsafe_allow_html=True,
    )

    _, mid, _ = st.columns([1, 1.35, 1])
    with mid:
        with st.form("login_form", clear_on_submit=False):
            username = st.text_input("Tên đăng nhập", placeholder="admin hoặc giangvien")
            password = st.text_input("Mật khẩu", type="password", placeholder="Nhập mật khẩu")
            submitted = st.form_submit_button("🔐 Đăng nhập", type="primary", use_container_width=True)

        st.caption(
            "Tài khoản mặc định lần đầu: `admin` / `Admin@123` (Quản trị viên) "
            "hoặc `giangvien` / `GV@12345` (Giảng viên). Nên đổi mật khẩu ngay sau khi đăng nhập."
        )

        if submitted:
            u = db.authenticate_user(username.strip(), password, verify_password)
            if u:
                st.session_state["auth_user"] = u
                db.log_audit(u["username"], u["role"], "DANG_NHAP", u["username"], "-", "Thành công", "Đăng nhập Dashboard")
                st.rerun()
            else:
                st.error("Sai tên đăng nhập, mật khẩu hoặc tài khoản đang bị khóa.")

    st.stop()


def render_sidebar_user_panel(db, user):
    """Hiển thị tài khoản đang đăng nhập, đổi mật khẩu và đăng xuất trên Sidebar."""
    role_vn = ROLE_LABELS.get(user["role"], user["role"])
    safe_name = html.escape(str(user["full_name"]))
    safe_user = html.escape(str(user["username"]))
    st.sidebar.markdown(
        _clean_html(f"""
        <div style="background:rgba(255,255,255,0.09);border:1px solid rgba(251,191,36,0.38);
        border-radius:12px;padding:10px 12px;margin-bottom:10px;">
            <div style="font-size:0.86rem;font-weight:700;color:#FFFFFF;">👤 {safe_name}</div>
            <div style="font-size:0.74rem;color:#FDE68A;margin-top:2px;">{safe_user} • {role_vn}</div>
        </div>
        """),
        unsafe_allow_html=True,
    )
    with st.sidebar.expander("🔑 Đổi mật khẩu"):
        old_pw = st.text_input("Mật khẩu hiện tại", type="password", key="pw_old")
        new_pw = st.text_input("Mật khẩu mới (≥ 6 ký tự)", type="password", key="pw_new")
        cf_pw = st.text_input("Nhập lại mật khẩu mới", type="password", key="pw_cf")
        if st.button("Cập nhật mật khẩu", use_container_width=True, key="btn_chg_pw"):
            if len(new_pw) < 6:
                st.warning("Mật khẩu mới cần tối thiểu 6 ký tự.")
            elif new_pw != cf_pw:
                st.error("Mật khẩu xác nhận không khớp.")
            elif not db.authenticate_user(user["username"], old_pw, verify_password):
                st.error("Mật khẩu hiện tại không đúng.")
            else:
                db.update_user_password(user["username"], hash_password(new_pw))
                db.log_audit(user["username"], user["role"], "DOI_MAT_KHAU", user["username"], "***", "***", "Người dùng tự đổi mật khẩu")
                st.success("Đã đổi mật khẩu thành công!")

    if st.sidebar.button("🚪 Đăng xuất", use_container_width=True, key="btn_logout"):
        db.log_audit(user["username"], user["role"], "DANG_XUAT", user["username"], "Online", "Offline", "Đăng xuất hệ thống")
        st.session_state.pop("auth_user", None)
        st.rerun()
