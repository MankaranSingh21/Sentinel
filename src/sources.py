"""
sources.py
One video source abstraction for the four things a deployment actually
points the pipeline at:

  * a local file          ``data/yongedundas.mp4``
  * a webcam index        ``0``
  * an RTSP camera        ``rtsp://user:pass@10.0.0.9:554/Streaming/Channels/101``
  * an HTTP(S) stream     ``http://10.0.0.9/mjpg/video.mjpg`` · ``https://host/live.m3u8``

The pipeline used to call ``cv2.VideoCapture`` directly, which is fine for a
file and quietly wrong for a camera. A file is a *fixed, replayable* sequence:
every frame matters and the only thing that ends the loop is EOF. A live feed
is the opposite — it is a clock. Frames arrive whether or not anything is
ready for them, the connection drops regularly, and a frame that is three
seconds old is not evidence about the present. Those two contracts cannot be
served by the same read loop, so this module makes the distinction explicit
and keeps each one honest.

Frame-pacing policy (the key design decision)
---------------------------------------------
**File sources process every frame.** No pacing, no dropping, no reader
thread: ``read()`` is a straight passthrough to ``cv2.VideoCapture.read()``.
A file is the measurement substrate for reproducible numbers, so it must stay
bit-identical to the old behaviour however slow inference is.

**Live sources always process the newest frame and drop whatever accumulated
behind it.** A decoder thread pulls frames at wire speed into a one-slot
buffer; each new frame overwrites the one sitting there unconsumed (counted in
``stats.frames_dropped``). The consumer therefore always gets the most recent
frame the camera has sent.

Why that way, rather than just reading in order and letting the loop lag?
Because ``cv2.VideoCapture.read()`` on an RTSP/HTTP stream returns the oldest
*buffered* frame, not the current one. If inference runs at 8 fps against a
25 fps camera, an in-order read loop falls behind by 17 frames every second —
permanently and without bound. After a minute the "live" view is a minute
stale, latency grows for as long as the process runs, and the conflict the
operator needs to see now surfaces when it no longer matters. Dropping stale
frames instead bounds latency at roughly one inference period, at the cost of
sampling the stream rather than seeing all of it. For a near-miss monitor that
is the right trade: conflicts last for many frames, and a conflict reported
late is worth much less than a conflict reported on a subset of frames.

Dropping also keeps the geometry correct. Frame indices handed to the caller
are the *decoder's* indices, not a count of processed frames, so they skip
when frames are dropped. Everything downstream that measures motion divides
position change by the frame-index delta (``near_miss.smoothed_velocity``) or
converts an index to a timestamp via ``fps``, so a track that was sampled
every third frame still yields the correct speed in px/frame and m/s. Had the
indices been renumbered densely, every dropped frame would have inflated
measured velocity and manufactured conflicts.

Reconnection
------------
Real RTSP cameras drop out constantly — PoE blips, NVR restarts, Wi-Fi.
A read failure on a live source is therefore treated as an expected event, not
an end of stream: the capture is torn down and reopened with exponential
backoff (``RetryPolicy``), bounded so a decommissioned camera eventually ends
the run instead of spinning forever. The attempt counter resets once frames
flow again, so a camera that blips hourly never exhausts its budget. Every
attempt is logged. A file that fails to read is just EOF.

Timeouts
--------
A dead camera must not hang the process. Two layers:
  * FFmpeg-level open/read timeouts, so a blocked socket fails the read rather
    than parking the decoder thread forever;
  * a consumer-side stall timeout, so even if the decoder wedges below our
    control the frame iterator ends cleanly and the pipeline flushes its CSVs.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

import cv2
import numpy as np

log = logging.getLogger("sentinel.sources")

#: Fallback frame rate when a source will not say what its rate is. Live
#: streams frequently report 0 or a container timebase (e.g. 90000).
DEFAULT_FPS = 30.0

#: Plausible range for a reported frame rate on a live source. Anything
#: outside it is a container artefact, not a camera's real rate.
FPS_SANE_RANGE = (1.0, 240.0)


class SourceKind(str, Enum):
    """How the ``--source`` string was interpreted."""

    FILE = "file"
    WEBCAM = "webcam"
    RTSP = "rtsp"
    HTTP = "http"
    OTHER_LIVE = "other_live"  # rtmp / udp / srt / tcp — live, no special casing

    @property
    def live_by_default(self) -> bool:
        """Whether this kind is a clock rather than a replayable sequence.

        A webcam counts: it produces frames in real time and cannot be
        rewound, so falling behind it is just as wrong as falling behind an
        RTSP camera.
        """
        return self is not SourceKind.FILE


_LIVE_SCHEMES = {
    "rtsp": SourceKind.RTSP,
    "rtsps": SourceKind.RTSP,
    "http": SourceKind.HTTP,
    "https": SourceKind.HTTP,
    "rtmp": SourceKind.OTHER_LIVE,
    "rtmps": SourceKind.OTHER_LIVE,
    "udp": SourceKind.OTHER_LIVE,
    "srt": SourceKind.OTHER_LIVE,
    "tcp": SourceKind.OTHER_LIVE,
}


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential backoff for a live source that drops out.

    Bounded deliberately: an unbounded retry loop turns a camera that has been
    physically removed into a process that never exits and never reports, which
    is worse than a run that ends and says why.
    """

    max_attempts: int = 10
    initial_delay_s: float = 1.0
    max_delay_s: float = 30.0
    backoff: float = 2.0

    def delay_for(self, attempt: int) -> float:
        """Delay before `attempt` (1-based)."""
        exponent = max(attempt - 1, 0)
        return min(self.initial_delay_s * (self.backoff ** exponent), self.max_delay_s)


