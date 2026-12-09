import io
import wave

import numpy as np


class AudioBuffer:
    def __init__(self, samples, frame_rate):
        values = np.asarray(samples, dtype=np.int16)
        if values.ndim == 1:
            values = values.reshape(-1, 1)
        if values.shape[1] == 1:
            values = np.repeat(values, 2, axis=1)
        self.samples = values
        self.frame_rate = int(frame_rate)

    @classmethod
    def silent(cls, duration=0, frame_rate=16000):
        frames = max(0, round(float(duration) * frame_rate / 1000))
        return cls(np.zeros((frames, 2), dtype=np.int16), frame_rate)

    @classmethod
    def from_file(cls, source, format='wav'):
        del format
        with wave.open(source, 'rb') as stream:
            channels = stream.getnchannels()
            frames = stream.readframes(stream.getnframes())
            samples = np.frombuffer(frames, dtype='<i2').copy()
            samples = samples.reshape(-1, channels)
            return cls(samples, stream.getframerate())

    def __len__(self):
        return round(len(self.samples) * 1000 / self.frame_rate)

    def export(self, destination, format='wav'):
        if format != 'wav':
            raise ValueError('AudioBuffer only exports WAV data')
        stream = destination if hasattr(destination, 'write') else open(destination, 'wb')
        try:
            with wave.open(stream, 'wb') as output:
                output.setnchannels(2)
                output.setsampwidth(2)
                output.setframerate(self.frame_rate)
                output.writeframes(self.samples.astype('<i2', copy=False).tobytes())
        finally:
            if stream is not destination:
                stream.close()

    def set_frame_rate(self, frame_rate):
        frame_rate = int(frame_rate)
        if frame_rate == self.frame_rate or not len(self.samples):
            return AudioBuffer(self.samples.copy(), frame_rate)
        target_length = max(1, round(len(self.samples) * frame_rate / self.frame_rate))
        source_positions = np.linspace(0, len(self.samples) - 1, target_length)
        indices = source_positions.astype(np.int64)
        return AudioBuffer(self.samples[indices], frame_rate)

    def overlay(self, other):
        length = max(len(self.samples), len(other.samples))
        mixed = np.zeros((length, 2), dtype=np.int32)
        mixed[:len(self.samples)] += self.samples
        mixed[:len(other.samples)] += other.samples
        return AudioBuffer(np.clip(mixed, -32768, 32767), self.frame_rate)

    def append(self, other, crossfade=0):
        overlap = min(round(crossfade * self.frame_rate / 1000), len(self.samples), len(other.samples))
        if overlap <= 0:
            return AudioBuffer(np.concatenate((self.samples, other.samples)), self.frame_rate)
        blend = np.linspace(1.0, 0.0, overlap, endpoint=False)[:, None]
        cross = self.samples[-overlap:] * blend + other.samples[:overlap] * (1.0 - blend)
        combined = np.concatenate((self.samples[:-overlap], cross.astype(np.int16), other.samples[overlap:]))
        return AudioBuffer(combined, self.frame_rate)

    def __add__(self, other):
        return self.append(other)


def normalize_audio(audio):
    if not len(audio.samples):
        return audio
    peak = int(np.max(np.abs(audio.samples)))
    if peak <= 0:
        return audio
    scale = min(32767 / peak, 1.0)
    return AudioBuffer(np.clip(audio.samples.astype(np.float32) * scale, -32768, 32767), audio.frame_rate)
