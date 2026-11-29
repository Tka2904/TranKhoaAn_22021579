"""Named, reusable camera and plane setups."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

import numpy as np


def list_profiles(directory: Path) -> dict[str, Path]:
    profiles = {}
    for path in directory.glob("*.npz"):
        try:
            with np.load(path, allow_pickle=False) as data:
                profiles[str(data["name"])] = path
        except (OSError, ValueError, KeyError, BadZipFile):
            continue
    return dict(sorted(profiles.items(), key=lambda item: item[0].casefold()))


def save_profile(directory: Path, name: str, setup: dict, background: np.ndarray | None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = list_profiles(directory).get(name) or directory / f"{uuid4().hex}.npz"
    fd, temp_name = tempfile.mkstemp(dir=directory, suffix=".tmp")
    staged = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            image = background if background is not None else np.empty(0, dtype=np.uint8)
            np.savez_compressed(handle, name=name, setup=json.dumps(setup, ensure_ascii=False), background=image)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)
    return path


def load_profile(path: Path) -> tuple[dict, np.ndarray | None]:
    with np.load(path, allow_pickle=False) as data:
        setup = json.loads(str(data["setup"]))
        background = data["background"]
    plane = np.asarray(setup["homography"], dtype=np.float64)
    if plane.shape != (3, 3) or not np.all(np.isfinite(plane)) or abs(np.linalg.det(plane)) < 1e-15:
        raise ValueError("Ma trận hiệu chuẩn trong hồ sơ không hợp lệ.")
    matrix, distortion = np.asarray(setup["camera_matrix"]), np.asarray(setup["distortion"])
    if (matrix.shape != (3, 3) or not np.all(np.isfinite(matrix))
            or distortion.size < 4 or not np.all(np.isfinite(distortion))):
        raise ValueError("Thông số nội tại trong hồ sơ không hợp lệ.")
    width, height = (int(v) for v in setup["image_size"])
    if background.size and background.shape != (height, width, 3):
        raise ValueError("Ảnh nền không khớp độ phân giải của hồ sơ.")
    return setup, background if background.size else None
