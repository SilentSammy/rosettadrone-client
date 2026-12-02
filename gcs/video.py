"""Low-latency H.264/RTP camera receiver for RosettaDrone."""

from __future__ import annotations

import multiprocessing as mp
import os
from pathlib import Path
from queue import Empty, Full
import tempfile
import time

import av
import cv2
import numpy as np

# Fork-after-Qt-init is a known deadlock hazard (the child can inherit a
# mutex held by a Qt-internal thread that no longer exists in it), so this
# module always spawns a fresh interpreter for the decode process instead of
# relying on Linux's default fork start method.
_MP = mp.get_context("spawn")


def _write_sdp(port: int) -> Path:
    descriptor, name = tempfile.mkstemp(prefix="rosettadrone_", suffix=".sdp", text=True)
    sdp = (
        "v=0\n"
        "o=- 0 0 IN IP4 127.0.0.1\n"
        "s=RosettaDrone H264\n"
        "c=IN IP4 0.0.0.0\n"
        "t=0 0\n"
        f"m=video {port} RTP/AVP 96\n"
        "a=rtpmap:96 H264/90000\n"
        "a=recvonly\n"
    )
    with os.fdopen(descriptor, "w", encoding="ascii", newline="\n") as stream:
        stream.write(sdp)
    return Path(name)


def _set_latest(q: "mp.Queue", value) -> None:
    """Keep only the newest item in a maxsize=1 queue, never blocking."""
    try:
        q.get_nowait()
    except Empty:
        pass
    try:
        q.put_nowait(value)
    except Full:
        pass


def _capture_worker(sdp_path: str, port: int, stop_event, frame_queue: "mp.Queue", status_queue: "mp.Queue") -> None:
    """Decode RTP/H.264 in a separate process so it can never starve the GUI process's GIL."""
    open_options = {
        "protocol_whitelist": "file,udp,rtp",
        "fflags": "nobuffer",
        "flags": "low_delay",
        "timeout": "2000000",
    }
    while not stop_event.is_set():
        try:
            container = av.open(sdp_path, mode="r", format="sdp", options=open_options)
            try:
                _set_latest(status_queue, f"RTP receiver open on UDP {port}; waiting for frames...")
                for video_frame in container.decode(video=0):
                    if stop_event.is_set():
                        break
                    frame = video_frame.to_ndarray(format="bgr24")
                    _set_latest(frame_queue, frame)
                    _set_latest(status_queue, f"Live RTP/H.264 video on UDP {port}")
            finally:
                container.close()
        except Exception as exc:
            if stop_event.is_set():
                break
            _set_latest(status_queue, f"RTP/H.264 error on UDP {port}: {exc}; retrying...")
            stop_event.wait(1.0)


class RtpCameraFeed:
    """Receive RosettaDrone's RTP/H.264 stream and display its newest frame.

    Decoding runs in a separate process (not a thread) so a fast, continuous
    stream can't monopolize the CPython GIL and stall the GUI/main process.
    """

    def __init__(self, port: int = 5600, window_name: str = "RosettaDrone Camera") -> None:
        self.port = port
        self.window_name = window_name
        self._stop = _MP.Event()
        self._frame_queue = _MP.Queue(maxsize=1)
        self._status_queue = _MP.Queue(maxsize=1)
        self._frame = None
        self._process: mp.process.BaseProcess | None = None
        self._status = f"Waiting for RTP/H.264 on UDP {port}..."
        self._started_at = time.monotonic()
        self._sdp_path: Path | None = None

    @property
    def status(self) -> str:
        self._drain_status()
        return self._status

    def start(self) -> None:
        if self._process is not None:
            return
        self._sdp_path = _write_sdp(self.port)
        self._process = _MP.Process(
            target=_capture_worker,
            args=(str(self._sdp_path), self.port, self._stop, self._frame_queue, self._status_queue),
            daemon=True,
        )
        self._process.start()

    def _drain_status(self) -> None:
        try:
            while True:
                self._status = self._status_queue.get_nowait()
        except Empty:
            pass

    def _drain_frame(self) -> bool:
        got_frame = False
        try:
            while True:
                self._frame = self._frame_queue.get_nowait()
                got_frame = True
        except Empty:
            pass
        return got_frame

    def wait_for_frame(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._drain_frame():
                return True
            time.sleep(0.02)
        return False

    def show(self, control_status: str = "") -> bool:
        """Draw the newest frame. Return False when Escape is pressed."""
        self._drain_frame()
        self._drain_status()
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
        if self._process is not None:
            self._process.join(timeout=2.0)
            if self._process.is_alive():
                self._process.terminate()
                self._process.join(timeout=1.0)
        try:
            cv2.destroyWindow(self.window_name)
        except cv2.error:
            pass
        if self._sdp_path is not None:
            self._sdp_path.unlink(missing_ok=True)
