import os
import cv2
import time
from face_engine import FaceAttendanceEngine


def main():
    print("=== DANG KY KHUON MAT SINH VIEN (G3.2) ===")
    student_id = input("Nhap Ma sinh vien (vd: DH23TIN05_01): ").strip()
    full_name = input("Nhap Ho ten khong dau (vd: Dang Thi Yen Nhi): ").strip()

    if not student_id or not full_name:
        print("Loi: MSSV va Ho ten khong duoc de trong!")
        return

    target_samples = 20
    save_dir = os.path.join("data", "enrolled", f"{student_id}_{full_name.replace(' ', '_')}")
    os.makedirs(save_dir, exist_ok=True)

    engine = FaceAttendanceEngine()

    # Dung CAP_DSHOW giup mo Webcam nhanh va on dinh hon tren Windows
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print("Loi: Khong mo duoc Webcam! Kiem tra quyen Camera tren Windows.")
        return

    print("\nHuong dan: Nhin thang va xoay nhe trai/phai/len/xuong.")
    print("Nhan 'SPACE' de bat dau chup tu dong 20 mau, nhan 'Q' de huy.\n")

    capturing = False
    embeddings = []
    last_capture_time = 0.0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame = cv2.flip(frame, 1)  # Lat guong cho tu nhien
        display = frame.copy()
        boxes = engine.detect_faces(frame)

        # Chi lay khuon mat lon nhat (gan camera nhat) khi dang ky
        if boxes:
            boxes.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
            x1, y1, x2, y2, conf = boxes[0]
            face_crop = frame[y1:y2, x1:x2]
            sharp = engine.is_sharp(face_crop)

            color = (0, 255, 0) if sharp else (0, 165, 255)
            cv2.rectangle(display, (x1, y1), (x2, y2), color, 2)

            if capturing and sharp and (time.time() - last_capture_time >= 0.25):
                emb = engine.extract_embedding(face_crop)
                embeddings.append(emb)
                sample_idx = len(embeddings)
                cv2.imwrite(
                    os.path.join(save_dir, f"sample_{sample_idx:02d}.jpg"),
                    cv2.resize(face_crop, (160, 160)),
                )
                last_capture_time = time.time()
                print(f"Da chup mau {sample_idx}/{target_samples}")

        status_text = (
            f"Dang chup: {len(embeddings)}/{target_samples}"
            if capturing
            else "Nhan SPACE de bat dau | Q de thoat"
        )
        cv2.putText(
            display, status_text, (15, 35),
            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2
        )
        cv2.imshow("Dang ky Khuon mat - G3.2", display)

        if len(embeddings) >= target_samples:
            engine.register_student(student_id, full_name, embeddings)
            print(f"\nHoan tat dang ky sinh vien: {student_id} - {full_name}")
            break

        key = cv2.waitKey(1) & 0xFF
        if key == ord(" "):
            capturing = True
        elif key == ord("q") or key == ord("Q"):
            print("Da huy dang ky.")
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()