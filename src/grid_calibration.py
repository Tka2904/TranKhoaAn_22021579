"""Fit a fixed metric plane from a printed checkerboard in a rectified image."""
from __future__ import annotations

import cv2
import numpy as np


def fit_grid(image_points, columns, rows, square_mm, image_size):
    """Return pixel-to-mm homography and fit diagnostics for ordered inner corners."""
    points = np.asarray(image_points, dtype=np.float64).reshape(-1, 2)
    if not (3 <= columns <= 20 and 3 <= rows <= 20 and np.isfinite(square_mm) and square_mm > 0):
        raise ValueError("Cần 3–20 góc trong mỗi chiều và cạnh ô lớn hơn 0 mm.")
    if len(points) != columns * rows or not np.isfinite(points).all():
        raise ValueError("Số góc tìm được không khớp cấu hình bàn cờ.")

    metric = np.mgrid[:columns, :rows].T.reshape(-1, 2) * square_mm
    metric_to_image, mask = cv2.findHomography(metric, points, cv2.RANSAC, 2.0)
    if metric_to_image is None or mask is None:
        raise ValueError("Không xác định được mặt phẳng từ lưới góc.")
    used = mask.ravel().astype(bool)
    count = int(used.sum())
    if count < np.ceil(0.85 * len(points)):
        raise ValueError("Quá nhiều góc lệch khỏi lưới. Kiểm tra bảng có phẳng và ảnh có rõ không.")

    hull = cv2.convexHull(points[used].astype(np.float32)).reshape(-1, 2)
    coverage = cv2.contourArea(hull) / (image_size[0] * image_size[1])
    if coverage < .035:
        raise ValueError("Bàn cờ chiếm quá ít khung hình. Dùng bảng lớn hơn hoặc đặt gần camera.")
    refined, _ = cv2.findHomography(metric[used], points[used], 0)
    if refined is None or not np.isfinite(refined).all() or np.linalg.matrix_rank(refined) < 3:
        raise ValueError("Mặt phẳng lưới không hợp lệ.")
    reprojections = cv2.perspectiveTransform(metric[used].reshape(-1, 1, 2), refined).reshape(-1, 2)
    rms = float(np.sqrt(np.mean(np.sum((reprojections - points[used]) ** 2, axis=1))))
    if not np.isfinite(rms) or rms > 1.5:
        raise ValueError("Sai số khớp lưới quá lớn. Kiểm tra nội tại camera và độ phẳng của bảng.")
    return np.linalg.inv(refined), {
        "columns": columns, "rows": rows, "square_mm": square_mm,
        "points": count, "total": len(points), "rms_px": rms, "coverage": coverage,
        "hull_px": hull.tolist(),
    }


def find_grid(frame, columns, rows, square_mm):
    """Detect the board in a snapshot taken after lens distortion correction."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    found, corners = cv2.findChessboardCornersSB(gray, (columns, rows), cv2.CALIB_CB_NORMALIZE_IMAGE)
    if not found:
        raise ValueError("Không thấy đủ góc bàn cờ. Kiểm tra số góc trong và để thấy toàn bộ bảng.")
    return fit_grid(corners, columns, rows, square_mm, (gray.shape[1], gray.shape[0]))


def grid_region_status(box, grid):
    if not grid:
        return None
    hull = np.asarray(grid.get("hull_px", []), dtype=np.float32)
    if hull.ndim != 2 or hull.shape[1] != 2 or len(hull) < 3 or not np.isfinite(hull).all():
        return None
    return all(cv2.pointPolygonTest(hull, tuple(map(float, point)), False) >= 0 for point in box)
