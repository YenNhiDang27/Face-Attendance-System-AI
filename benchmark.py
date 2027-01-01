import os
import sys
import json
import time
import platform
import subprocess
import numpy as np
import pandas as pd
import cv2

sys.path.append(os.path.join(os.path.dirname(__file__), "src"))
from face_engine import FaceAttendanceEngine
from liveness import LivenessDetector


def get_process_ram_mb() -> float:
    """Đo RAM (MB) của tiến trình Python hiện tại, không bắt buộc cài psutil."""
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:
        pass
    if os.name == "nt":
        try:
            out = subprocess.check_output(
                ["tasklist", "/FI", f"PID eq {os.getpid()}", "/FO", "CSV", "/NH"],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            parts = out.split('","')
            if len(parts) >= 5:
                kb_str = parts[4].replace('"', "").replace("K", "").replace(",", "").replace(".", "").strip()
                return float(kb_str) / 1024.0
        except Exception:
            pass
    return -1.0


def load_test_frame():
    """Ưu tiên ảnh khuôn mặt thật trong data/enrolled/; fallback webcam hoặc ảnh giả lập."""
    enrolled_dir = os.path.join("data", "enrolled")
    if os.path.isdir(enrolled_dir):
        for root, _, files in os.walk(enrolled_dir):
            for fn in sorted(files):
                if fn.lower().endswith((".jpg", ".jpeg", ".png")):
                    face_img = cv2.imread(os.path.join(root, fn))
                    if face_img is not None:
                        canvas = np.full((480, 640, 3), 220, dtype=np.uint8)
                        resized = cv2.resize(face_img, (220, 220))
                        canvas[130:350, 210:430] = resized
                        return canvas, f"enrolled_composite ({fn})"

    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(0)
    if cap.isOpened():
        ret, frame = False, None
        for _ in range(5):
            ret, frame = cap.read()
        cap.release()
        if ret and frame is not None:
            return frame, "live_webcam"

    return np.full((480, 640, 3), 180, dtype=np.uint8), "synthetic_blank"


def _match_cosine(engine, emb):
    import numpy as np
    if emb is None or not getattr(engine, "students_db", None):
        return "Unknown", 0.0
    e = np.ravel(emb)
    best_id, best_sim = "Unknown", -1.0
    for sid, info in engine.students_db.items():
        ref = info.get("embedding", info.get("vector")) if isinstance(info, dict) else info
        if ref is None:
            continue
        sim = float(np.dot(e, np.ravel(ref)))
        if sim > best_sim:
            best_sim, best_id = sim, sid
    th = getattr(engine, "cosine_threshold", 0.60)
    return (best_id, best_sim) if best_sim >= th else ("Unknown", best_sim)

def main(num_iters: int = 50, warmup: int = 5):
    os.makedirs("docs", exist_ok=True)
    ram_start = get_process_ram_mb()
    print("=== SMARTATTEND AI BENCHMARK ===")
    print(f"OS: {platform.platform()} | CPU: {platform.processor()} | Python: {platform.python_version()}")

    t0 = time.perf_counter()
    engine = FaceAttendanceEngine(cosine_threshold=0.60)
    t_engine_load = (time.perf_counter() - t0) * 1000.0
    ram_after_ai = get_process_ram_mb()

    t1 = time.perf_counter()
    liveness = LivenessDetector()
    t_live_load = (time.perf_counter() - t1) * 1000.0
    ram_after_all = get_process_ram_mb()

    frame, source_tag = load_test_frame()
    print(f"Nguon khung hinh: {source_tag} ({frame.shape[1]}x{frame.shape[0]})")
    print(f"Nap mo hinh: Engine={t_engine_load:.1f} ms | MediaPipe={t_live_load:.1f} ms")
    print(f"RAM: Baseline={ram_start:.1f} MB | AI={ram_after_ai:.1f} MB | AI+Liveness={ram_after_all:.1f} MB")

    for _ in range(warmup):
        dets = engine.process_frame(frame)
        bbox = dets[0]["bbox"] if dets else (210, 130, 430, 350)
        liveness.compute_metrics(frame, bbox)

    yolo_ms, facenet_ms, live_ms, full_ai_ms = [], [], [], []
    last_bbox = (210, 130, 430, 350)

    for _ in range(num_iters):
        ts = time.perf_counter()
        boxes = engine.detect_faces(frame)
        yolo_ms.append((time.perf_counter() - ts) * 1000.0)

        if boxes:
            x1, y1, x2, y2, _ = boxes[0]
            last_bbox = (x1, y1, x2, y2)
        x1, y1, x2, y2 = last_bbox
        crop = frame[max(0, y1):max(1, y2), max(0, x1):max(1, x2)]
        if crop.size == 0:
            crop = frame[130:350, 210:430]

        ts = time.perf_counter()
        emb = engine.extract_embedding(crop)
        _match_cosine(engine, emb)
        facenet_ms.append((time.perf_counter() - ts) * 1000.0)

        ts = time.perf_counter()
        liveness.compute_metrics(frame, last_bbox)
        live_ms.append((time.perf_counter() - ts) * 1000.0)

        full_ai_ms.append(yolo_ms[-1] + facenet_ms[-1])

    def stats(arr):
        return {
            "mean_ms": round(float(np.mean(arr)), 2),
            "std_ms": round(float(np.std(arr)), 2),
            "p95_ms": round(float(np.percentile(arr, 95)), 2),
        }

    s_yolo, s_fn, s_lv, s_ai = stats(yolo_ms), stats(facenet_ms), stats(live_ms), stats(full_ai_ms)
    fps_a = 1000.0 / max(s_ai["mean_ms"], 1e-6)
    fps_b = 1000.0 / max(0.5 * s_ai["mean_ms"], 1e-6)
    fps_c = 1000.0 / max(0.5 * s_ai["mean_ms"] + s_lv["mean_ms"], 1e-6)

    rows = [
        {"ThanhPhan": "YOLOv8n detect_faces", **s_yolo},
        {"ThanhPhan": "FaceNet 512-D + Cosine", **s_fn},
        {"ThanhPhan": "MediaPipe Liveness (EAR/MAR/Yaw/HSV)", **s_lv},
        {"ThanhPhan": "Chuoi AI day du (YOLO + FaceNet)", **s_ai},
    ]
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join("docs", "benchmark_results.csv"), index=False, encoding="utf-8-sig")

    summary = {
        "os": platform.platform(),
        "cpu": platform.processor(),
        "python": platform.python_version(),
        "frame_source": source_tag,
        "num_iters": num_iters,
        "load_ms": {"face_engine": round(t_engine_load, 1), "liveness_detector": round(t_live_load, 1)},
        "ram_mb": {
            "baseline": round(ram_start, 1),
            "after_ai": round(ram_after_ai, 1),
            "after_ai_and_liveness": round(ram_after_all, 1),
            "liveness_delta": round(ram_after_all - ram_after_ai, 1) if (ram_start > 0 and ram_after_ai > 0) else -1.0,
        },
        "latency": {"yolo": s_yolo, "facenet_cosine": s_fn, "liveness": s_lv, "full_ai": s_ai},
        "effective_fps": {
            "mode_a_every_frame_ai_no_liveness": round(fps_a, 1),
            "mode_b_skip_frame_ai_no_liveness": round(fps_b, 1),
            "mode_c_hybrid_skip_ai_every_liveness": round(fps_c, 1),
        },
    }
    with open(os.path.join("docs", "benchmark_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print("\n--- KET QUA DO TRE (ms) ---")
    print(df.to_string(index=False))
    print(f"\nFPS A (AI moi khung, Liveness OFF):         {fps_a:.1f} FPS")
    print(f"FPS B (AI cach khung, Liveness OFF):        {fps_b:.1f} FPS")
    print(f"FPS C (AI cach khung + Liveness moi khung): {fps_c:.1f} FPS")
    print("Da luu: docs/benchmark_results.csv va docs/benchmark_summary.json")


if __name__ == "__main__":
    main(num_iters=50, warmup=5)
