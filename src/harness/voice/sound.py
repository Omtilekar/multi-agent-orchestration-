"""The microphone and the speakers of the PC, through the sound functions that every Windows has.

What the microphone hears is only in memory: nothing here writes a file.
"""

from __future__ import annotations

import sys
from array import array
from collections.abc import Iterator
from threading import Event

from harness.voice.errors import VoiceError

RATE = 16_000
"""Samples per second that the speech models want."""
BLOCK_S = 0.1


if sys.platform == "win32":
    import ctypes
    import time
    from contextlib import suppress
    from ctypes import wintypes

    _ANY_DEVICE = 0xFFFFFFFF  # WAVE_MAPPER: the one that is chosen in the Windows settings
    _DONE = 1
    _BLOCKS = 10
    _LOOK_S = 0.02
    _SILENT_S = 5
    """Without any block for this long, the device is gone."""

    class _Format(ctypes.Structure):
        _pack_ = 1
        _fields_ = (
            ("tag", wintypes.WORD),
            ("channels", wintypes.WORD),
            ("samples_per_s", wintypes.DWORD),
            ("bytes_per_s", wintypes.DWORD),
            ("bytes_per_sample", wintypes.WORD),
            ("bits", wintypes.WORD),
            ("extra", wintypes.WORD),
        )

    class _Header(ctypes.Structure):
        _fields_ = (
            ("data", ctypes.c_void_p),
            ("size", wintypes.DWORD),
            ("recorded", wintypes.DWORD),
            ("user", ctypes.c_size_t),
            ("flags", wintypes.DWORD),
            ("loops", wintypes.DWORD),
            ("next", ctypes.c_void_p),
            ("reserved", ctypes.c_size_t),
        )

    _winmm = ctypes.WinDLL("winmm")
    for _way in ("waveIn", "waveOut"):
        _open = getattr(_winmm, f"{_way}Open")
        _open.argtypes = (
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.UINT,
            ctypes.POINTER(_Format),
            ctypes.c_size_t,
            ctypes.c_size_t,
            wintypes.DWORD,
        )
        for _name in ("PrepareHeader", "UnprepareHeader"):
            getattr(_winmm, _way + _name).argtypes = (
                ctypes.c_void_p,
                ctypes.POINTER(_Header),
                wintypes.UINT,
            )
        for _name in ("Reset", "Close"):
            getattr(_winmm, _way + _name).argtypes = (ctypes.c_void_p,)
    for _name in ("waveInAddBuffer", "waveOutWrite"):
        getattr(_winmm, _name).argtypes = (
            ctypes.c_void_p,
            ctypes.POINTER(_Header),
            wintypes.UINT,
        )
    _winmm.waveInStart.argtypes = (ctypes.c_void_p,)

    def has_sound() -> bool:
        return True

    def _opened(way: str, rate: int, problem: str) -> ctypes.c_void_p:
        form = _Format(1, 1, rate, rate * 2, 2, 16, 0)
        handle = ctypes.c_void_p()
        code = getattr(_winmm, f"{way}Open")(
            ctypes.byref(handle), _ANY_DEVICE, ctypes.byref(form), 0, 0, 0
        )
        if code:
            raise VoiceError(f"{problem} (Windows error {code})")
        return handle

    class _Block:
        def __init__(self, way: str, handle: ctypes.c_void_p, data: bytes | int) -> None:
            self._way, self._handle = way, handle
            self.memory = ctypes.create_string_buffer(data, data if isinstance(data, int) else None)
            self.header = _Header(ctypes.addressof(self.memory), ctypes.sizeof(self.memory))
            self.call("PrepareHeader")

        def call(self, name: str) -> int:
            function = getattr(_winmm, self._way + name)
            return int(
                function(self._handle, ctypes.byref(self.header), ctypes.sizeof(self.header))
            )

        @property
        def done(self) -> bool:
            return bool(self.header.flags & _DONE)

    def microphone() -> Iterator[array[float]]:
        """Blocks of sound, from now until the caller closes the generator. Windows shows its microphone sign meanwhile."""
        handle = _opened(
            "waveIn",
            RATE,
            "The microphone does not answer. Connect one, and in the Windows settings under Privacy and security,"
            " Microphone, let desktop apps use it",
        )
        blocks: list[_Block] = []
        try:
            for _ in range(_BLOCKS):
                blocks.append(_Block("waveIn", handle, int(RATE * BLOCK_S) * 2))
                blocks[-1].call("AddBuffer")
            if code := _winmm.waveInStart(handle):
                raise VoiceError(f"The microphone did not start (Windows error {code})")
            number = 0
            while True:
                block = blocks[number % _BLOCKS]
                deadline = time.monotonic() + _SILENT_S
                while not block.done:
                    if time.monotonic() > deadline:
                        raise VoiceError("The microphone stopped. Is it still connected?")
                    time.sleep(_LOOK_S)
                heard = to_floats(block.memory.raw[: block.header.recorded])
                block.header.flags &= ~_DONE
                if block.call("AddBuffer"):
                    raise VoiceError("The microphone stopped. Is it still connected?")
                number += 1
                yield heard
        finally:
            _winmm.waveInReset(handle)  # hands all blocks back
            for block in blocks:
                block.call("UnprepareHeader")
            _winmm.waveInClose(handle)
            for block in blocks:  # what was said does not stay in memory longer than needed
                ctypes.memset(block.memory, 0, ctypes.sizeof(block.memory))

    def play(samples: array[float], rate: int, stop: Event) -> None:
        """Returns when all of it was heard, or soon after `stop` is set."""
        if not samples or stop.is_set():
            return
        handle = _opened(
            "waveOut", rate, "The speakers do not answer. Is a sound output connected?"
        )
        block = None
        try:
            block = _Block("waveOut", handle, to_bytes(samples))
            if code := block.call("Write"):
                raise VoiceError(f"The speakers did not start (Windows error {code})")
            deadline = time.monotonic() + len(samples) / rate + _SILENT_S
            while not block.done and not stop.is_set() and time.monotonic() < deadline:
                time.sleep(_LOOK_S)
        finally:
            _winmm.waveOutReset(handle)
            if block:
                block.call("UnprepareHeader")
            with suppress(OSError):
                _winmm.waveOutClose(handle)

else:

    def has_sound() -> bool:
        return False

    def microphone() -> Iterator[array[float]]:
        raise VoiceError("Listening works on Windows only")

    def play(samples: array[float], rate: int, stop: Event) -> None:
        raise VoiceError("Speaking works on Windows only")


def to_floats(data: bytes) -> array[float]:
    """From the 16-bit numbers of the sound card to -1 ... 1."""
    numbers = array("h")
    numbers.frombytes(data[: len(data) // 2 * 2])
    return array("f", (number / 32768 for number in numbers))


def to_bytes(samples: array[float]) -> bytes:
    limited = (max(-1.0, min(1.0, sample)) for sample in samples)
    return array("h", (int(sample * 32767) for sample in limited)).tobytes()
