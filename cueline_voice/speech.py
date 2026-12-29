"""One text at a time on the graphics card, with a short queue and clean recovery."""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from cueline_voice.voices import Voice

MAX_WAITING = 3
IDLE_SECONDS = 300
log = logging.getLogger(__name__)


class BusyError(Exception):
    """Every place in the queue is taken."""


class SpeechError(Exception):
    """Speech failed. The message is safe to show: no paths and no text."""


@dataclass(frozen=True, slots=True)
class SpeechRequest:
    """Checked input: every setting has a value."""

    voice: Voice
    language: str
    pieces: tuple[tuple[str, float], ...]  # text, and seconds of pause after it
    file_format: str
    speed: float
    cfg: float
    steps: int
    seed: int


class Engine(Protocol):
    """What the queue needs from a speech engine."""

    @property
    def loaded(self) -> bool: ...
    def speak(self, request: SpeechRequest) -> bytes: ...
    def unload(self) -> None: ...


class Speaker:
    """The queue in front of one engine."""

    def __init__(self, make_engine: Callable[[], Engine]) -> None:
        self._make_engine = make_engine
        self._engine: Engine | None = None
        self._last_use = 0.0
        self._places = threading.BoundedSemaphore(1 + MAX_WAITING)
        self._gpu = threading.Lock()

    @property
    def loaded(self) -> bool:
        """Tell whether the model is on the graphics card."""
        engine = self._engine  # read once: another thread may unload it at any moment
        return engine is not None and engine.loaded

    def speak(self, request: SpeechRequest, client_left: Callable[[], bool]) -> bytes | None:
        """Return the finished file, or None when the client left while waiting."""
        if not self._places.acquire(blocking=False):
            raise BusyError
        try:
            while not self._gpu.acquire(timeout=0.5):
                if client_left():
                    return None
            try:
                return None if client_left() else self._speak(request)
            finally:
                self._last_use = time.monotonic()
                self._gpu.release()
        finally:
            self._places.release()

    def unload_if_idle(self) -> None:
        """Free the graphics card after IDLE_SECONDS without work."""
        if (
            self.loaded
            and time.monotonic() - self._last_use > IDLE_SECONDS
            and self._gpu.acquire(blocking=False)
        ):
            try:
                self._unload()
            finally:
                self._gpu.release()

    def _speak(self, request: SpeechRequest) -> bytes:
        try:
            if self._engine is None:
                self._engine = self._make_engine()
            return self._engine.speak(request)
        except MemoryError:
            message = "Not enough video memory. Close other programs that use the GPU."
        except Exception as error:  # noqa: BLE001 - its message could hold a path or the text
            log.error("speech failed: %s", type(error).__name__)
            message = "The speech engine failed. Try again; if it fails again, run bootstrap.ps1."
        # Outside except the error no longer holds tensors, so unloading really frees the memory.
        self._unload()
        raise SpeechError(message)

    def _unload(self) -> None:
        engine, self._engine = self._engine, None
        try:
            if engine:
                engine.unload()
        except Exception as error:  # noqa: BLE001 - the next request starts with a new engine
            log.error("unload failed: %s", type(error).__name__)
