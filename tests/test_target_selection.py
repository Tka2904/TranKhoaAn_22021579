import numpy as np
from types import SimpleNamespace

from app import MeasurementApp
from src.detectors import Detection


def rectangle(x0, y0, x1, y1, confidence):
    return Detection(np.array([[[x0,y0]],[[x1,y0]],[[x1,y1]],[[x0,y1]]], dtype=np.float32), 'target_surface', confidence)


def selector(weight):
    app = object.__new__(MeasurementApp)
    app.config = {'target_confidence_weight': weight}
    app.marker_corners = None
    app.target_bbox = None
    return app


def test_trained_selection_prefers_reliable_full_face_over_centered_fragment():
    full = rectangle(350,80,850,430,.85)
    fragment = rectangle(350,80,700,430,.35)
    assert selector(0)._select_target([full,fragment],(540,960,3)) is fragment
    assert selector(.4)._select_target([full,fragment],(540,960,3)) is full
    app = selector(.4)
    app.target_bbox = app._bbox(fragment.contour)
    assert app._select_target([full,fragment],(540,960,3)) is full


def test_target_at_crosshair_still_beats_distant_high_confidence_object():
    target = rectangle(400,200,560,340,.7)
    distant = rectangle(760,30,930,160,.99)
    assert selector(.4)._select_target([target,distant],(540,960,3)) is target


def test_recording_background_preserves_selected_yolo_mode():
    app = selector(.4)
    mode = {'value': 'YOLO11-seg'}
    app.detector_var = SimpleNamespace(get=lambda: mode['value'], set=lambda value: mode.update(value=value))
    app.running = True
    app.last_frame = np.zeros((12,12,3), dtype=np.uint8)
    app.recent_frames = [app.last_frame.copy() for _ in range(5)]
    saved = []
    app.background_detector = SimpleNamespace(set_background=lambda frame: saved.append(frame))
    app._write_png = lambda *_: None
    app.history = []
    app.status_var = SimpleNamespace(set=lambda _: None)
    app.profile_display = SimpleNamespace(set=lambda _: None)
    app.result_var = SimpleNamespace(set=lambda _: None)
    app.capture_empty_background()
    assert mode['value'] == 'YOLO11-seg'
    assert len(saved) == 1
    np.testing.assert_array_equal(saved[0], app.last_frame)