@dataclass(frozen=True)
class SourceOptions:
    """Tunables that only matter for live sources (except ``force_live``)."""

    #: Give up on an unresponsive connect attempt after this long.
    open_timeout_s: float = 10.0
    #: Fail an individual frame read after this long, so a stalled socket
    #: surfaces as a reconnect rather than a hang.
    read_timeout_s: float = 10.0
    #: If no frame reaches the consumer for this long — including time spent
    #: reconnecting — the source is declared dead and the iterator ends
    #: cleanly. Must comfortably exceed a few backoff delays.
    stall_timeout_s: float = 60.0
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    #: Prefer TCP for RTSP: UDP loses packets under load and produces smeared
    #: frames, which detection reads as motion that did not happen.
    rtsp_transport: str = "tcp"
    #: Override the file/live decision. ``True`` lets a local file exercise the
    #: live code path (drop-stale + reconnect) for testing; ``False`` makes an
    #: HTTP URL that is really a static mp4 behave like a file.
    force_live: Optional[bool] = None


@dataclass(frozen=True)
class SourceInfo:
    """Everything the pipeline needs to know about a source up front."""

    uri: str
    kind: SourceKind
    is_live: bool
    fps: float
    width: int
    height: int
    #: Frames in the file, when the container knows. ``None`` for live.
    frame_count: Optional[int] = None

    @property
    def duration_s(self) -> Optional[float]:
        if not self.frame_count or self.fps <= 0:
            return None
        return self.frame_count / self.fps

    def describe(self) -> str:
        shape = f"{self.width}x{self.height} @ {self.fps:.3g} fps"
        if self.is_live:
            return f"{self.kind.value} (live) {shape}"
        length = self.duration_s
        tail = f", {self.frame_count} frames / {length:.1f} s" if length else ""
        return f"{self.kind.value} {shape}{tail}"


@dataclass
class SourceStats:
    """Counters worth printing in a run summary."""

    frames_read: int = 0          # frames handed to the consumer
    frames_dropped: int = 0       # decoded but superseded before consumption
    reconnects: int = 0
    failed_attempts: int = 0

    def describe(self) -> str:
        return (f"{self.frames_read} frames consumed, {self.frames_dropped} dropped "
                f"as stale, {self.reconnects} reconnect(s)")


