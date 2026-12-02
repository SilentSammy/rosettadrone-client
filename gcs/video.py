"""Low-latency H.264/RTP camera receiver for RosettaDrone."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import threading
import time

import av
import cv2
import numpy as np


class RtpCameraFeed:
    """Receive RosettaDrone's RTP/H.264 stream and display its newest frame."""

    def __init__(self, port: int = 5600, window_name: str = "RosettaDrone Camera") -> None:
        self.port = port
        self.window_name = window_name
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._frame = None
        self._container = None
        self._thread: threading.Thread | None = None
        self._status = f"Waiting for RTP/H.264 on UDP {port}..."
        self._started_at = time.monotonic()
        self._sdp_path: Path | None = None

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    def start(self) -> None:
        if self._thread is not None:
            return
        self._sdp_path = self._write_sdp()
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def _write_sdp(self) -> Path:
        descriptor, name = tempfile.mkstemp(prefix="rosettadrone_", suffix=".sdp", text=True)
        sdp = (
            "v=0\n"
            "o=- 0 0 IN IP4 127.0.0.1\n"
            "s=RosettaDrone H264\n"
            "c=IN IP4 0.0.0.0\n"
            "t=0 0\n"
            f"m=video {self.port} RTP/AVP 96\n"
            "a=rtpmap:96 H264/90000\n"
            "a=recvonly\n"
        )
        with os.fdopen(descriptor, "w", encoding="ascii", newline="\n") as stream:
            stream.write(sdp)
        return Path(name)

    def _set_status(self, status: str) -> None:
        with self._lock:
            self._status = status

    def _capture_loop(self) -> None:
        assert self._sdp_path is not None
        try:
            container = av.open(
                str(self._sdp_path),
                mode="r",
                format="sdp",
                options={
                    "protocol_whitelist": "file,udp,rtp",
                    "fflags": "nobuffer",
                    "flags": "low_delay",
                },
            )
            self._container = container
            self._set_status(f"RTP receiver open on UDP {self.port}; waiting for frames...")
            for video_frame in container.decode(video=0):
                if self._stop.is_set():
                    break
                frame = video_frame.to_ndarray(format="bgr24")
                with self._lock:
                    self._frame = frame
                    self._status = f"Live RTP/H.264 video on UDP {self.port}"
        except Exception as exc:
            if not self._stop.is_set():
                self._set_status(f"RTP/H.264 error on UDP {self.port}: {exc}")

    def wait_for_frame(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if self._frame is not None:
                    return True
            time.sleep(0.02)
        return False

    def show(self, control_status: str = "") -> bool:
        """Draw the newest frame. Return False when Escape is pressed."""
        with self._lock:
            frame = None if self._frame is None else self._frame.copy()
            video_status = self._status

        if frame is None:
            frame = np.zeros((480, 854, 3), dtype=np.uint8)
            if time.monotonic() - self._started_at >= 5.0:
                video_status = (
                    f"No decodable video yet on UDP {self.port}. "
                    "Close this window and run video_probe.py."
                )
            cv2.putText(
                frame,
                video_status,
                (24, 230),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
        if control_status:
            cv2.putText(
                frame,
                control_status,
                (18, 34),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (0, 255, 0),
                2,
                cv2.LINE_AA,
            )

        cv2.imshow(self.window_name, frame)
        key = cv2.waitKey(1) & 0xFF
        return key != 27

    def close(self) -> None:
        self._stop.set()
        if self._container is not None:
            self._container.close()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        try:
            cv2.destroyWindow(self.window_name)
        except cv2.error:
            pass
        if self._sdp_path is not None:
            self._sdp_path.unlink(missing_ok=True)
