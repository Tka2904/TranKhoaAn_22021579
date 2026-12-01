from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from app import MeasurementApp
from src.detectors import Detection
from src.grid_calibration import find_grid, fit_grid, grid_region_status
from src.measurement import transform_points
from src.measurement_log import session_statistics


def test_grid_recovers_metric_plane_and_identifies_extrapolation():
    columns, rows = 6, 5
    metric = np.mgrid[:columns, :rows].T.reshape(-1, 2) * 25.0
    projection = np.array([[3.4, 0.15, 82], [0.2, 3.2, 95], [.00085, .00035, 1]])
    projected = transform_points(metric, projection)
    corrupted = projected.copy()
    corrupted[9] += [23, -31]
    h, grid = fit_grid(corrupted, columns, rows, 25.0, (640, 480))
    assert grid["points"] == 29
    assert grid["rms_px"] < .01
    np.testing.assert_allclose(transform_points(projected, h), metric, atol=.005)
    assert grid_region_status(projected[[7, 8, 14, 13]], grid)
    assert not grid_region_status([[15, 20], [20, 20], [20, 25], [15, 25]], grid)
    with pytest.raises(ValueError, match="chiếm quá ít"):
        fit_grid(projected / 10, columns, rows, 25.0, (640, 480))


def test_actual_opencv_detection_on_rendered_checkerboard():
    image = np.full((480, 640, 3), 235, dtype=np.uint8)
    square = 44
    for y in range(7):
        for x in range(7):
            color = 25 if (x + y) % 2 == 0 else 245
            image[80+y*square:80+(y+1)*square, 155+x*square:155+(x+1)*square] = color
    h, grid = find_grid(image, 6, 6, 25.)
    assert grid["points"] == 36
    a, b = transform_points([[243, 190], [419, 190]], h)
    assert np.linalg.norm(b - a) == pytest.approx(100, abs=.3)


def test_click_uses_contour_and_does_not_fall_back_to_another_box():
    app = object.__new__(MeasurementApp)
    app.config, app.marker_corners, app.target_bbox = {}, None, None
    box = Detection(np.array([[[300, 100]], [[430, 100]], [[430, 250]], [[300, 250]]],
                             dtype=np.float32), "Hộp", .99)
    triangle = Detection(np.array([[[80, 70]], [[200, 70]], [[80, 200]]], dtype=np.float32),
                         "Hộp", .6)
    app.target_point = (100., 100.)
    assert app._select_target([box, triangle], (480, 640, 3)) is triangle
    # Inside the triangle's bounding rectangle, outside the actual contour.
    app.target_point = (185., 185.)
    assert app._select_target([box, triangle], (480, 640, 3)) is None


def test_visible_aruco_cannot_overwrite_fixed_grid_plane():
    app = object.__new__(MeasurementApp)
    app.plane_h = np.eye(3)
    app.plane_source = "bàn cờ 6 × 6"
    app.config = {}
    corners = np.array([[10, 10], [110, 10], [110, 110], [10, 110]], dtype=np.float32)
    app.marker_tracker = SimpleNamespace(detect=lambda frame, marker: (corners, None))
    app._automatic_marker(np.zeros((480, 640, 3), dtype=np.uint8))
    np.testing.assert_array_equal(app.plane_h, np.eye(3))
    assert app.marker_corners is corners


def test_session_keeps_failures_in_trial_count_and_wrong_measurements_in_error():
    common = dict(session_id="s1", object_code="T01", detector_mode="YOLO11-seg",
                  true_length_mm="80", true_width_mm="60")
    rows = [
        dict(common, status="accepted", length_mm="82", width_mm="59"),
        dict(common, status="accepted", length_mm="76", width_mm="63", target_review="wrong"),
        dict(common, status="rejected"),
        dict(common, status="pending"),
        dict(common, status="accepted", length_mm="84", width_mm="60", true_length_mm=""),
        dict(common, detector_mode="Nền trống", status="accepted", length_mm="80", width_mm="60"),
        dict(common, session_id="s2", status="accepted", length_mm="100", width_mm="90"),
    ]
    groups = {group["detector_mode"]: group for group in session_statistics(rows, "s1")}
    g = groups["YOLO11-seg"]
    assert (g["total"], g["returned"], g["n_errors"], g["wrong_target"]) == (5, 3, 2, 1)
    assert g["bias_l_mm"] == -1 and g["mae_l_mm"] == 3
    assert g["rmse_l_mm"] == pytest.approx(np.sqrt(10))
    assert groups["Nền trống"]["mae_w_mm"] == 0
