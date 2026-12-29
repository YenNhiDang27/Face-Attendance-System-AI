import os
import cv2
import time
import random
import urllib.request
import numpy as np
import mediapipe as mp


class LivenessDetector:
    """
    Bo phat hien thuc the song lai (Hybrid Liveness Detection):
    - Tang chu dong: Thu thach ngau nhien 2 buoc (Chop mat / Mo mieng + Quay Trai / Phai 3D)
    - Tang thu dong: Phat hien loa man hinh dien thoai (HSV Glare) & anh tinh (Micro-motion)
    """

    # Chi so 468 diem moc chuan cua MediaPipe FaceMesh / FaceLandmarker
    LEFT_EYE_IDX = [362, 385, 387, 263, 373, 380]
    RIGHT_EYE_IDX = [33, 160, 158, 133, 153, 144]
    MOUTH_LEFT, MOUTH_RIGHT = 61, 291
    MOUTH_TOP, MOUTH_BOTTOM = 13, 14
    NOSE_TIP = 1
    CHEEK_LEFT = 234
    CHEEK_RIGHT = 454

    CHALLENGE_TEXT = {
        "BLINK": ("HAY CHOP MAT 1 LAN", "Hãy chớp mắt 1 lần"),
        "MOUTH_OPEN": ("HAY MO MIENG NHE", "Hãy mở miệng nhẹ"),
        "TURN_LEFT": ("QUAY NHE MAT SANG TRAI", "Hãy quay nhẹ mặt sang TRÁI"),
        "TURN_RIGHT": ("QUAY NHE MAT SANG PHAI", "Hãy quay nhẹ mặt sang PHẢI"),
    }

    def __init__(self, model_path="models/face_landmarker.task"):
        self.backend = None
        self.face_mesh = None
        self.landmarker = None

        # Tu dong chon API tuong thich phien ban MediaPipe dang cai
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "face_mesh"):
            self.backend = "solutions"
            self.face_mesh = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True,
                max_num_faces=1,
                refine_landmarks=False,
                min_detection_confidence=0.5,
            )
        else:
            self.backend = "tasks"
            os.makedirs(os.path.dirname(model_path), exist_ok=True)
            if not os.path.exists(model_path):
                url = (
                    "https://storage.googleapis.com/mediapipe-models/"
                    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
                )
                print("[Liveness] Dang tai mo hinh MediaPipe FaceLandmarker (~3.7 MB)...")
                urllib.request.urlretrieve(url, model_path)

            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision as mp_vision

            base_options = mp_python.BaseOptions(model_asset_path=model_path)
            options = mp_vision.FaceLandmarkerOptions(
                base_options=base_options,
                running_mode=mp_vision.RunningMode.IMAGE,
                num_faces=1,
                min_face_detection_confidence=0.5,
                min_face_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self.landmarker = mp_vision.FaceLandmarker.create_from_options(options)

    @staticmethod
    def _dist(p1, p2):
        return float(np.linalg.norm(p1 - p2))

    @staticmethod
    def _crop_with_padding(frame_bgr, bbox, pad_ratio=0.25):
        h, w = frame_bgr.shape[:2]
        x1, y1, x2, y2 = bbox
        bw, bh = x2 - x1, y2 - y1
        px, py = int(bw * pad_ratio), int(bh * pad_ratio)
        nx1, ny1 = max(0, x1 - px), max(0, y1 - py)
        nx2, ny2 = min(w, x2 + px), min(h, y2 + py)
        return frame_bgr[ny1:ny2, nx1:nx2]

    def _get_landmarks_px(self, crop_bgr):
        """Tra ve mang toa do pixel (468+, 2) cua khuon mat trong crop_bgr."""
        if crop_bgr is None or crop_bgr.size == 0:
            return None
        ch, cw = crop_bgr.shape[:2]
        rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)

        raw_lms = None
        if self.backend == "solutions":
            res = self.face_mesh.process(rgb)
            if res.multi_face_landmarks:
                raw_lms = res.multi_face_landmarks[0].landmark
        else:
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            res = self.landmarker.detect(mp_img)
            if res.face_landmarks:
                raw_lms = res.face_landmarks[0]

        if not raw_lms:
            return None
        pts = np.array([[lm.x * cw, lm.y * ch] for lm in raw_lms], dtype=np.float32)
        return pts

    def compute_metrics(self, frame_bgr, bbox):
        """Tinh EAR (mat), MAR (mieng), Yaw (goc quay 3D) va ty le loa man hinh."""
        crop = self._crop_with_padding(frame_bgr, bbox, pad_ratio=0.25)
        if crop.size == 0:
            return None

        # Kiem tra thu dong: ty le vung chay sang loa man hinh dien thoai (HSV)
        x1, y1, x2, y2 = bbox
        tight_face = frame_bgr[y1:y2, x1:x2]
        hsv = cv2.cvtColor(tight_face, cv2.COLOR_BGR2HSV)
        glare_mask = (hsv[:, :, 2] > 248) & (hsv[:, :, 1] < 22)
        glare_ratio = float(np.mean(glare_mask))

        # Anh xam thu nho de tinh chuyen dong vi mo giua cac khung hinh
        gray_small = cv2.resize(cv2.cvtColor(tight_face, cv2.COLOR_BGR2GRAY), (64, 64))

        pts = self._get_landmarks_px(crop)
        if pts is None:
            return {
                "has_landmarks": False,
                "glare_ratio": glare_ratio,
                "gray_small": gray_small,
            }

        def eye_ear(idxs):
            p1, p2, p3, p4, p5, p6 = [pts[i] for i in idxs]
            denom = 2.0 * self._dist(p1, p4)
            return (self._dist(p2, p6) + self._dist(p3, p5)) / max(denom, 1e-6)

        ear = (eye_ear(self.LEFT_EYE_IDX) + eye_ear(self.RIGHT_EYE_IDX)) / 2.0
        mar = self._dist(pts[self.MOUTH_TOP], pts[self.MOUTH_BOTTOM]) / max(
            self._dist(pts[self.MOUTH_LEFT], pts[self.MOUTH_RIGHT]), 1e-6
        )

        # Ty le lech mui ngang theo 2 canh ma (chong xoay anh phang 2D)
        x_left = min(pts[self.CHEEK_LEFT][0], pts[self.CHEEK_RIGHT][0])
        x_right = max(pts[self.CHEEK_LEFT][0], pts[self.CHEEK_RIGHT][0])
        yaw_ratio = float((pts[self.NOSE_TIP][0] - x_left) / max(x_right - x_left, 1e-6))

        return {
            "has_landmarks": True,
            "ear": ear,
            "mar": mar,
            "yaw_ratio": yaw_ratio,
            "glare_ratio": glare_ratio,
            "gray_small": gray_small,
        }

    @staticmethod
    def generate_challenges(num_steps=2):
        """Sinh ngau nhien chuoi thu thach khong trung lap de chan video quay san."""
        action_1 = random.choice(["BLINK", "MOUTH_OPEN"])
        action_2 = random.choice(["TURN_LEFT", "TURN_RIGHT"])
        if num_steps <= 1:
            return [random.choice(["BLINK", "TURN_LEFT", "TURN_RIGHT", "MOUTH_OPEN"])]
        seq = [action_1, action_2]
        random.shuffle(seq)
        return seq


