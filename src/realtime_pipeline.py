import os
import cv2
import time
from datetime import datetime
from face_engine import FaceAttendanceEngine


def main():
    # Su dung nguong Cosine 0.60 da chot o G3.1 (FAR = 0% tren tap thu nghiem)
    engine = FaceAttendanceEngine(cosine_threshold=0.60)

    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print("Loi: Khong mo duoc Webcam!")
        return

    print("\n=== HE THONG NHAN DIEN KHUON MAT THOI GIAN THUC (G3.2) ===")
    print("Nhan 'S' de chup anh minh chung luu vao docs/")
    print("Nhan 'Q' de thoat.\n")

    prev_time = time.time()
    os.makedirs("docs", exist_ok=True)

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame = cv2.flip(frame, 1)
        detections = engine.process_frame(frame)

        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            sim = det["similarity"]

            if det["is_known"]:
                color = (0, 200, 0)  # Xanh la: Sinh vien da dang ky
                label = f"{det['student_id']} | {det['full_name']} ({sim:.2f})"
            else:
                color = (0, 0, 230)  # Do: Nguoi la (duoi nguong 0.60)
                label = f"Unknown ({sim:.2f})"

            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            # Ve nen chu de doc ro tren moi phong nen phong hoc
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            cv2.rectangle(frame, (x1, max(0, y1 - th - 10)), (x1 + tw + 6, y1), color, -1)
            cv2.putText(
                frame, label, (x1 + 3, max(15, y1 - 5)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2
            )

        # Tinh va hien thi FPS thuc te
        curr_time = time.time()
        fps = 1.0 / max(curr_time - prev_time, 1e-6)
        prev_time = curr_time

        info_bar = f"FPS: {fps:.1f} | Faces: {len(detections)} | Threshold: {engine.cosine_threshold:.2f}"
        cv2.putText(
            frame, info_bar, (15, 30),
            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2
        )

        cv2.imshow("Face Attendance Real-Time Pipeline (G3.2)", frame)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("s") or key == ord("S"):
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = os.path.join("docs", f"G3.2_realtime_demo_{ts}.png")
            cv2.imwrite(out_path, frame)
            print(f"Da luu anh minh chung tai: {out_path}")
        elif key == ord("q") or key == ord("Q"):
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()