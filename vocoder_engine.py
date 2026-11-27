import math
import struct
import wave
import threading
import time
from pathlib import Path
from optilib.native_accel import vocoder_apply


_STATE_LOCK = threading.Lock()
_MELODY_STATE = {}
_SILENCE_PAUSE_SECONDS = 0.5


def _read_vlq(data, offset):
    value = 0
    while offset < len(data):
        byte = data[offset]
        offset += 1
        value = (value << 7) | (byte & 0x7f)
        if not byte & 0x80:
            break
    return value, offset


def _midi_events(path):
    data = Path(path).read_bytes()
    if data[:4] != b'MThd':
        raise ValueError('Invalid MIDI header')
    header_length = struct.unpack_from('>I', data, 4)[0]
    _, tracks, division = struct.unpack_from('>HHH', data, 8)
    offset = 8 + header_length
    merged = []
    tempo_events = [(0, 500000)]
    for _ in range(tracks):
        if data[offset:offset + 4] != b'MTrk':
            raise ValueError('Invalid MIDI track')
        length = struct.unpack_from('>I', data, offset + 4)[0]
        track = data[offset + 8:offset + 8 + length]
        offset += 8 + length
        cursor = 0
        tick = 0
        running = None
        tempo = 500000
        notes = {}
        while cursor < len(track):
            delta, cursor = _read_vlq(track, cursor)
            tick += delta
            if cursor >= len(track):
                break
            status = track[cursor]
            if status & 0x80:
                cursor += 1
                running = status
            elif running is not None:
                status = running
            else:
                break
            if status == 0xff:
                if cursor >= len(track):
                    break
                meta = track[cursor]
                cursor += 1
                size, cursor = _read_vlq(track, cursor)
                payload = track[cursor:cursor + size]
                cursor += size
                if meta == 0x51 and len(payload) == 3:
                    tempo = int.from_bytes(payload, 'big')
                    tempo_events.append((tick, tempo))
                if meta == 0x2f:
                    break
                continue
            if status in (0xf0, 0xf7):
                size, cursor = _read_vlq(track, cursor)
                cursor += size
                continue
            kind = status & 0xf0
            needed = 1 if kind in (0xc0, 0xd0) else 2
            if cursor + needed > len(track):
                break
            first = track[cursor]
            second = track[cursor + 1] if needed == 2 else 0
            cursor += needed
            if kind == 0x90 and second:
                notes[(status & 0x0f, first)] = (tick, second, tempo)
            elif kind in (0x80, 0x90):
                start = notes.pop((status & 0x0f, first), None)
                if start is not None:
                    merged.append((start[0], tick, first, start[1]))
    if not merged:
        return [], max(1, division), 500000
    tempo_events.sort(key=lambda event: event[0])
    compact_tempo_events = []
    for event in tempo_events:
        if compact_tempo_events and compact_tempo_events[-1][0] == event[0]:
            compact_tempo_events[-1] = event
        else:
            compact_tempo_events.append(event)

    def tick_to_seconds(target_tick):
        elapsed = 0.0
        previous_tick = 0
        current_tempo = 500000
        for change_tick, next_tempo in compact_tempo_events:
            if change_tick >= target_tick:
                break
            elapsed += (change_tick - previous_tick) * current_tempo / division / 1_000_000.0
            previous_tick = change_tick
            current_tempo = next_tempo
        elapsed += (target_tick - previous_tick) * current_tempo / division / 1_000_000.0
        return elapsed

    timed = [
        (tick_to_seconds(start), tick_to_seconds(end), note, velocity)
        for start, end, note, velocity in merged
    ]
    return timed, max(1, division), compact_tempo_events[-1][1]


def _carrier(path, count, rate, start_time=0.0):
    notes, division, tempo = _midi_events(path)
    if not notes:
        return [math.sin(2 * math.pi * 220 * index / rate) for index in range(count)]
    events = []
    for start, end, note, velocity in notes:
        end = max(start + 0.01, end)
        events.append((start, end, note, velocity / 127.0))
    length = max(event[1] for event in events)
    output = []
    for index in range(count):
        point = (start_time + index / rate) % max(length, 0.01)
        active = [event for event in events if event[0] <= point < event[1]]
        if not active:
            output.append(0.0)
            continue
        value = 0.0
        for start, end, note, velocity in active:
            frequency = 440.0 * (2.0 ** ((note - 69) / 12.0))
            for harmonic in range(1, 6):
                value += math.sin(2.0 * math.pi * frequency * harmonic * point) * velocity / harmonic
        output.append(max(-1.0, min(1.0, value / max(1.0, len(active)))) )
    return output


