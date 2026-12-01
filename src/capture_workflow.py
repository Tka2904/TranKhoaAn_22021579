"""Save live measurements, experiment trials, and reusable bench setups."""
from __future__ import annotations

from collections import deque
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time
import tkinter as tk
from tkinter import messagebox
from uuid import uuid4

import cv2
import numpy as np

from src.bench_profiles import list_profiles, load_profile, save_profile
from src.measurement_log import append_row, read_rows


class CaptureWorkflow:
    def _init_workflow(self, root):
        self.raw_frame = None
        self.frame_reason = ""
        self.frame_region = None
        self.frame_pending = False
        self.frame_timestamp = ""
        self.frame_times = deque(maxlen=60)
        self.frame_ms = 0.0
        self.active_camera_index = None
        self.plane_camera_index = None
        self.background_identity = None
        self.project_path = root
        self.measurements_path = root / "measurements.csv"
        self.profiles_path = root / "bench_profiles"
        self.active_profile = ""
        self.profile_intrinsics = None
        self.active_session_id = ""
        self.last_session_id = ""
        self.session_name = ""
        self.session_display = tk.StringVar(value="Đo thường")
        self.profile_display = tk.StringVar(value="Chưa chọn hồ sơ")
        self.fps_display = tk.StringVar(value="")

    def _reset_frame_state(self, *_):
        self.history.clear()
        self.target_bbox = None
        self.raw_frame = None
        self.last_annotated = None
        self.last_result = None
        self.frame_region = None
        self.result_var.set("Đang chờ khung hình mới" if self.running else "Chưa có kết quả")

    def _reject_frame(self, reason):
        self.last_result = None
        self.history.clear()
        self.frame_reason = reason
        self.result_var.set(reason)

    def _update_fps(self):
        if len(self.frame_times) >= 2:
            duration = self.frame_times[-1] - self.frame_times[0]
            if duration > 0:
                return (len(self.frame_times) - 1) / duration
        return None

    def _optional_distance(self):
        try:
            value = self.distance_cm_var.get()
            return value if np.isfinite(value) and value > 0 else None
        except tk.TclError:
            return None

    def load_measurements(self):
        return read_rows(self.measurements_path)

    def start_session(self, name):
        name = name.strip()
        if not name:
            messagebox.showwarning("Thiếu tên phiên", "Nhập tên cho phiên thử nghiệm.", parent=self.root)
            return False
        stamp = datetime.now().isoformat(sep=" ", timespec="milliseconds")
        self.active_session_id = f"{stamp}_{uuid4().hex}"
        self.session_name = name
        self.session_display.set(f"Phiên đang chạy · {name}")
        self.capture_button.configure(text="Ghi lượt thử")
        return True

    def end_session(self):
        self.last_session_id = self.active_session_id
        self.active_session_id = ""
        self.session_name = ""
        self.session_display.set("Đo thường")
        self.capture_button.configure(text="Lưu kết quả")

    def _reference_sizes(self, trial):
        if trial is None:
            values = [self.true_length_var.get(), self.true_width_var.get()]
            if values == [0.0, 0.0]:
                return None
        else:
            values = [trial.pop("reference_length"), trial.pop("reference_width")]
            if values == ["", ""]:
                return None
            values = [float(value.replace(",", ".")) for value in values]
        if any(not np.isfinite(value) or value <= 0 for value in values):
            raise ValueError("Kích thước đối chiếu cần là hai số dương.")
        return sorted(values, reverse=True)

    def _tolerance_mm(self):
        try:
            value = float(self.tolerance_var.get().replace(",", "."))
            return value if np.isfinite(value) and value > 0 else None
        except ValueError:
            return None

    def _calibration_details(self):
        result = {"homography": self.plane_h.tolist() if self.plane_h is not None else None}
        if self.grid_details is not None:
            result["grid"] = self.grid_details
        if self.calibration is not None:
            result["camera_matrix"] = self.calibration.camera_matrix.tolist()
            result["distortion"] = self.calibration.distortion.tolist()
            result["approximate"] = self.calibration.approximate
        return result

    def _save_trial_background(self, mode):
        background = self.background_detector.background
        if background is None or background.shape != self.raw_frame.shape or mode not in {
            "Nền trống", "Kết hợp",
        }:
            return ""
        if self.background_identity is None:
            self.background_identity = hashlib.sha256(background.tobytes()).hexdigest()
        folder = self.project_path / "measurement_backgrounds"
        folder.mkdir(exist_ok=True)
        output = folder / f"{self.background_identity}.png"
        if not output.exists():
            temporary = output.with_suffix(f".{uuid4().hex}.tmp")
            try:
                self._write_png(temporary, background)
                temporary.replace(output)
            finally:
                temporary.unlink(missing_ok=True)
        return str(output.relative_to(self.project_path))

    def save_sample(self):
        trial = self.session_views.next_trial() if self.active_session_id else None
        if self.last_annotated is None or self.raw_frame is None:
            messagebox.showwarning("Chưa có ảnh", "Bắt đầu camera và chờ có khung hình.", parent=self.root)
            return
        if trial is None and self.last_result is None:
            messagebox.showwarning("Chưa có phép đo hợp lệ", "Giữ vật ổn định đến khi có kết quả.",
                                   parent=self.root)
            return
        try:
            reference = self._reference_sizes(trial)
            if trial is not None:
                if trial["attempt"] and int(trial["attempt"]) < 1:
                    raise ValueError("Lần đặt lại phải là số nguyên dương.")
                if trial["angle_deg"]:
                    angle = float(trial["angle_deg"].replace(",", "."))
                    if not np.isfinite(angle):
                        raise ValueError("Góc cần là một số hữu hạn.")
                    trial["angle_deg"] = angle
        except (ValueError, tk.TclError):
            messagebox.showwarning("Kiểm tra thông tin",
                                   "Nhập hai cạnh đối chiếu lớn hơn 0 hoặc bỏ cả hai. "
                                   "Góc cần là số và lần đặt lại cần là số nguyên dương.",
                                   parent=self.root)
            return

        result = dict(self.last_result or {})
        if reference:
            tolerance = self._tolerance_mm()
            length, width = reference
            result.update(true_length_mm=length, true_width_mm=width, tolerance_mm=tolerance)
            if self.last_result is not None:
                error_l = abs(result["length_mm"] - length)
                error_w = abs(result["width_mm"] - width)
                result.update(abs_error_length_mm=error_l, abs_error_width_mm=error_w,
                              within_tolerance=(max(error_l, error_w) <= tolerance
                                                if tolerance is not None else None),
                              ape_length_pct=error_l / length * 100, ape_width_pct=error_w / width * 100)
        captured_at = datetime.now()
        sample_id = f"measurement_{captured_at:%Y%m%d_%H%M%S_%f}"
        folder = self.project_path / "measurement_images"
        output = folder / f"{sample_id}.png"
        raw_output = folder / "original" / f"{sample_id}.png"
        height, width = self.raw_frame.shape[:2]
        mode = self.detector_var.get()
        status = "accepted" if self.last_result is not None else ("pending" if self.frame_pending else "rejected")
        result.update(trial or {})
        result.update(
            sample_id=sample_id, frame_id=self.frame_id, timestamp=self.frame_timestamp,
            image_file=str(output.relative_to(self.project_path)),
            raw_image_file=str(raw_output.relative_to(self.project_path)), status=status,
            reason=self.frame_reason, session_id=self.active_session_id, session_name=self.session_name,
            detector_mode=mode, model=Path(self.config["model"]).name if mode in {"YOLO11-seg", "Kết hợp"} else "",
            camera_index=self.active_camera_index, image_width=width, image_height=height,
            plane_source=self.plane_source, intrinsic_calibrated=bool(self.calibration and not self.calibration.approximate),
            distance_cm=self._optional_distance(), profile_name=self.active_profile,
            calibration=json.dumps(self._calibration_details(), separators=(",", ":")),
            frame_ms=round(self.frame_ms, 2), fps=self._update_fps(),
            target_x_px=round(self.target_point[0], 1) if self.target_point else None,
            target_y_px=round(self.target_point[1], 1) if self.target_point else None,
            within_grid=self.frame_region,
        )
        try:
            raw_output.parent.mkdir(parents=True, exist_ok=True)
            result["background_file"] = self._save_trial_background(mode)
            self._write_png(output, self.last_annotated)
            self._write_png(raw_output, self.raw_frame)
            append_row(self.measurements_path, result)
        except (OSError, UnicodeError, cv2.error) as exc:
            for image in (output, raw_output):
                try:
                    image.unlink(missing_ok=True)
                except OSError:
                    pass
            messagebox.showerror("Không lưu được lượt đo",
                                 f"{exc}\n\nNếu measurements.csv đang mở trong Excel, hãy đóng tệp rồi thử lại.",
                                 parent=self.root)
            return
        if trial is not None:
            self.session_views.trial_saved(trial)
        self.notice_until = time.monotonic() + 4.0
        self.status_var.set(f"Đã lưu {sample_id}")

    def _clear_profile_label(self):
        self.active_profile = ""
        self.profile_intrinsics = None
        self.profile_display.set("Chưa chọn hồ sơ")

    def save_bench_profile(self, name):
        if (not self.running or self.manual_mode or self.plane_h is None
                or self.plane_source == "ArUco theo từng khung"):
            raise ValueError("Mở camera và hiệu chuẩn bằng bàn cờ, mẫu 4 góc hoặc khóa ArUco trước.")
        background = self.background_detector.background
        if background is not None and background.shape[:2] != self.last_frame.shape[:2]:
            background = None
        if self.detector_var.get() == "Nền trống" and background is None:
            raise ValueError("Ghi nền trống trước khi lưu hồ sơ.")
        setup = {
            **self._calibration_details(), "source": self.plane_source, "image_size": self.plane_image_size,
            "camera_index": self.active_camera_index, "distance_cm": self._optional_distance(),
            "detector_mode": self.detector_var.get(),
        }
        save_profile(self.profiles_path, name, setup, background)
        self.active_profile = name
        self.profile_intrinsics = (self.calibration.camera_matrix.copy(), self.calibration.distortion.copy(),
                                   self.calibration.approximate)
        self.profile_display.set(name)

    def apply_bench_profile(self, name):
        setup, background = load_profile(list_profiles(self.profiles_path)[name])
        if self.running:
            self.stop()
        self.camera_var.set(setup["camera_index"])
        resolution = " × ".join(map(str, setup["image_size"]))
        if resolution not in self.resolution_options:
            self.resolution_options += (resolution,)
            self.resolution_select.configure(values=self.resolution_options)
        self.resolution_var.set(resolution)
        self.detector_var.set(setup["detector_mode"].removesuffix(" (khuyên dùng)"))
        self.distance_cm_var.set(setup["distance_cm"] or 0)
        self.plane_h = np.asarray(setup["homography"], dtype=np.float64)
        self.plane_source = setup["source"]
        self.grid_details = setup.get("grid")
        self.plane_intrinsic_id = None
        self.grid_generation += 1
        self.plane_image_size = tuple(setup["image_size"])
        self.plane_camera_index = setup["camera_index"]
        self.background_detector.set_background(background)
        self.background_identity = None
        self.active_profile = name
        self.profile_intrinsics = (np.asarray(setup["camera_matrix"]), np.asarray(setup["distortion"]),
                                   bool(setup["approximate"]))
        self.profile_display.set(name)
        self.calibration_var.set(self.plane_label(name))
        self.status_var.set("Đã áp dụng hồ sơ. Kiểm tra camera giữ nguyên vị trí trước khi bắt đầu.")

    def camera_moved(self):
        self.clear_plane()
        self.background_detector.set_background(None)
        self.background_identity = None
        self.recent_frames.clear()
        try:
            (self.project_path / "background_reference.png").unlink(missing_ok=True)
        except OSError as exc:
            messagebox.showwarning("Không xóa được nền lưu sẵn", str(exc), parent=self.root)
        self.status_var.set("Camera đã di chuyển. Hiệu chuẩn lại mặt phẳng và ghi nền trống.")