def classify_source(source: str) -> SourceKind:
    """Map a ``--source`` string onto a :class:`SourceKind`.

    Order matters: a bare integer is a webcam index (``0``), a URI scheme we
    know is live, and anything else is a path on disk. Note that an HTTP URL is
    assumed live — the realistic HTTP case is an MJPEG or HLS endpoint, and
    treating a genuinely static file as live only costs frame drops, whereas
    treating a live stream as a file costs unbounded latency. Override with
    ``SourceOptions.force_live=False``.
    """
    text = str(source).strip()
    if text.isdigit():
        return SourceKind.WEBCAM
    scheme = text.split("://", 1)[0].lower() if "://" in text else ""
    if scheme in _LIVE_SCHEMES:
        return _LIVE_SCHEMES[scheme]
    return SourceKind.FILE


class VideoSource:
    """A video source with one read contract for files and live streams.

    Typical use::

        with VideoSource("rtsp://cam/stream") as src:
            print(src.info.describe())
            for frame_idx, frame in src:
                ...

    ``frame_idx`` is the decoder's index. For a file it increments by one; for
    a live source it skips over dropped frames, which is what keeps velocity
    and timestamp maths correct (see the module docstring).
    """

    def __init__(self, source: str, options: Optional[SourceOptions] = None):
        self.uri = str(source)
        self.options = options or SourceOptions()
        self.kind = classify_source(self.uri)
        self.is_live = (self.options.force_live
                        if self.options.force_live is not None
                        else self.kind.live_by_default)
        self.stats = SourceStats()

        self._cap: Optional[cv2.VideoCapture] = None
        self._info: Optional[SourceInfo] = None
        self._opened = False
        self._closed = False

        # --- live-only machinery -------------------------------------------
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._frame_ready = threading.Condition(self._lock)
        self._pending: Optional[Tuple[int, np.ndarray]] = None
        self._decode_idx = 0
        self._stop = threading.Event()
        self._ended = False            # decoder finished or gave up
        self._end_reason: Optional[str] = None

    # ── lifecycle ───────────────────────────────────────────────────────
    @property
    def info(self) -> SourceInfo:
        """Metadata; opens the source on first access."""
        if self._info is None:
            self.open()
        assert self._info is not None
        return self._info

    def open(self) -> SourceInfo:
        """Open the source and read its metadata. Idempotent."""
        if self._opened:
            assert self._info is not None
            return self._info

        if self.kind is SourceKind.FILE and not Path(self.uri).exists():
            raise FileNotFoundError(
                f"No such video file: {self.uri}. For a camera, pass a webcam "
                f"index (e.g. 0) or an rtsp:// / http:// URL."
            )

        cap = self._open_capture()
        if cap is None:
            raise RuntimeError(f"Could not open video source: {self.uri}")

        self._cap = cap
        self._info = self._read_metadata(cap)
        self._opened = True
        log.info("source %s: %s", self.uri, self._info.describe())

        if self.is_live:
            self._thread = threading.Thread(
                target=self._decode_loop, name="sentinel-decoder", daemon=True
            )
            self._thread.start()
        return self._info

    def close(self) -> None:
        """Stop the decoder and release the capture. Idempotent."""
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        with self._frame_ready:
            self._frame_ready.notify_all()
        if self._thread is not None:
            # The decoder may be inside a blocking read; its own timeouts cap
            # how long that lasts, and it is a daemon thread regardless.
            self._thread.join(timeout=self.options.read_timeout_s + 2.0)
            self._thread = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def __enter__(self) -> "VideoSource":
        self.open()
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def __iter__(self) -> Iterator[Tuple[int, np.ndarray]]:
        return self.frames()

    # ── reading ─────────────────────────────────────────────────────────
    def frames(self) -> Iterator[Tuple[int, np.ndarray]]:
        """Yield ``(frame_idx, frame)`` until the source ends."""
        self.open()
        while True:
            item = self.read()
            if item is None:
                return
            yield item

    def read(self) -> Optional[Tuple[int, np.ndarray]]:
        """Return the next ``(frame_idx, frame)``, or ``None`` at end of stream.

        File: the next frame, always. Live: the newest frame available,
        blocking until one arrives, until the source is declared dead, or
        until the stall timeout expires.
        """
        self.open()
        if self._closed:
            return None
        return self._read_live() if self.is_live else self._read_file()

    @property
    def end_reason(self) -> Optional[str]:
        """Why the stream ended — useful in the run summary."""
        return self._end_reason

    # ── file path: unchanged, synchronous, every frame ──────────────────
    def _read_file(self) -> Optional[Tuple[int, np.ndarray]]:
        assert self._cap is not None
        ok, frame = self._cap.read()
        if not ok:
            self._end_reason = self._end_reason or "end of file"
            return None
        idx = self._decode_idx
        self._decode_idx += 1
        self.stats.frames_read += 1
        return idx, frame

    # ── live path: newest frame wins ────────────────────────────────────
    def _read_live(self) -> Optional[Tuple[int, np.ndarray]]:
        deadline = time.monotonic() + self.options.stall_timeout_s
        with self._frame_ready:
            while self._pending is None and not self._ended and not self._stop.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._end_reason = (
                        f"no frame for {self.options.stall_timeout_s:.0f}s "
                        f"— source presumed dead"
                    )
                    log.error("source %s: %s", self.uri, self._end_reason)
                    return None
                self._frame_ready.wait(min(remaining, 1.0))

            if self._pending is not None:
                idx, frame = self._pending
                self._pending = None
                self.stats.frames_read += 1
                return idx, frame

        return None  # decoder ended or we were closed

    def _publish(self, frame: np.ndarray) -> None:
        """Hand a freshly decoded frame to the consumer, replacing any frame
        it has not picked up yet. The replacement is the frame-dropping
        policy: being one frame behind is fine, being N behind is not."""
        with self._frame_ready:
            if self._pending is not None:
                self.stats.frames_dropped += 1
            self._pending = (self._decode_idx, frame)
            self._decode_idx += 1
            self._frame_ready.notify()

    def _decode_loop(self) -> None:
        """Decode at wire speed, reconnecting with backoff when the feed drops.

        Runs in its own thread so the camera is never throttled by how long
        inference takes; the one-slot buffer in :meth:`_publish` is where the
        two speeds are reconciled.
        """
        attempt = 0
        while not self._stop.is_set():
            cap = self._cap
            if cap is None or not cap.isOpened():
                attempt += 1
                if attempt > self.options.retry.max_attempts:
                    self._finish(f"gave up after {attempt - 1} reconnect attempts")
                    return
                delay = self.options.retry.delay_for(attempt)
                log.warning("source %s: reconnecting in %.1fs (attempt %d/%d)",
                            self.uri, delay, attempt, self.options.retry.max_attempts)
                if self._stop.wait(delay):
                    return
                cap = self._open_capture()
                if cap is None:
                    self.stats.failed_attempts += 1
                    log.warning("source %s: reconnect attempt %d failed",
                                self.uri, attempt)
                    continue
                self._cap = cap
                self.stats.reconnects += 1
                log.info("source %s: reconnected", self.uri)

            ok, frame = cap.read()
            if not ok:
                log.warning("source %s: read failed — dropping connection", self.uri)
                cap.release()
                if self._cap is cap:
                    self._cap = None
                continue

            # A frame got through, so whatever outage we were in is over and
            # the retry budget is restored. Without this a camera that blips
            # once an hour would eventually exhaust max_attempts.
            attempt = 0
            self._publish(frame)

        self._finish("stopped")

    def _finish(self, reason: str) -> None:
        with self._frame_ready:
            self._ended = True
            self._end_reason = self._end_reason or reason
            self._frame_ready.notify_all()
        if reason != "stopped":
            log.error("source %s ended: %s", self.uri, reason)

    # ── capture construction ────────────────────────────────────────────
    def _open_capture(self) -> Optional[cv2.VideoCapture]:
        """Build a ``VideoCapture``, with network timeouts where applicable."""
        if self.kind is SourceKind.WEBCAM:
            cap = cv2.VideoCapture(int(self.uri))
        elif self.kind is SourceKind.FILE:
            cap = cv2.VideoCapture(self.uri)
        else:
            cap = self._open_network_capture()

        if cap is None or not cap.isOpened():
            if cap is not None:
                cap.release()
            return None

        if self.is_live:
            # Ask the backend to keep as little as possible: our own one-slot
            # buffer is the only queue we want, because it is the only one we
            # can drop from. Unsupported on some backends; harmless there.
            try:
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except cv2.error:  # pragma: no cover - backend dependent
                pass
        return cap

    def _open_network_capture(self) -> Optional[cv2.VideoCapture]:
        """Open an RTSP/HTTP URL with open and read timeouts.

        Two mechanisms, because which one bites depends on the OpenCV build:
        ``CAP_PROP_*_TIMEOUT_MSEC`` parameters when the FFmpeg backend honours
        them, and ``OPENCV_FFMPEG_CAPTURE_OPTIONS`` (socket timeout, RTSP over
        TCP) which FFmpeg itself reads. Either one alone leaves a case where a
        dead camera blocks indefinitely.
        """
        previous = os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS")
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = self._ffmpeg_options()
        try:
            params: List[int] = []
            for prop, seconds in (("CAP_PROP_OPEN_TIMEOUT_MSEC", self.options.open_timeout_s),
                                  ("CAP_PROP_READ_TIMEOUT_MSEC", self.options.read_timeout_s)):
                prop_id = getattr(cv2, prop, None)
                if prop_id is not None:
                    params += [prop_id, int(seconds * 1000)]
            try:
                return cv2.VideoCapture(self.uri, cv2.CAP_FFMPEG, params)
            except (cv2.error, TypeError, AttributeError):
                # Older OpenCV without the params overload / timeout props.
                return cv2.VideoCapture(self.uri, cv2.CAP_FFMPEG)
        finally:
            if previous is None:
                os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
            else:
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = previous

    def _ffmpeg_options(self) -> str:
        """FFmpeg private options, in OpenCV's ``key;value|key;value`` form."""
        micros = int(self.options.read_timeout_s * 1_000_000)
        opts = [
            # `timeout` is the modern spelling, `stimeout` the one older
            # FFmpeg builds understand; an unknown key is ignored, so send
            # both rather than guessing the build.
            f"timeout;{micros}",
            f"stimeout;{micros}",
        ]
        if self.kind is SourceKind.RTSP:
            opts.insert(0, f"rtsp_transport;{self.options.rtsp_transport}")
        return "|".join(opts)

    def _read_metadata(self, cap: cv2.VideoCapture) -> SourceInfo:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        reported = cap.get(cv2.CAP_PROP_FPS) or 0.0

        if self.is_live:
            low, high = FPS_SANE_RANGE
            if not (low <= reported <= high):
                log.warning("source %s reports %.3g fps; using %.0f instead",
                            self.uri, reported, DEFAULT_FPS)
                fps = DEFAULT_FPS
            else:
                fps = reported
            frame_count: Optional[int] = None
        else:
            # Identical to the pipeline's historical `cap.get(FPS) or 30`, so
            # file runs are unaffected by anything in this module.
            fps = reported or DEFAULT_FPS
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            frame_count = count if count > 0 else None

        if width <= 0 or height <= 0:
            raise RuntimeError(
                f"Source {self.uri} opened but reports no frame size "
                f"({width}x{height}); it is probably not a video stream."
            )

        return SourceInfo(uri=self.uri, kind=self.kind, is_live=self.is_live,
                          fps=fps, width=width, height=height,
                          frame_count=frame_count)


def open_source(source: str, options: Optional[SourceOptions] = None) -> VideoSource:
    """Open `source` and return a ready :class:`VideoSource`."""
    src = VideoSource(source, options)
    src.open()
    return src