def apply(wav_bytes, midi_path, advance=True):
    with wave.open(__import__('io').BytesIO(wav_bytes), 'rb') as source:
        channels = source.getnchannels()
        width = source.getsampwidth()
        rate = source.getframerate()
        frames = source.readframes(source.getnframes())
    if width != 2 or rate <= 0:
        return wav_bytes
    sample_count = len(frames) // 2 // max(1, channels)
    midi_key = str(Path(midi_path).resolve())
    try:
        midi_signature = (Path(midi_path).stat().st_mtime_ns, Path(midi_path).stat().st_size)
    except OSError:
        midi_signature = None
    with _STATE_LOCK:
        state = _MELODY_STATE.get(midi_key)
        if state is None or state.get('signature') != midi_signature:
            state = {
                'signature': midi_signature,
                'position': 0.0,
                'last_activity': 0.0,
                'paused': True,
            }
            _MELODY_STATE[midi_key] = state
        start_position = float(state['position'])
        now = time.monotonic()
        if state['last_activity'] and now - state['last_activity'] >= _SILENCE_PAUSE_SECONDS:
            state['paused'] = True
        else:
            state['paused'] = False
    carrier = _carrier(midi_path, sample_count, rate, start_position)
    try:
        import numpy as np
        from scipy.signal import butter, sosfilt
        values = np.frombuffer(frames, dtype='<i2').astype(np.float32) / 32768.0
        values = values.reshape((-1, channels))
        modulator = values.mean(axis=1)
        carrier_values = np.asarray(carrier, dtype=np.float32)
        carrier_peak = float(np.max(np.abs(carrier_values))) if carrier_values.size else 0.0
        if carrier_peak:
            carrier_values = carrier_values / carrier_peak * 0.65
        rng = np.random.default_rng(314159)
        noise = rng.standard_normal(len(modulator)).astype(np.float32) * 0.35
        result = np.zeros_like(modulator)
        bands = np.geomspace(120.0, min(7200.0, rate / 2 - 300.0), 17)
        envelope_filter = butter(2, min(55.0, rate / 2 - 30.0), btype='lowpass', fs=rate, output='sos')
        for index in range(16):
            low = float(bands[index])
            high = float(bands[index + 1])
            analysis_filter = butter(3, (low, high), btype='bandpass', fs=rate, output='sos')
            voice_band = sosfilt(analysis_filter, modulator)
            envelope = sosfilt(envelope_filter, np.abs(voice_band))
            carrier_band = sosfilt(analysis_filter, carrier_values)
            result += carrier_band * envelope * 5.0
            if high >= 2200.0:
                noise_band = sosfilt(analysis_filter, noise)
                result += noise_band * envelope * 2.4
        peak = float(np.max(np.abs(result))) if result.size else 0.0
        if peak > 0.68:
            result *= 0.68 / peak
        result = np.clip(result, -0.68, 0.68)
        rendered_values = np.repeat((result * 32767).astype('<i2')[:, None], channels, axis=1)
        rendered = rendered_values.tobytes()
    except Exception as exc:
        print(f'MarioAssistant vocoder filterbank fallback: {type(exc).__name__}: {exc}', flush=True)
        rendered = vocoder_apply(frames, carrier, channels)
    if advance:
        with _STATE_LOCK:
            state = _MELODY_STATE.get(midi_key)
            if state is not None and state.get('signature') == midi_signature:
                state['position'] = start_position + sample_count / rate
                state['last_activity'] = time.monotonic()
                state['paused'] = False
    return _wav_bytes(rendered, channels, rate)


def _wav_bytes(frames, channels, rate):
    import io
    output = io.BytesIO()
    with wave.open(output, 'wb') as target:
        target.setnchannels(channels)
        target.setsampwidth(2)
        target.setframerate(rate)
        target.writeframes(frames)
    return output.getvalue()
