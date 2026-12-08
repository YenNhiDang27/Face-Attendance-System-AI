import os
import cv2
import joblib
import torch
import numpy as np
from PIL import Image
from torchvision import transforms
from ultralytics import YOLO
from facenet_pytorch import InceptionResnetV1


class FaceAttendanceEngine:
    def __init__(
        self,
        yolo_weights="models/G2.3_yolov8n_baseline_best.pt",
        db_path="models/students_embeddings.pkl",
        conf_threshold=0.45,
        cosine_threshold=0.60,
    ):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.conf_threshold = conf_threshold
        self.cosine_threshold = cosine_threshold
        self.db_path = db_path

        if not os.path.exists(yolo_weights):
            raise FileNotFoundError(
                f"Khong tim thay file trong so YOLO tai: {yolo_weights}\n"
                "Hay chep file G2.3_yolov8n_baseline_best.pt vao thu muc models/."
            )

        print(f"[Engine] Dang khoi tao tren thiet bi: {self.device}")
        self.detector = YOLO(yolo_weights)
        self.resnet = InceptionResnetV1(pretrained="vggface2").eval().to(self.device)

        self.transform = transforms.Compose([
            transforms.Resize((160, 160)),
            transforms.ToTensor(),
            transforms.Normalize([0.5, 0.5, 0.5], [0.5, 0.5, 0.5]),
        ])

        # Kho du lieu vector khuon mat sinh vien (key: student_id, value: dict)
        self.students_db = self.load_database()

    def load_database(self):
        if os.path.exists(self.db_path):
            data = joblib.load(self.db_path)
            print(f"[Engine] Da tai {len(data)} sinh vien tu {self.db_path}")
            return data
        print("[Engine] Chua co du lieu sinh vien cuc bo. Hay chay register_face.py truoc.")
        return {}

    def save_database(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        joblib.dump(self.students_db, self.db_path)
        print(f"[Engine] Da luu {len(self.students_db)} sinh vien vao {self.db_path}")

    @staticmethod
    def is_sharp(face_bgr, blur_threshold=25.0):
        gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
        return cv2.Laplacian(gray, cv2.CV_64F).var() >= blur_threshold

    def detect_faces(self, frame_bgr):
        """Phat hien khuon mat bang YOLOv8n, tra ve danh sach (x1, y1, x2, y2, conf)."""
        results = self.detector.predict(
            frame_bgr, conf=self.conf_threshold, verbose=False
        )[0]
        h, w = frame_bgr.shape[:2]
        boxes = []

        for box in results.boxes:
            x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
            conf = float(box.conf[0])
            # Gioi han toa do trong khung hinh va bo qua mat qua nho
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if (x2 - x1) >= 40 and (y2 - y1) >= 40:
                boxes.append((x1, y1, x2, y2, conf))
        return boxes

    def extract_embedding(self, face_bgr):
        """Trich xuat vector 512-D tu anh mat va chuan hoa L2."""
        rgb = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
        tensor = self.transform(Image.fromarray(rgb)).unsqueeze(0).to(self.device)
        with torch.no_grad():
            emb = self.resnet(tensor).cpu().numpy()[0]
        norm = np.linalg.norm(emb)
        return emb / norm if norm > 0 else emb

    def register_student(self, student_id, full_name, embeddings_list):
        """Tinh vector dai dien (Centroid) chuan hoa L2 va luu vao database."""
        embs = np.array(embeddings_list)
        centroid = embs.mean(axis=0)
        centroid = centroid / np.linalg.norm(centroid)

        self.students_db[student_id] = {
            "student_id": student_id,
            "full_name": full_name,
            "centroid": centroid,
            "num_samples": len(embeddings_list),
        }
        self.save_database()

    def recognize_embedding(self, emb):
        """So khop vector voi toan bo sinh vien bang Cosine Similarity."""
        if not self.students_db:
            return "Unknown", "Unknown", 0.0

        best_id = "Unknown"
        best_name = "Unknown"
        best_score = -1.0

        for sid, info in self.students_db.items():
            score = float(np.dot(emb, info["centroid"]))
            if score > best_score:
                best_score = score
                best_id = sid
                best_name = info["full_name"]

        if best_score >= self.cosine_threshold:
            return best_id, best_name, best_score
        return "Unknown", "Unknown", best_score

    def process_frame(self, frame_bgr):
        """Pipeline day du 2 giai doan cho 1 khung hinh."""
        detections = []
        boxes = self.detect_faces(frame_bgr)

        for x1, y1, x2, y2, det_conf in boxes:
            face_crop = frame_bgr[y1:y2, x1:x2]
            emb = self.extract_embedding(face_crop)
            sid, name, sim_score = self.recognize_embedding(emb)
            detections.append({
                "bbox": (x1, y1, x2, y2),
                "det_conf": det_conf,
                "student_id": sid,
                "full_name": name,
                "similarity": sim_score,
                "is_known": sid != "Unknown",
            })
        return detections