import ctypes
import os
import sys
from pathlib import Path


_library = None
_equal = None
_detect = None
_pose = None
_envelope = None
_vocoder = None
_native_dir = Path(__file__).resolve().parent
if sys.platform == 'win32':
    _candidate = _native_dir / 'mario_native.dll'
elif sys.platform == 'darwin':
    _candidate = _native_dir / 'libmario_native.dylib'
else:
    _candidate = _native_dir / 'libmario_native.so'
try:
    if _candidate.is_file():
        _library = ctypes.CDLL(os.fspath(_candidate))
        _equal = _library.mario_bytes_equal
        _equal.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t)
        _equal.restype = ctypes.c_int
        _detect = _library.mario_detect_red
        _detect.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t,
                            ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float),
                            ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float))
        _detect.restype = ctypes.c_int
        _pose = _library.mario_detect_pose
        _pose.argtypes = _detect.argtypes
        _pose.restype = ctypes.c_int
        _envelope = _library.mario_pcm_envelope
        _envelope.argtypes = (ctypes.POINTER(ctypes.c_short), ctypes.c_size_t,
                              ctypes.POINTER(ctypes.c_float), ctypes.c_size_t)
        _envelope.restype = ctypes.c_size_t
        _vocoder = _library.mario_vocoder_apply
        _vocoder.argtypes = (ctypes.POINTER(ctypes.c_short), ctypes.POINTER(ctypes.c_float),
                             ctypes.POINTER(ctypes.c_short), ctypes.c_size_t, ctypes.c_size_t)
        _vocoder.restype = ctypes.c_size_t
except (OSError, AttributeError):
    _library = None
    _equal = None
    _detect = None
    _pose = None
    _envelope = None
    _vocoder = None


def bytes_equal(left, right):
    if _equal is None:
        return left == right
    left_view = memoryview(left).cast('B')
    right_view = memoryview(right).cast('B')
    if len(left_view) != len(right_view):
        return False
    if not left_view:
        return True
    left_buffer = (ctypes.c_ubyte * len(left_view)).from_buffer_copy(left_view)
    right_buffer = (ctypes.c_ubyte * len(right_view)).from_buffer_copy(right_view)
    return bool(_equal(left_buffer, right_buffer, len(left_view)))


def available():
    return _equal is not None


def detect_red(rgb, width, height):
    if _detect is None:
        return None
    view = memoryview(rgb).cast('B')
    expected = int(width) * int(height) * 3
    if len(view) != expected:
        return None
    buffer = (ctypes.c_ubyte * len(view)).from_buffer_copy(view)
    values = [ctypes.c_float() for _ in range(4)]
    if not _detect(buffer, width, height, *[ctypes.byref(value) for value in values]):
        return None
    return tuple(value.value for value in values)


def detect_pose(rgb, width, height):
    if _pose is None:
        return None
    view = memoryview(rgb).cast('B')
    if len(view) != int(width) * int(height) * 3:
        return None
    buffer = (ctypes.c_ubyte * len(view)).from_buffer_copy(view)
    values = [ctypes.c_float() for _ in range(4)]
    if not _pose(buffer, width, height, *[ctypes.byref(value) for value in values]):
        return None
    return tuple(value.value for value in values)


def pcm_envelope(raw_pcm, bins=128):
    if len(raw_pcm) < 2:
        return []
    count = len(raw_pcm) // 2
    if _envelope is None:
        values = [int.from_bytes(raw_pcm[index:index + 2], 'little', signed=True) for index in range(0, count * 2, 2)]
        return [sum(abs(value) for value in values[(bin * count) // bins:max((bin + 1) * count // bins, (bin * count) // bins + 1)]) / 32768.0
                for bin in range(bins)]
    samples = (ctypes.c_short * count).from_buffer_copy(raw_pcm[:count * 2])
    output = (ctypes.c_float * bins)()
    size = _envelope(samples, count, output, bins)
    return [float(output[index]) for index in range(size)]


def vocoder_apply(raw_pcm, carrier, channels):
    count = len(raw_pcm) // 2
    if count == 0 or not carrier:
        return b''
    frames = count // max(1, int(channels))
    if _vocoder is None:
        import math
        values = [int.from_bytes(raw_pcm[index:index + 2], 'little', signed=True)
                  for index in range(0, frames * int(channels) * 2, 2)]
        output = [0] * len(values)
        envelope = 0.0
        for frame in range(frames):
            modulator = sum(abs(values[frame * channels + channel]) for channel in range(channels)) / (channels * 32768.0)
            envelope += (modulator - envelope) * (0.035 if modulator > envelope else 0.008)
            value = max(-1.0, min(1.0, carrier[frame] * envelope * 1.25))
            rendered = int(value * 32767)
            for channel in range(channels):
                output[frame * channels + channel] = rendered
        return b''.join(int(value).to_bytes(2, 'little', signed=True) for value in output)
    voice = (ctypes.c_short * (frames * channels)).from_buffer_copy(raw_pcm[:frames * channels * 2])
    carrier_buffer = (ctypes.c_float * frames)(*carrier[:frames])
    output = (ctypes.c_short * (frames * channels))()
    _vocoder(voice, carrier_buffer, output, frames, channels)
    return bytes(output)
