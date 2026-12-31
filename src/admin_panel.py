import os
import pickle
import pandas as pd
import streamlit as st
from datetime import datetime

from auth import ROLE_LABELS, hash_password, is_admin
from report_exporter import sort_df_vietnamese_alpha


def _remove_student_from_pkl(engine, student_id: str, pkl_path: str = "models/students_embeddings.pkl"):
    """Xóa vector 512-D của sinh viên khỏi RAM và tệp .pkl để tránh sync lại."""
    if student_id in engine.students_db:
        engine.students_db.pop(student_id, None)
    path = getattr(engine, "embeddings_path", None) or getattr(engine, "db_path", None) or pkl_path
    if os.path.exists(path):
        try:
            with open(path, "rb") as f:
                data = pickle.load(f)
            if isinstance(data, dict) and student_id in data:
                data.pop(student_id, None)
                with open(path, "wb") as f:
                    pickle.dump(data, f)
        except Exception:
            pass
    elif isinstance(getattr(engine, "students_db", None), dict):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(engine.students_db, f)


def render_admin_tab(db, engine, current_user):
    """Tab 4: Chỉnh sửa trạng thái (Có phép) + CRUD SV/Buổi học + Quản lý tài khoản + Audit Log."""
    user_is_admin = is_admin()
    username = current_user["username"]
    role = current_user["role"]

    sub_names = [
        "✏️ Chỉnh sửa điểm danh (Có phép)",
        "🧑‍🎓 Quản lý Sinh viên & Buổi học",
        "📜 Nhật ký chỉnh sửa (Audit Log)",
    ]
    if user_is_admin:
        sub_names.insert(2, "👥 Quản lý tài khoản (Admin)")

    sub_tabs = st.tabs(sub_names)
    idx = 0

    # --- 1. CHỈNH SỬA ĐIỂM DANH THỦ CÔNG / CÓ PHÉP ---
    with sub_tabs[idx]:
        idx += 1
        st.subheader("Cập nhật thủ công trạng thái điểm danh (kèm lý do & lưu Audit Log)")
        sessions_df = db.get_sessions()
        students_df = db.get_all_students()
        if sessions_df.empty or students_df.empty:
            st.info("Cần có ít nhất 1 buổi học và 1 sinh viên trong CSDL.")
        else:
            s_opts = {
                f"Buổi #{int(r['MaBuoi'])} — {r['TenMonHoc']} ({str(r['NgayHoc'])[:10]})": int(r["MaBuoi"])
                for _, r in sessions_df.iterrows()
            }
            sel_s_lbl = st.selectbox("Chọn buổi học:", list(s_opts.keys()), key="adm_att_sess")
            sel_sid_int = s_opts[sel_s_lbl]

            stu_sorted = sort_df_vietnamese_alpha(
                students_df.rename(columns={"MaSV": "Mã SV", "HoTen": "Họ và tên", "Lop": "Lớp"}),
                name_col="Họ và tên",
                id_col="Mã SV",
            )
            st_opts = {
                f"{r['Mã SV']} — {r['Họ và tên']} ({r['Lớp']})": str(r["Mã SV"])
                for _, r in stu_sorted.iterrows()
            }

            c1, c2 = st.columns([1.2, 1])
            sel_st_lbl = c1.selectbox("Chọn sinh viên:", list(st_opts.keys()), key="adm_att_stu")
            sel_st_id = st_opts[sel_st_lbl]
            new_status = c2.selectbox(
                "Trạng thái mới:",
                ["Có phép", "Đúng giờ", "Trễ", "Vắng"],
                key="adm_att_status",
            )
            reason = st.text_input(
                "Lý do chỉnh sửa / minh chứng xin phép *",
                placeholder="VD: Có giấy xin nghỉ bệnh được giảng viên duyệt",
                key="adm_att_reason",
            )

            if st.button("💾 Lưu cập nhật & Ghi Audit Log", type="primary", use_container_width=True, key="btn_save_att"):
                if not reason.strip():
                    st.warning("Vui lòng nhập lý do chỉnh sửa để lưu vào nhật ký kiểm toán.")
                else:
                    old_st = db.manual_update_attendance(
                        session_id=sel_sid_int,
                        student_id=sel_st_id,
                        new_status=new_status,
                        reason=reason.strip(),
                        actor_user=username,
                        actor_role=role,
                    )
                    st.success(f"Đã cập nhật **{sel_st_id}** từ `{old_st}` → **`{new_status}`** và ghi vào Audit Log.")

            st.caption("Bảng trạng thái hiện tại của buổi học:")
            df_rep = sort_df_vietnamese_alpha(db.get_attendance_report(sel_sid_int), name_col="Họ và tên", id_col="Mã SV")
            st.dataframe(df_rep, use_container_width=True, hide_index=True)

    # --- 2. QUẢN LÝ CRUD SINH VIÊN & BUỔI HỌC ---
    with sub_tabs[idx]:
        idx += 1
        c_left, c_right = st.columns(2, gap="large")

        with c_left:
            st.subheader("Sửa / Xóa hồ sơ sinh viên")
            stu_df = db.get_all_students()
            if stu_df.empty:
                st.info("Chưa có sinh viên nào.")
            else:
                st_map = {str(r["MaSV"]): r.to_dict() for _, r in stu_df.iterrows()}
                pick_sid = st.selectbox(
                    "Chọn mã sinh viên:",
                    list(st_map.keys()),
                    format_func=lambda k: f"{k} — {st_map[k]['HoTen']}",
                    key="crud_pick_sv",
                )
                cur_sv = st_map[pick_sid]
                edit_name = st.text_input("Họ và tên", value=str(cur_sv["HoTen"]), key=f"ed_n_{pick_sid}")
                edit_class = st.text_input("Lớp", value=str(cur_sv.get("Lop") or "DH23TIN05"), key=f"ed_c_{pick_sid}")
                edit_reason = st.text_input("Lý do sửa/xóa", value="Cập nhật hồ sơ sinh viên", key="ed_sv_rsn")

                if st.button("✏️ Cập nhật thông tin SV", use_container_width=True, key="btn_upd_sv"):
                    if edit_name.strip():
                        db.update_student(
                            pick_sid, edit_name.strip(), edit_class.strip(),
                            actor_user=username, actor_role=role, reason=edit_reason.strip(),
                        )
                        if pick_sid in engine.students_db:
                            engine.students_db[pick_sid]["full_name"] = edit_name.strip()
                        st.success(f"Đã cập nhật hồ sơ **{pick_sid}**.")
                        st.rerun()

                if user_is_admin:
                    confirm_del_sv = st.checkbox(f"Xác nhận xóa vĩnh viễn {pick_sid} (gồm lượt điểm danh)", key="cf_del_sv")
                    if st.button("🗑️ Xóa sinh viên", use_container_width=True, disabled=not confirm_del_sv, key="btn_del_sv"):
                        db.delete_student(pick_sid, actor_user=username, actor_role=role, reason=edit_reason.strip())
                        _remove_student_from_pkl(engine, pick_sid)
                        st.success(f"Đã xóa sinh viên **{pick_sid}** khỏi SQL Server và kho vector .pkl.")
                        st.rerun()
                else:
                    st.caption("🔒 Chỉ tài khoản **Quản trị viên** mới có quyền xóa hồ sơ sinh viên.")

        with c_right:
            st.subheader("Xóa buổi học tạo nhầm")
            sess_df = db.get_sessions()
            if not user_is_admin:
                st.info("🔒 Chỉ tài khoản **Quản trị viên** mới có quyền xóa buổi học.")
            elif sess_df.empty:
                st.info("Chưa có buổi học nào.")
            else:
                s_map = {
                    f"Buổi #{int(r['MaBuoi'])} — {r['TenMonHoc']} ({str(r['NgayHoc'])[:10]})": int(r["MaBuoi"])
                    for _, r in sess_df.iterrows()
                }
                del_s_lbl = st.selectbox("Chọn buổi học cần xóa:", list(s_map.keys()), key="crud_del_sess")
                del_s_id = s_map[del_s_lbl]
                del_s_rsn = st.text_input("Lý do xóa buổi học", value="Tạo nhầm buổi học", key="del_s_rsn")
                confirm_del_s = st.checkbox(
                    f"Xác nhận xóa Buổi #{del_s_id} (gồm điểm danh & cảnh báo thuộc buổi)",
                    key="cf_del_sess",
                )
                if st.button("🗑️ Xóa buổi học", use_container_width=True, disabled=not confirm_del_s, key="btn_del_sess"):
                    db.delete_session(del_s_id, actor_user=username, actor_role=role, reason=del_s_rsn.strip())
                    st.success(f"Đã xóa **Buổi #{del_s_id}**.")
                    st.rerun()

    # --- 3. QUẢN LÝ TÀI KHOẢN (CHỈ ADMIN) ---
    if user_is_admin:
        with sub_tabs[idx]:
            idx += 1
            st.subheader("Quản lý tài khoản & phân quyền (RBAC)")
            u_df = db.get_users()
            if not u_df.empty:
                u_disp = u_df.copy()
                u_disp["Vai trò"] = u_disp["Vai trò"].map(lambda r: ROLE_LABELS.get(r, r))
                u_disp["Trạng thái"] = u_disp["Trạng thái"].map(lambda v: "Hoạt động" if bool(v) else "Đã khóa")
                st.dataframe(u_disp, use_container_width=True, hide_index=True)

            with st.expander("➕ Tạo tài khoản mới"):
                nu_user = st.text_input("Tên đăng nhập *", placeholder="VD: gv_ai", key="nu_u")
                nu_name = st.text_input("Họ và tên *", placeholder="VD: ThS. Nguyễn Văn B", key="nu_n")
                c1, c2 = st.columns(2)
                nu_role = c1.selectbox("Vai trò", ["GIANG_VIEN", "ADMIN"], format_func=lambda r: ROLE_LABELS[r], key="nu_r")
                nu_pass = c2.text_input("Mật khẩu (≥ 6 ký tự) *", type="password", key="nu_p")
                if st.button("Tạo tài khoản", type="primary", use_container_width=True, key="btn_new_u"):
                    if not nu_user.strip() or not nu_name.strip() or len(nu_pass) < 6:
                        st.warning("Nhập đủ thông tin và mật khẩu từ 6 ký tự trở lên.")
                    else:
                        ok, msg = db.create_user(
                            nu_user.strip(), nu_name.strip(), hash_password(nu_pass),
                            nu_role, actor_user=username, actor_role=role,
                        )
                        (st.success if ok else st.error)(msg)
                        if ok:
                            st.rerun()

            if not u_df.empty:
                other_users = [str(u) for u in u_df["Tên đăng nhập"].tolist() if str(u) != username]
                if other_users:
                    with st.expander("🔒 Khóa / Mở khóa tài khoản"):
                        tgt_u = st.selectbox("Chọn tài khoản:", other_users, key="tgl_u")
                        b1, b2 = st.columns(2)
                        if b1.button("Khóa tài khoản", use_container_width=True, key="btn_lock_u"):
                            db.set_user_active(tgt_u, False, actor_user=username, actor_role=role)
                            st.rerun()
                        if b2.button("Mở khóa tài khoản", use_container_width=True, key="btn_unlock_u"):
                            db.set_user_active(tgt_u, True, actor_user=username, actor_role=role)
                            st.rerun()

    # --- 4. NHẬT KÝ CHỈNH SỬA (AUDIT LOG) ---
    with sub_tabs[idx]:
        st.subheader("Nhật ký kiểm toán (Audit Log)")
        limit_rows = st.slider("Số dòng nhật ký gần nhất:", 20, 300, 100, 20, key="audit_lim")
        df_log = db.get_audit_logs(limit=limit_rows)
        if df_log.empty:
            st.info("Chưa có nhật ký thay đổi nào.")
        else:
            st.dataframe(df_log, use_container_width=True, hide_index=True)
            csv_bytes = df_log.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                "📥 Tải Audit Log (.csv)",
                data=csv_bytes,
                file_name=f"AuditLog_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                use_container_width=True,
                key="btn_dl_audit",
            )
