"""Camera and file frame sources."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from .config import CameraConfig


class CameraSource:
    def __init__(self, config: CameraConfig) -> None:
        self.config = config
        self._capture: Optional[cv2.VideoCapture] = None
        self.name = f"camera {config.index}"

    def open(self) -> None:
        index = int(self.config.index)
        # AVFoundation avoids the generic backend picking a wrong device on
        # macOS and uses the same permission as QuickTime/FaceTime.
        backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
        capture = cv2.VideoCapture(index, backend)
        if not capture.isOpened():
            capture.release()
            raise RuntimeError(
                f"could not open camera {index}. On macOS, grant Camera permission "
                "to Terminal/iTerm (System Settings > Privacy & Security > Camera), "
                "close other apps using the camera, then retry."
            )
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, int(self.config.width))
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, int(self.config.height))
        capture.set(cv2.CAP_PROP_FPS, int(self.config.fps))
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._capture = capture

    def read(self) -> Optional[np.ndarray]:
        if self._capture is None:
            raise RuntimeError("camera is not open")
        ok, frame = self._capture.read()
        if not ok or frame is None:
            return None
        return frame

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self) -> "CameraSource":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class VideoSource:
    def __init__(self, path: str) -> None:
        self.path = path
        self.name = Path(path).name
        self._capture: Optional[cv2.VideoCapture] = None

    def open(self) -> None:
        capture = cv2.VideoCapture(self.path)
        if not capture.isOpened():
            capture.release()
            raise RuntimeError(f"could not open video: {self.path}")
        self._capture = capture

    def read(self) -> Optional[np.ndarray]:
        if self._capture is None:
            raise RuntimeError("video is not open")
        ok, frame = self._capture.read()
        if not ok or frame is None:
            return None
        return frame

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self) -> "VideoSource":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class ImageSource:
    """A single still frame, repeated while the preview window is open."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.name = Path(path).name
        self._frame: Optional[np.ndarray] = None

    def open(self) -> None:
        frame = cv2.imread(self.path)
        if frame is None:
            raise RuntimeError(f"could not read image: {self.path}")
        self._frame = frame

    def read(self) -> Optional[np.ndarray]:
        if self._frame is None:
            raise RuntimeError("image is not open")
        time.sleep(0.03)
        return self._frame.copy()

    def close(self) -> None:
        self._frame = None

    def __enter__(self) -> "ImageSource":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
