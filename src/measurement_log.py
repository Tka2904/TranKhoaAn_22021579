"""Persistent measurement history and CSV export."""
from __future__ import annotations

import csv
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

RESULT_FIELDS = [
    "sample_id", "image_file", "timestamp", "frame_id", "label", "confidence",
    "length_mm", "width_mm", "true_length_mm", "true_width_mm",
    "abs_error_length_mm", "abs_error_width_mm", "ape_length_pct", "ape_width_pct",
    "distance_cm", "rectangularity", "stability_cv", "plane_source", "intrinsic_calibrated",
    "raw_image_file", "session_id", "session_name", "object_code", "position",
    "angle_deg", "lighting", "attempt", "status", "reason", "target_review",
    "operator_note", "detector_mode", "model", "camera_index", "image_width",
    "image_height", "profile_name", "calibration", "background_file", "frame_ms", "fps",
]

STATUS_LABELS = {"accepted": "Trả số đo", "rejected": "Từ chối", "pending": "Chưa ổn định"}
REVIEW_LABELS = {"": "Chưa đánh giá", "correct": "Đúng mặt vật", "wrong": "Nhầm vùng"}
LEGACY_SESSION = "Mẫu đã lưu trước đây"


def read_rows(path: Path) -> tuple[list[str], list[dict]]:
    if not path.exists():
        return [], []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def write_rows(path: Path, fields: list[str], rows) -> None:
    """Replace the CSV only after the new version has been written completely."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-", suffix=".tmp")
    staged = Path(name)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


@contextmanager
def _write_lock(path: Path):
    with path.with_suffix(".lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def append_row(path: Path, result: dict) -> None:
    with _write_lock(path):
        existing_fields, rows = read_rows(path)
        fields = list(dict.fromkeys([*existing_fields, *RESULT_FIELDS]))
        write_rows(path, fields, [*rows, result])


def row_status(row: dict) -> str:
    return row.get("status") or ("accepted" if row.get("length_mm") and row.get("width_mm") else "")


def session_label(row: dict) -> str:
    if not row.get("session_id"):
        return "Đo thường" if row.get("status") else LEGACY_SESSION
    started = row["session_id"].split("_", 1)[0]
    return f'{row.get("session_name") or "Phiên thử nghiệm"} · {started}'


def filter_rows(rows: list[dict], session: str, query: str, status: str) -> list[dict]:
    query = query.strip().casefold()
    return [
        row for row in rows
        if (not session or session_label(row) == session)
        and (not query or any(query in (row.get(key) or "").casefold()
                              for key in ("sample_id", "object_code", "label")))
        and (not status or status == row_status(row))
    ]


def session_summary(rows: list[dict], session_id: str) -> dict[str, int]:
    selected = [row for row in rows if row.get("session_id") == session_id]
    return {
        "total": len(selected),
        "accepted": sum(row_status(row) == "accepted" for row in selected),
        "rejected": sum(row_status(row) == "rejected" for row in selected),
        "pending": sum(row_status(row) == "pending" for row in selected),
        "wrong": sum(row.get("target_review") == "wrong" for row in selected),
    }
