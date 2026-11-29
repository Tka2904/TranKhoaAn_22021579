from __future__ import annotations

import json
import threading
import time
import tkinter as tk
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

import cv2
import numpy as np
from PIL import Image, ImageTk

from src.capture_workflow import CaptureWorkflow
from src.detectors import BackgroundDifferenceDetector, ClassicalContourDetector, Detection, YoloSegmenter
from src.measurement import CameraCalibration, MarkerTracker, load_camera_calibration, marker_homography, measure_contour, transform_points


ROOT = Path(__file__).resolve().parent
PLANE_FILE = ROOT / "plane_calibration.json"
BACKGROUND_FILE = ROOT / "background_reference.png"


class MeasurementApp(CaptureWorkflow):
    """Measure planar length/width with a calibrated monocular webcam."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Đo chiều dài và chiều rộng trên mặt phẳng bằng webcam")
        self.root.geometry("1440x900")
        self.config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        self.capture: cv2.VideoCapture | None = None
        self.running = False
        self.frame_job: str | None = None
        self.frame_id = 0
        self.last_frame: np.ndarray | None = None
        self.last_annotated: np.ndarray | None = None
        self.last_result: dict | None = None
        self.calibration = None

        self.marker_tracker = MarkerTracker()
        self.plane_h: np.ndarray | None = None
        self.plane_source = "chưa hiệu chuẩn"
        self.plane_image_size: tuple[int, int] | None = None
        self.marker_corners: np.ndarray | None = None
        self.manual_points: list[tuple[float, float]] = []
        self.manual_mode = False

        self.contour_detector = ClassicalContourDetector(self.config["min_object_area_px"])
        self.background_detector = BackgroundDifferenceDetector(
            self.config["min_object_area_px"],
            self.config.get("background_difference_threshold", 24.0),
            self.config.get("background_open_kernel", 5),
            self.config.get("background_close_kernel", 19),
        )
        if BACKGROUND_FILE.exists():
            # imread on Windows does not reliably handle accented paths.
            background = cv2.imdecode(np.fromfile(BACKGROUND_FILE, dtype=np.uint8), cv2.IMREAD_COLOR)
            self.background_detector.set_background(background)
        self.yolo: YoloSegmenter | None = None
        self.yolo_error: str | None = None
        self.inference_lock = threading.Lock()
        self.inference_event = threading.Event()
        self.inference_stop = threading.Event()
        self.inference_job = None
        self.inference_busy = False
        self.yolo_detections: list[Detection] = []
        self.yolo_frame_id = -1000
        self.inference_ms = 0.0
        self.inference_thread = threading.Thread(target=self._inference_loop, daemon=True)
        self.inference_thread.start()

        self.history: deque[np.ndarray] = deque(maxlen=int(self.config.get("smoothing_window", 9)))
        self.recent_frames: deque[np.ndarray] = deque(maxlen=12)
        self.target_bbox: tuple[int, int, int, int] | None = None
        self.display_scale = 1.0
        self.display_offset = (0, 0)
        self.camera_size_note = ""
        self.notice_until = 0.0

        self.camera_var = tk.IntVar(value=self.config["camera_index"])
        configured_size = f'{self.config["camera_width"]} × {self.config["camera_height"]}'
        self.resolution_options = tuple(dict.fromkeys(("1280 × 720", "1920 × 1080", configured_size)))
        self.resolution_var = tk.StringVar(value=configured_size)
        self.detector_var = tk.StringVar(value="YOLO11-seg")
        self.conf_var = tk.DoubleVar(value=self.config["confidence"])
        self.marker_size_var = tk.DoubleVar(value=self.config["marker_size_mm"])
        self.reference_width_var = tk.DoubleVar(value=210.0)
        self.reference_height_var = tk.DoubleVar(value=297.0)
        self.distance_cm_var = tk.DoubleVar(value=50.0)
        self.true_length_var = tk.DoubleVar(value=0.0)
        self.true_width_var = tk.DoubleVar(value=0.0)
        self.result_var = tk.StringVar(value="Chưa có kết quả")
        self.status_var = tk.StringVar(value="Bấm Bắt đầu, sau đó hiệu chuẩn mặt phẳng đo")
        self.calibration_var = tk.StringVar(value="Mặt phẳng: chưa hiệu chuẩn")
        self._init_workflow(ROOT)
        self._load_saved_plane()
        self._build_ui()
        self.detector_var.trace_add("write", self._reset_frame_state)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _build_ui(self):
        from src.interface import build_interface
        build_interface(self)

    def _load_saved_plane(self):
        if not PLANE_FILE.exists():
            return
        try:
            payload = json.loads(PLANE_FILE.read_text(encoding="utf-8"))
            h = np.asarray(payload["homography"], dtype=np.float64)
            if h.shape != (3, 3) or not np.all(np.isfinite(h)):
                return
            self.plane_h = h
            size = payload.get("image_size")
            self.plane_image_size = tuple(int(v) for v in size) if size else None
            self.plane_source = str(payload.get("source", "đã lưu"))
            self.plane_camera_index = payload.get("camera_index")
            self.calibration_var.set(f"Mặt phẳng: {self.plane_source} (đã lưu)")
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            self.plane_h = None

    def _save_plane(self):
        if self.plane_h is None or self.last_frame is None:
            return
        height, width = self.last_frame.shape[:2]
        payload = {"version": 1, "source": self.plane_source, "image_size": [width, height],
                   "homography": self.plane_h.tolist(), "camera_index": self.active_camera_index, "created_at": datetime.now().isoformat(timespec="seconds")}
        PLANE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self.plane_image_size = (width, height)
        self.plane_camera_index = self.active_camera_index

    def start(self):
        if self.running:
            return
        try:
            index = self.camera_var.get()
        except tk.TclError:
            messagebox.showwarning("Camera không hợp lệ", "Hãy nhập số camera.")
            return
        requested_width, requested_height = map(int, self.resolution_var.get().split(" × "))
        capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            capture = cv2.VideoCapture(index)
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, requested_width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, requested_height)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not capture.isOpened():
            capture.release()
            messagebox.showerror("Không mở được camera", f"Không tìm thấy camera số {index}.")
            return
        ok, frame = capture.read()
        if not ok or frame is None:
            capture.release()
            messagebox.showerror("Không nhận được hình", "Thử độ phân giải khác hoặc kiểm tra kết nối camera.")
            return
        height, width = frame.shape[:2]
        self.calibration = load_camera_calibration(ROOT / self.config.get("calibration_file", "calibration.npz"),
                                                   width, height, float(self.config.get("camera_horizontal_fov_deg", 68.0)))
        size_changed = self.plane_image_size and self.plane_image_size != (width, height)
        camera_changed = self.plane_camera_index is not None and self.plane_camera_index != index
        if size_changed or camera_changed:
            self.plane_h = None
            self._clear_profile_label()
            self.background_detector.set_background(None)
            self.background_identity = None
            reason = "đổi độ phân giải" if size_changed else "đổi camera"
            self.calibration_var.set(f"Mặt phẳng: cần hiệu chuẩn lại do {reason}")
        if self.plane_h is not None and self.plane_camera_index is None:
            self.plane_camera_index = index
        if self.active_profile and self.profile_intrinsics is not None:
            matrix, distortion, approximate = self.profile_intrinsics
            self.calibration = CameraCalibration(matrix, distortion, (width, height), approximate)
        self.active_camera_index = index
        self.camera_select.configure(state="disabled")
        self._reset_frame_state()
        self.frame_times.clear()
        self.recent_frames.clear()
        self.target_bbox = None
        self.marker_corners = None
        self.manual_points.clear()
        self.manual_mode = False
        # Discard predictions that belong to the previous camera stream.
        self.frame_id += int(self.config.get("max_detection_age_frames", 12)) + 1
        self.capture = capture
        self.running = True
        self.resolution_select.configure(state="disabled")
        intrinsic = "nội tại thật" if not self.calibration.approximate else "chưa có nội tại thật"
        self.status_var.set(f"Camera {width}×{height} đã mở ({intrinsic})")
        if (width, height) != (requested_width, requested_height):
            self.camera_size_note = f"Camera cấp {width}×{height} thay cho {requested_width}×{requested_height}"
        else:
            self.camera_size_note = ""
        self._update_frame(frame)

    def stop(self):
        self.running = False
        if self.frame_job is not None:
            self.root.after_cancel(self.frame_job)
            self.frame_job = None
        if self.capture is not None:
            self.capture.release()
            self.capture = None
        self.status_var.set("Đã dừng camera")
        self.camera_state_var.set("Đã dừng")
        self.resolution_select.configure(state="readonly")
        self.camera_select.configure(state="normal")
        self.last_frame = None
        self._reset_frame_state()
        self.frame_times.clear()
        self.fps_display.set("")
        self.video_label.configure(image="", text="CAMERA ĐÃ DỪNG")
        self.video_label.image = None
        self.result_var.set("Đã dừng camera")

    def _undistort(self, frame: np.ndarray) -> np.ndarray:
        if self.calibration is None or self.calibration.approximate:
            return frame
        return cv2.undistort(frame, self.calibration.camera_matrix, self.calibration.distortion)

    def _inference_loop(self):
        while not self.inference_stop.is_set():
            self.inference_event.wait(0.2)
            if self.inference_stop.is_set():
                break
            with self.inference_lock:
                job = self.inference_job
                self.inference_job = None
                self.inference_event.clear()
                self.inference_busy = job is not None
            if job is None:
                continue
            frame_id, frame, confidence = job
            started = time.perf_counter()
            try:
                if self.yolo is None:
                    self.yolo = YoloSegmenter(str(ROOT / self.config["model"]), int(self.config.get("yolo_image_size", 512)))
                detections = self.yolo.detect(frame, confidence, int(self.config.get("max_objects", 8)))
                with self.inference_lock:
                    self.yolo_detections = detections
                    self.yolo_frame_id = frame_id
                    self.inference_ms = (time.perf_counter() - started) * 1000.0
                self.yolo_error = None
            except Exception as exc:
                self.yolo_error = str(exc)
            finally:
                with self.inference_lock:
                    self.inference_busy = False

    def _submit_yolo(self, frame: np.ndarray):
        if self.detector_var.get() in {"Contour (nhanh)", "Nền trống"}:
            return
        if self.frame_id % max(1, int(self.config.get("inference_every_n_frames", 3))):
            return
        with self.inference_lock:
            if self.inference_busy or self.inference_job is not None:
                return
            try:
                confidence = self.conf_var.get()
            except tk.TclError:
                confidence = float(self.config["confidence"])
            if not np.isfinite(confidence) or not 0 <= confidence <= 1:
                confidence = float(self.config["confidence"])
            self.inference_job = (self.frame_id, frame.copy(), confidence)
            self.inference_event.set()

    @staticmethod
    def _bbox(contour: np.ndarray) -> tuple[int, int, int, int]:
        return tuple(int(v) for v in cv2.boundingRect(contour))

    @staticmethod
    def _iou(a, b) -> float:
        if b is None:
            return 0.0
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        x1, y1, x2, y2 = max(ax, bx), max(ay, by), min(ax + aw, bx + bw), min(ay + ah, by + bh)
        inter = max(0, x2 - x1) * max(0, y2 - y1)
        union = aw * ah + bw * bh - inter
        return inter / union if union else 0.0

    def _detections(self, frame: np.ndarray) -> list[Detection]:
        mode = self.detector_var.get()
        background = (self.background_detector.detect(frame, int(self.config.get("max_objects", 8)))
                      if self.background_detector.ready else [])
        if mode == "Nền trống":
            return background
        contours = self.contour_detector.detect(frame, int(self.config.get("max_objects", 8)))
        if mode == "Contour (nhanh)":
            return contours
        with self.inference_lock:
            age = self.frame_id - self.yolo_frame_id
            yolo = list(self.yolo_detections) if age <= int(self.config.get("max_detection_age_frames", 12)) else []
        if mode == "YOLO11-seg":
            return yolo
        # In combined mode, the captured background is the most reliable cue
        # for a fixed camera. YOLO and Canny only add objects not already
        # represented by that foreground mask.
        merged = list(background)
        for item in [*yolo, *contours]:
            if not any(self._iou(self._bbox(item.contour), self._bbox(other.contour)) > 0.45 for other in merged):
                merged.append(item)
        return merged

    def capture_empty_background(self):
        if not self.running or self.last_frame is None:
            messagebox.showwarning("Chưa có hình", "Bấm Bắt đầu và để camera ổn định trước khi ghi nền.")
            return
        if len(self.recent_frames) < 5:
            messagebox.showwarning("Chưa đủ khung hình", "Để mặt bàn trống và chờ camera ổn định thêm một chút.")
            return
        background = np.median(np.stack(tuple(self.recent_frames), axis=0), axis=0).astype(np.uint8)
        self.background_detector.set_background(background)
        try:
            self._write_png(BACKGROUND_FILE, background)
        except (OSError, cv2.error) as exc:
            messagebox.showwarning("Không ghi được nền vào tệp", str(exc))
        self.background_identity = None
        self._clear_profile_label()
        self._reset_frame_state()
        self.status_var.set(f"Đã ghi nền trống | Chế độ: {self.detector_var.get()}")

    def _select_target(self, detections: list[Detection], shape) -> Detection | None:
        height, width = shape[:2]
        center = np.array([width / 2.0, height / 2.0])
        margin = int(self.config.get("object_border_margin_px", 8))
        candidates = []
        for detection in detections:
            x, y, w, h = self._bbox(detection.contour)
            if x <= margin or y <= margin or x + w >= width - margin or y + h >= height - margin:
                continue
            if self.marker_corners is not None and self._iou((x, y, w, h), self._bbox(self.marker_corners)) > 0.20:
                continue
            area = cv2.contourArea(detection.contour)
            if area <= 0:
                continue
            object_center = np.array([x + w / 2.0, y + h / 2.0])
            distance = np.linalg.norm(object_center - center) / max(width, height)
            continuity = self._iou((x, y, w, h), self.target_bbox)
            confidence_weight = float(self.config.get("target_confidence_weight", 0.0))
            confidence = float(detection.confidence) if detection.confidence is not None else 0.0
            candidates.append((distance - 0.35 * continuity - 0.03 * np.log1p(area)
                               - confidence_weight * confidence, detection))
        if not candidates:
            self.target_bbox = None
            return None
        selected = min(candidates, key=lambda item: item[0])[1]
        self.target_bbox = self._bbox(selected.contour)
        return selected

    def _automatic_marker(self, frame: np.ndarray):
        corners, _ = self.marker_tracker.detect(frame, int(self.config.get("marker_id", 0)))
        self.marker_corners = corners
        if corners is None:
            return
        side_px = np.linalg.norm(corners - np.roll(corners, -1, axis=0), axis=1)
        if float(np.min(side_px)) < float(self.config.get("marker_min_side_px", 55)):
            return
        try:
            marker_size = self.marker_size_var.get()
        except tk.TclError:
            return
        if not np.isfinite(marker_size) or marker_size <= 0:
            return
        self.plane_h = marker_homography(corners, marker_size)
        self.plane_image_size = (frame.shape[1], frame.shape[0])
        self.plane_source = "ArUco theo từng khung"
        self.calibration_var.set("Mặt phẳng: ArUco đang được nhận dạng")

    def lock_aruco_plane(self):
        if self.marker_corners is None or self.last_frame is None:
            messagebox.showwarning("Chưa thấy ArUco", "Đưa đầy đủ marker ArUco ID 0 vào ảnh rồi thử lại.")
            return
        try:
            marker_size = self.marker_size_var.get()
            if not np.isfinite(marker_size) or marker_size <= 0:
                raise ValueError
        except (tk.TclError, ValueError):
            messagebox.showwarning("Kích thước ArUco không hợp lệ", "Hãy nhập cạnh ArUco lớn hơn 0 mm.")
            return
        self.plane_h = marker_homography(self.marker_corners, marker_size)
        self.plane_source = "ArUco khóa cố định"
        self._clear_profile_label()
        self._save_plane()
        self.calibration_var.set("Mặt phẳng: đã khóa theo ArUco; không di chuyển camera")
        self._reset_frame_state()

    def begin_manual_calibration(self):
        if self.last_frame is None:
            messagebox.showwarning("Chưa có hình", "Hãy mở camera trước khi hiệu chuẩn.")
            return
        try:
            dims = (self.reference_width_var.get(), self.reference_height_var.get())
            if any(not np.isfinite(value) or value <= 0 for value in dims):
                raise ValueError
        except (tk.TclError, ValueError):
            messagebox.showerror("Kích thước không hợp lệ", "Hai cạnh mẫu phải lớn hơn 0 mm.")
            return
        self.manual_dimensions = dims
        self.manual_points = []
        self.manual_mode = True
        self._reset_frame_state()
        self.status_var.set("Nhấp 4 góc mẫu theo thứ tự: trên-trái, trên-phải, dưới-phải, dưới-trái")

    def _on_video_click(self, event):
        if not self.manual_mode or self.last_frame is None:
            return
        ox, oy = self.display_offset
        x, y = (event.x - ox) / self.display_scale, (event.y - oy) / self.display_scale
        height, width = self.last_frame.shape[:2]
        if not (0 <= x < width and 0 <= y < height):
            return
        self.manual_points.append((float(x), float(y)))
        self.status_var.set(f"Đã chọn {len(self.manual_points)}/4 góc")
        if len(self.manual_points) < 4:
            return
        src = np.asarray(self.manual_points, dtype=np.float32)
        w_mm, h_mm = self.manual_dimensions
        dst = np.array([[0, 0], [w_mm, 0], [w_mm, h_mm], [0, h_mm]], dtype=np.float32)
        if abs(cv2.contourArea(src.reshape(-1, 1, 2))) < 500:
            self.manual_points = []
            messagebox.showerror("Bốn góc không hợp lệ", "Vùng hiệu chuẩn quá nhỏ hoặc thứ tự góc bị sai.")
            return
        self.plane_h = cv2.getPerspectiveTransform(src, dst)
        self.plane_source = f"mẫu {w_mm:g}×{h_mm:g} mm"
        self.manual_mode = False
        self._clear_profile_label()
        self._save_plane()
        self.calibration_var.set(f"Mặt phẳng: {self.plane_source}; không di chuyển camera")
        self.status_var.set("Hiệu chuẩn xong; đưa vật vào dấu ngắm giữa ảnh")
        self._reset_frame_state()

    def clear_plane(self):
        self.plane_h = None
        self.plane_image_size = None
        self.plane_camera_index = None
        self.plane_source = "chưa hiệu chuẩn"
        self.marker_corners = None
        self.manual_points = []
        self.manual_mode = False
        self._clear_profile_label()
        self._reset_frame_state()
        try:
            (self.project_path / PLANE_FILE.name).unlink(missing_ok=True)
        except OSError as exc:
            messagebox.showwarning("Không xóa được hiệu chuẩn lưu sẵn", str(exc), parent=self.root)
        self.calibration_var.set("Mặt phẳng: chưa hiệu chuẩn")
        self.result_var.set("CHƯA HIỆU CHUẨN")

    @staticmethod
    def _rectangularity(contour: np.ndarray, homography: np.ndarray) -> float:
        metric = transform_points(contour, homography).astype(np.float32)
        area = abs(float(cv2.contourArea(metric)))
        rect = cv2.minAreaRect(metric)
        rect_area = float(rect[1][0] * rect[1][1])
        return area / rect_area if rect_area > 0 else 0.0

    def _annotate(self, frame: np.ndarray) -> np.ndarray:
        canvas = frame.copy()
        self.frame_reason = ""
        self.frame_pending = False
        if not self.manual_mode and not self.active_profile:
            self._automatic_marker(frame)
        self._submit_yolo(frame)
        if self.marker_corners is not None:
            cv2.polylines(canvas, [np.round(self.marker_corners).astype(np.int32)], True, (0, 180, 255), 2)
            cv2.putText(canvas, "Mau chuan", tuple(np.round(self.marker_corners[0]).astype(int)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 180, 255), 2, cv2.LINE_AA)
        for point in self.manual_points:
            cv2.circle(canvas, tuple(np.round(point).astype(int)), 7, (255, 0, 255), -1)
        height, width = frame.shape[:2]
        cv2.drawMarker(canvas, (width // 2, height // 2), (255, 255, 255), cv2.MARKER_CROSS, 42, 2)
        if self.manual_mode:
            self._reject_frame(f"Đang chọn góc hiệu chuẩn ({len(self.manual_points)}/4)")
            return canvas
        if self.plane_h is None:
            self._reject_frame("CHƯA HIỆU CHUẨN MẶT PHẲNG")
            cv2.putText(canvas, "Can ArUco hoac chon 4 goc mau chuan", (25, 45),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2, cv2.LINE_AA)
            return canvas

        background = self.background_detector.background
        if self.detector_var.get() == "Nền trống" and (background is None or background.shape != frame.shape):
            self._reject_frame("HÃY DỌN HẾT VẬT RỒI BẤM GHI NỀN TRỐNG")
            return canvas

        detection = self._select_target(self._detections(frame), frame.shape)
        if detection is None:
            reason = ("YOLO chưa sẵn sàng" if self.detector_var.get() == "YOLO11-seg" and self.yolo_error
                      else "Không tìm thấy vật phù hợp trong khung")
            self._reject_frame(reason)
            return canvas
        measurement = measure_contour(detection.contour, self.plane_h)
        if measurement is None:
            self._reject_frame("Không xác định được hình chữ nhật bao")
            return canvas
        rectangularity = self._rectangularity(detection.contour, self.plane_h)
        dimensions = np.array([measurement.length_mm, measurement.width_mm], dtype=np.float64)
        accepted_geometry = bool(np.all(np.isfinite(dimensions)) and np.all(dimensions > 3.0)
                                 and np.all(dimensions < float(self.config.get("max_planar_measurement_mm", 1500.0)))
                                 and rectangularity >= float(self.config.get("minimum_rectangularity", 0.62)))
        if accepted_geometry:
            self.history.append(dimensions)
        else:
            self.history.clear()
        stable_count = int(self.config.get("minimum_stable_frames", 5))
        median = np.median(np.asarray(self.history), axis=0) if self.history else dimensions
        cv = (float(np.max(np.std(np.asarray(self.history), axis=0) / np.maximum(median, 1.0)))
              if len(self.history) >= 2 else 1.0)
        stable = len(self.history) >= stable_count and cv <= float(self.config.get("max_stability_cv", 0.025))
        color = (0, 180, 0) if stable and accepted_geometry else (0, 165, 255)
        cv2.drawContours(canvas, [np.round(detection.contour).astype(np.int32)], -1, color, 2)
        cv2.polylines(canvas, [measurement.box_px], True, (255, 90, 0), 2)
        label = detection.label if detection.label != "Vật thể" else "vat the dang hop"
        conf_text = f" {detection.confidence:.2f}" if detection.confidence is not None else ""
        cv2.putText(canvas, f"{label}{conf_text}: {median[0]:.1f} x {median[1]:.1f} mm",
                    (max(10, measurement.center_px[0] - 190), max(30, measurement.center_px[1] - 30)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.72, color, 2, cv2.LINE_AA)
        if not accepted_geometry:
            reason = (f"Hình dạng chưa đủ chữ nhật ({rectangularity:.0%})"
                      if rectangularity < float(self.config.get("minimum_rectangularity", 0.62))
                      else "Kích thước ngoài phạm vi đo")
            self._reject_frame(f"TỪ CHỐI: {reason}")
        elif not stable:
            self.last_result = None
            self.frame_pending = True
            self.frame_reason = "Kết quả chưa ổn định"
            self.result_var.set(f"Đang ổn định {len(self.history)}/{stable_count}: {median[0]:.1f} × {median[1]:.1f} mm")
        else:
            self.last_result = {
                "timestamp": datetime.now().isoformat(timespec="milliseconds"), "frame_id": self.frame_id,
                "label": label, "confidence": detection.confidence, "length_mm": float(median[0]),
                "width_mm": float(median[1]), "rectangularity": rectangularity, "stability_cv": cv,
                "distance_cm": self._optional_distance(), "plane_source": self.plane_source,
                "intrinsic_calibrated": bool(self.calibration and not self.calibration.approximate),
            }
            self.result_var.set(f"{median[0]:.1f} × {median[1]:.1f} mm | ổn định {max(0.0, 1.0-cv):.1%} | hình học {rectangularity:.0%}")
        intrinsic = "đã hiệu chuẩn nội tại" if self.calibration and not self.calibration.approximate else "chưa hiệu chuẩn nội tại"
        mode = self.detector_var.get()
        if mode in {"YOLO11-seg", "Kết hợp"}:
            detector_note = f"{mode} | YOLO {self.inference_ms:.0f} ms"
            if self.yolo_error:
                detector_note = f"{mode} | YOLO chưa sẵn sàng"
        else:
            detector_note = mode
        if time.monotonic() >= self.notice_until:
            self.status_var.set(f"{intrinsic} | {self.plane_source} | {detector_note}")
        return canvas

    def _update_frame(self, frame=None):
        self.frame_job = None
        if not self.running or self.capture is None:
            return
        if frame is None:
            ok, frame = self.capture.read()
            if not ok or frame is None:
                self.stop()
                self.result_var.set("Mất tín hiệu camera")
                return
        self.frame_id += 1
        processing_start = time.perf_counter()
        self.raw_frame = frame
        self.frame_timestamp = datetime.now().isoformat(timespec="milliseconds")
        frame = self._undistort(frame)
        self.last_frame = frame.copy()
        self.recent_frames.append(frame.copy())
        annotated = self._annotate(frame)
        self.last_annotated = annotated
        current_time = time.perf_counter()
        self.frame_ms = (current_time - processing_start) * 1000.0
        self.frame_times.append(current_time)
        fps = self._update_fps()
        self.fps_display.set(f"{fps:.1f} khung cập nhật/giây" if fps is not None else "")
        self._show_frame(annotated)
        self.frame_job = self.root.after(15, self._update_frame)

    def _show_frame(self, frame: np.ndarray):
        if not self.video_label.winfo_viewable():
            return
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        area_w, area_h = max(1, self.video_label.winfo_width()), max(1, self.video_label.winfo_height())
        scale = min(area_w / image.width, area_h / image.height)
        shown_w, shown_h = max(1, int(image.width * scale)), max(1, int(image.height * scale))
        self.camera_state_var.set(self.camera_size_note or f"Đang hoạt động  •  {image.width} × {image.height}")
        self.display_scale = scale
        self.display_offset = ((area_w - shown_w) // 2, (area_h - shown_h) // 2)
        photo = ImageTk.PhotoImage(image.resize((shown_w, shown_h), Image.Resampling.LANCZOS))
        self.video_label.configure(image=photo, text="")
        self.video_label.image = photo

    @staticmethod
    def _write_png(output: Path, image: np.ndarray):
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise OSError("OpenCV không mã hóa được ảnh PNG")
        encoded.tofile(str(output))
        if not output.exists() or output.stat().st_size == 0:
            raise OSError("Tệp ảnh không được tạo")

    def close(self):
        self.stop()
        self.inference_stop.set()
        self.inference_event.set()
        if self.inference_thread.is_alive():
            self.inference_thread.join(timeout=1.0)
        self.root.destroy()


def main():
    # Keep camera click coordinates and the Windows display scale consistent.
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    MeasurementApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