class ChallengeSession:
    """Quan ly trang thai 1 phien xac thuc Liveness cho 1 sinh vien."""

    def __init__(self, student_id, full_name, initial_similarity, num_steps=2, timeout_sec=12.0):
        self.student_id = student_id
        self.full_name = full_name
        self.initial_similarity = initial_similarity
        self.steps = LivenessDetector.generate_challenges(num_steps=num_steps)
        self.current_idx = 0
        self.start_time = time.time()
        self.last_seen_time = time.time()
        self.timeout_sec = timeout_sec

        # Trang thai theo doi dong tac & chong anh tinh
        self.baseline_ear = None
        self.eye_closed_seen = False
        self.prev_gray = None
        self.motion_diffs = []
        self.high_glare_frames = 0

    @property
    def current_action(self):
        if self.current_idx < len(self.steps):
            return self.steps[self.current_idx]
        return None

    def remaining_time(self):
        return max(0.0, self.timeout_sec - (time.time() - self.start_time))

    def get_prompt(self):
        action = self.current_action
        if not action:
            return "HOAN TAT XAC THUC", "Hoàn tất xác thực thực thể sống"
        ascii_txt, vi_txt = LivenessDetector.CHALLENGE_TEXT[action]
        step_prefix = f"BUOC {self.current_idx + 1}/{len(self.steps)}"
        return (
            f"{step_prefix}: {ascii_txt} ({self.remaining_time():.1f}s)",
            f"**Bước {self.current_idx + 1}/{len(self.steps)}:** {vi_txt} *(còn {self.remaining_time():.1f} giây)*",
        )

    def update(self, metrics):
        """
        Cap nhat ket qua 1 khung hinh.
        Tra ve: ("IN_PROGRESS" | "PASSED" | "FAILED", reason_text)
        """
        self.last_seen_time = time.time()

        if self.remaining_time() <= 0:
            avg_motion = float(np.mean(self.motion_diffs)) if self.motion_diffs else 0.0
            if avg_motion < 1.5:
                return "FAILED", "Hết thời gian xác thực - Nghi ngờ dùng ảnh tĩnh"
            return "FAILED", "Hết thời gian xác thực - Nghi ngờ dùng video quay sẵn hoặc không thực hiện đúng thử thách"

        if not metrics:
            return "IN_PROGRESS", ""

        # Theo doi chuyen dong vi mo
        gray = metrics.get("gray_small")
        if gray is not None and self.prev_gray is not None:
            diff = float(np.mean(cv2.absdiff(gray, self.prev_gray)))
            self.motion_diffs.append(diff)
        self.prev_gray = gray

        # Theo doi loa man hinh lien tuc
        if metrics.get("glare_ratio", 0.0) > 0.22:
            self.high_glare_frames += 1
            if self.high_glare_frames >= 12:
                return "FAILED", "Phát hiện phản chiếu lóa màn hình điện thoại bất thường"

        if not metrics.get("has_landmarks", False):
            return "IN_PROGRESS", ""

        ear = metrics["ear"]
        mar = metrics["mar"]
        yaw = metrics["yaw_ratio"]

        # Hoc nguong EAR mo mat co so cua sinh vien khi nhin thang
        if self.baseline_ear is None and 0.38 <= yaw <= 0.62 and ear > 0.19:
            self.baseline_ear = ear
        elif self.baseline_ear is not None and 0.38 <= yaw <= 0.62 and ear > self.baseline_ear:
            self.baseline_ear = 0.8 * self.baseline_ear + 0.2 * ear

        action = self.current_action
        step_done = False

        if action == "BLINK":
            close_th = min(0.21, (self.baseline_ear or 0.27) * 0.78)
            open_th = min(0.23, (self.baseline_ear or 0.27) * 0.86)
            if ear < close_th:
                self.eye_closed_seen = True
            elif self.eye_closed_seen and ear > open_th:
                step_done = True
                self.eye_closed_seen = False

        elif action == "MOUTH_OPEN":
            if mar > 0.30:
                step_done = True

        elif action == "TURN_LEFT":
            if yaw < 0.35:
                step_done = True

        elif action == "TURN_RIGHT":
            if yaw > 0.65:
                step_done = True

        if step_done:
            self.current_idx += 1
            self.eye_closed_seen = False
            if self.current_idx >= len(self.steps):
                return "PASSED", "Xác thực thực thể sống thành công"

        return "IN_PROGRESS", ""
