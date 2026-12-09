import json
import math
import mmap
import os
import queue
import re
import shutil
import sys
import subprocess
import struct
import threading
import tempfile
import time
from collections import deque
from pathlib import Path
import urllib.request

from pygame._sdl2 import AUDIO_S16, AudioDevice, get_audio_device_names


SAMPLE_RATE = 16000
MAX_RECORDING_BYTES = SAMPLE_RATE * 2 * 30
WAKE_PHRASES = (
    "hey mario head", "hey mario had", "hey mario hat",
    "hey marie head", "hey marie had", "hey marie hat",
    "hey mariobritish head", "hey mariobritish had", "hey mariobritish hat",
)
try:
    VOSK_THREADS = max(1, min(8, int(os.environ.get(
        "MARIOASSISTANT_VOSK_THREADS",
        str(min(4, os.cpu_count() or 1)),
    ))))
except ValueError:
    VOSK_THREADS = max(1, min(4, os.cpu_count() or 1))
os.environ.setdefault("OMP_NUM_THREADS", str(VOSK_THREADS))
os.environ.setdefault("OPENBLAS_NUM_THREADS", str(VOSK_THREADS))
os.environ.setdefault("MKL_NUM_THREADS", str(VOSK_THREADS))


def create_beep_sound(pygame):
    from array import array
    import math

    samples = array(
        "h",
        (
            int(32767 * 0.5 * math.sin(2 * math.pi * 1000 * index / 44100))
            for index in range(11025)
            for _ in range(2)
        ),
    )
    return pygame.mixer.Sound(buffer=samples.tobytes())


class MicrophoneCapture:
    def __init__(self, finish_sensitivity=5):
        try:
            self.finish_sensitivity = max(0, min(10, int(finish_sensitivity)))
        except (TypeError, ValueError):
            self.finish_sensitivity = 5
        self.speech_threshold = (
            450 if self.finish_sensitivity == 0
            else 150 + (self.finish_sensitivity - 1) * 75
        )
        devices = get_audio_device_names(iscapture=True)
        if not devices:
            raise RuntimeError("No microphone input device is available")
        self.samples = bytearray()
        self.lock = threading.Lock()
        self.accepting = True
        self.started_at = time.monotonic()
        self.last_voice_at = self.started_at
        self.speech_started = False
        self.device = AudioDevice(
            devicename=devices[0],
            iscapture=True,
            frequency=SAMPLE_RATE,
            audioformat=AUDIO_S16,
            numchannels=1,
            chunksize=1600,
            allowed_changes=0,
            callback=self._capture,
        )
        self.device.pause(0)

    def _capture(self, device, audio):
        if not self.accepting:
            return
        chunk = bytes(audio)
        sample_count = len(chunk) // 2
        if sample_count:
            square_sum = sum(
                sample[0] * sample[0]
                for sample in struct.iter_unpack("<h", chunk[:sample_count * 2])
            )
            if math.sqrt(square_sum / sample_count) >= self.speech_threshold:
                with self.lock:
                    self.speech_started = True
                    self.last_voice_at = time.monotonic()
        with self.lock:
            remaining = MAX_RECORDING_BYTES - len(self.samples)
            if remaining > 0:
                self.samples.extend(chunk[:remaining])

    def should_auto_stop(self, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            if len(self.samples) >= MAX_RECORDING_BYTES:
                return True
            if self.finish_sensitivity == 0:
                return now - self.started_at >= 5
            if self.speech_started:
                return now - self.last_voice_at >= 1.25
            return now - self.started_at >= 10

    def stop(self):
        self.accepting = False
        self.device.pause(1)
        self.device.close()
        with self.lock:
            return bytes(self.samples)


class SpeechTranscriber:
    def __init__(self, assets_dir, preferences):
        configured = os.environ.get("MARIOASSISTANT_VOSK_MODEL")
        self.assets_dir = assets_dir
        self.preferences = preferences
        self.model_paths = {
            "vosk_quick": Path(configured).expanduser() if configured else assets_dir / "vosk",
            "vosk_smart": assets_dir / "vosksmart",
        }
        self.models = {}
        self.model_locks = {
            "vosk_quick": threading.Lock(),
            "vosk_smart": threading.Lock(),
        }
        self.last_engine = None
        self.google_checked_at = 0.0
        self.google_is_online = False
        self.gpu_enabled = False

    def initialize_gpu(self):
        if not self.preferences.get("speech_enable_vosk", True):
            return False
        nvidia_smi = shutil.which("nvidia-smi")
        if nvidia_smi is None:
            return False
        try:
            device_check = subprocess.run(
                [nvidia_smi, "-L"],
                capture_output=True,
                text=True,
                timeout=2,
                check=True,
            )
        except Exception:
            return False
        if "GPU 0:" not in device_check.stdout:
            return False
        try:
            import vosk
        except Exception as exc:
            print(
                f"MarioAssistant voice: NVIDIA GPU found, but Vosk could not load: {exc}",
                file=sys.stderr,
                flush=True,
            )
            return False
        library_path = re.search(r"for '([^']+)'", repr(vosk._c))
        cuda_backend = False
        if library_path is not None:
            path = Path(library_path.group(1))
            if sys.platform.startswith("linux") and shutil.which("ldd"):
                try:
                    dependencies = subprocess.run(
                        ["ldd", str(path)],
                        capture_output=True,
                        text=True,
                        timeout=3,
                        check=False,
                    ).stdout.lower()
                    cuda_backend = any(
                        name in dependencies
                        for name in ("libcudart", "libcublas", "libkaldi-cudamatrix")
                    )
                except Exception:
                    cuda_backend = False
            elif sys.platform == "win32":
                try:
                    with path.open("rb") as library_file:
                        with mmap.mmap(library_file.fileno(), 0, access=mmap.ACCESS_READ) as library_data:
                            cuda_backend = (
                                b"cudart64_" in library_data
                                and b"cublas64_" in library_data
                            )
                except (OSError, ValueError):
                    cuda_backend = False
        if not cuda_backend or not hasattr(vosk, "GpuInit"):
            print(
                "MarioAssistant voice: NVIDIA GPU found, but the installed Vosk library has no detected CUDA backend; using CPU recognition",
                file=sys.stderr,
                flush=True,
            )
            return False
        try:
            vosk.GpuInit()
        except Exception as exc:
            print(
                f"MarioAssistant voice: Vosk GPU initialization failed; using CPU recognition: {exc}",
                file=sys.stderr,
                flush=True,
            )
            return False
        self.gpu_enabled = True
        print(
            "MarioAssistant voice: Vosk CUDA GPU acceleration enabled",
            file=sys.stderr,
            flush=True,
        )
        return True

    def _method_enabled(self, method):
        if method == "vosk_quick":
            return (
                self.preferences.get("speech_enable_vosk", True)
                and self.model_paths[method].is_dir()
            )
        if method == "vosk_smart":
            return (
                self.preferences.get("speech_enable_vosk", True)
                and self.preferences.get("speech_enable_smart_vosk", False)
                and self.model_paths[method].is_dir()
            )
        if method == "google":
            return (
                self.preferences.get("speech_enable_google", True)
                and self._google_online()
            )
        return False

    def _google_online(self):
        now = time.monotonic()
        if now - self.google_checked_at < 15:
            return self.google_is_online
        self.google_checked_at = now
        try:
            request = urllib.request.Request(
                "https://www.google.com/generate_204",
                headers={"User-Agent": "MarioAssistant"},
            )
            with urllib.request.urlopen(request, timeout=1.5) as response:
                self.google_is_online = response.status in (200, 204)
        except Exception:
            self.google_is_online = False
        return self.google_is_online

    def _transcribe_vosk(self, method, samples):
        import vosk

        if self.gpu_enabled:
            try:
                vosk.GpuThreadInit()
            except Exception as exc:
                self.gpu_enabled = False
                print(
                    f"MarioAssistant voice: Vosk GPU worker initialization failed; using CPU recognition: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
        model = self._load_vosk_model(method, vosk)
        recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE)
        chunk_size = SAMPLE_RATE * 2
        for offset in range(0, len(samples), chunk_size):
            recognizer.AcceptWaveform(samples[offset:offset + chunk_size])
        transcript = json.loads(recognizer.FinalResult()).get("text", "").strip()
        if not transcript:
            raise ValueError("Vosk did not recognize speech")
        return transcript

    def _load_vosk_model(self, method, vosk=None):
        if vosk is None:
            import vosk
        with self.model_locks[method]:
            model = self.models.get(method)
            if model is None:
                vosk.SetLogLevel(-1)
                model = vosk.Model(str(self.model_paths[method]))
                self.models[method] = model
        return model

    def _reinitialize_vosk_model(self, method, reason):
        with self.model_locks[method]:
            had_cached_model = self.models.pop(method, None) is not None
        if self.gpu_enabled:
            self.gpu_enabled = False
            print(
                "MarioAssistant voice: Vosk model error under CUDA; retrying with CPU recognition",
                file=sys.stderr,
                flush=True,
            )
        if not had_cached_model:
            return
        try:
            model = self._load_vosk_model(method)
            print(
                f"MarioAssistant voice: reinitialized {method} after {type(reason).__name__}",
                file=sys.stderr,
                flush=True,
            )
            return model
        except Exception as exc:
            print(
                f"MarioAssistant voice: {method} reinitialization failed: {type(exc).__name__}: {exc}; future requests will retry",
                file=sys.stderr,
                flush=True,
            )
            return None

    def transcribe_google(self, samples):
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        recognizer.operation_timeout = 10
        audio = sr.AudioData(samples, SAMPLE_RATE, 2)
        transcript = recognizer.recognize_google(audio, language="en-US").strip()
        if not transcript:
            raise ValueError("Google recognition returned no speech")
        return transcript

    def transcribe(self, samples, progress_callback=None):
        if not samples:
            raise ValueError("No speech was captured")
        if self.preferences.get("speech_use_one_method_only", False):
            methods = [self.preferences.get("speech_preferred_method", "google")]
        else:
            methods = self.preferences.get(
                "speech_method_order", ["vosk_quick", "google", "vosk_smart"]
            )
        last_transcript = None
        last_engine = None
        errors = []
        duration = len(samples) / max(1, SAMPLE_RATE * 2)
        estimates = {
            'vosk_quick': max(0.5, duration * 0.35 + 0.2),
            'vosk_smart': max(1.0, duration * 1.15 + 0.5),
            'google': max(2.0, duration * 0.25 + 1.5),
        }
        total_estimate = sum(estimates.get(method, 0.5) for method in methods) or 1.0
        completed_estimate = 0.0
        if progress_callback:
            progress_callback('Transcribing...', 0.0, total_estimate)
        for method in methods:
            method_estimate = estimates.get(method, 0.5)
            if progress_callback:
                progress_callback('Transcribing...', completed_estimate / total_estimate,
                                  max(0.15, total_estimate - completed_estimate))
            if method not in self.model_paths and method != "google":
                completed_estimate += method_estimate
                continue
            engine = "google" if method == "google" else method
            if not self._method_enabled(method):
                detail = "disabled, offline, or its model folder is unavailable"
                errors.append(f"{method}: {detail}")
                print(
                    f"MarioAssistant voice: {method} skipped because it is {detail}",
                    file=sys.stderr,
                    flush=True,
                )
                completed_estimate += method_estimate
                continue
            try:
                transcript = (
                    self.transcribe_google(samples)
                    if method == "google"
                    else self._transcribe_vosk(method, samples)
                )
            except Exception as exc:
                if method != "google" and str(exc) != "Vosk did not recognize speech":
                    self._reinitialize_vosk_model(method, exc)
                errors.append(f"{method}: {type(exc).__name__}: {exc}")
                print(
                    f"MarioAssistant voice: {method} failed: "
                    f"{type(exc).__name__}: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                completed_estimate += method_estimate
                if progress_callback:
                    progress_callback('Transcribing...', completed_estimate / total_estimate,
                                      max(0.15, total_estimate - completed_estimate))
                continue
            if progress_callback:
                progress_callback('Transcribing...', min(1.0, (completed_estimate + method_estimate) / total_estimate), 0.2)
            if progress_callback:
                progress_callback('Processing...', 0.0, 0.35)
            action = interpret_voice_command(transcript)
            if progress_callback:
                progress_callback('Processing...', 1.0, 0.15)
            label = {
                "vosk_quick": "Vosk (quick)",
                "vosk_smart": "Vosk (smart)",
                "google": "Google",
            }[method]
            if action is None:
                result = "did not match a supported command"
                last_transcript = transcript
                last_engine = method
            else:
                result = f"got it right: command {action!r}"
            print(
                f"MarioAssistant voice: {label} {result}; transcript: {transcript!r}",
                file=sys.stderr,
                flush=True,
            )
            if action is not None:
                self.last_engine = method
                return transcript, method, action
            completed_estimate += method_estimate
        if last_transcript is not None:
            print(
                "MarioAssistant voice: no enabled recognition method matched a command",
                file=sys.stderr,
                flush=True,
            )
            self.last_engine = last_engine
            return last_transcript, last_engine, None
        raise RuntimeError(
            "No enabled speech recognition method succeeded. " + "; ".join(errors)
        )


class WakeWordListener:
    def __init__(self, transcriber, events):
        self.transcriber = transcriber
        self.events = events
        self.stop_event = threading.Event()
        self.thread = None
        self.device = None
        self.chunks = queue.Queue(maxsize=64)
        self.failed = False
        self.reported_unavailable = False
        self.failure_count = 0
        self.retry_at = 0.0

    def start(self):
        if (self.thread is not None and self.thread.is_alive()) or time.monotonic() < self.retry_at:
            return False
        if (not self.transcriber.preferences.get("speech_enable_wake_word", True)
                or self.transcriber.preferences.get("wake_word_sensitivity", 5) <= 0):
            return False
        while True:
            try:
                self.chunks.get_nowait()
            except queue.Empty:
                break
        self.stop_event.clear()
        self.failed = False
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        return True

    def stop(self):
        self.stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2)

    def _capture(self, device, audio):
        try:
            self.chunks.put_nowait(bytes(audio))
        except queue.Full:
            try:
                self.chunks.get_nowait()
            except queue.Empty:
                pass
            try:
                self.chunks.put_nowait(bytes(audio))
            except queue.Full:
                pass

    def _matches_wake_word(self, text):
        normalized = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
        return any(phrase in normalized for phrase in WAKE_PHRASES)

    def _rms(self, chunk):
        sample_count = len(chunk) // 2
        if sample_count == 0:
            return 0.0
        square_sum = sum(
            sample[0] * sample[0]
            for sample in struct.iter_unpack("<h", chunk[:sample_count * 2])
        )
        return math.sqrt(square_sum / sample_count)

    def _is_voiced(self, chunk):
        raw_samples = struct.iter_unpack("<h", chunk[:len(chunk) // 2 * 2])
        samples = [sample[0] for index, sample in enumerate(raw_samples) if index % 4 == 0]
        if len(samples) < 100:
            return False
        mean = sum(samples) / len(samples)
        signal = [sample - mean for sample in samples]
        energy = sum(sample * sample for sample in signal)
        if energy < 1:
            return False
        best_correlation = 0.0
        for lag in range(12, 51):
            left_energy = sum(value * value for value in signal[:-lag])
            right_energy = sum(value * value for value in signal[lag:])
            if left_energy <= 0 or right_energy <= 0:
                continue
            cross = sum(
                left * right
                for left, right in zip(signal[:-lag], signal[lag:])
            )
            correlation = cross / math.sqrt(left_energy * right_energy)
            if correlation > best_correlation:
                best_correlation = correlation
        return best_correlation >= 0.20

    def _recognize_wake_segment(self, decoder, chunks):
        raw_audio = b"".join(chunks)
        if len(raw_audio) < SAMPLE_RATE // 2:
            return None
        decoder.start_utt()
        decoder.process_raw(raw_audio, False, True)
        decoder.end_utt()
        hypothesis = decoder.hyp()
        if hypothesis is None:
            return None
        transcript = hypothesis.hypstr
        return transcript if self._matches_wake_word(transcript) else None

    def _create_decoder(self, pocketsphinx, acoustic_dir, dictionary_path, language_model_path, keywords_path):
        config = pocketsphinx.Config()
        config.set_string("-hmm", str(acoustic_dir))
        config.set_string("-dict", str(dictionary_path))
        config.set_string("-lm", str(language_model_path))
        config.set_string("-logfn", os.devnull)
        decoder = pocketsphinx.Decoder(config)
        try:
            decoder.add_word("mariobritish", "M AE R IY OW")
        except Exception:
            pass
        decoder.add_kws("mario_wake", keywords_path)
        decoder.activate_search("mario_wake")
        return decoder

    def _listen(self):
        device = None
        keywords_path = None
        try:
            import speech_recognition
            from pocketsphinx import pocketsphinx

            if self.stop_event.is_set():
                return
            model_dir = Path(speech_recognition.__file__).resolve().parent / "pocketsphinx-data" / "en-US"
            acoustic_dir = model_dir / "acoustic-model"
            dictionary_path = model_dir / "pronounciation-dictionary.dict"
            language_model_path = model_dir / "language-model.lm.bin"
            if (not acoustic_dir.is_dir() or not dictionary_path.is_file()
                    or not language_model_path.is_file()):
                raise RuntimeError(f"PocketSphinx English model files are missing from {model_dir}")
            sensitivity = max(
                1,
                min(10, int(self.transcriber.preferences.get("wake_word_sensitivity", 5))),
            )
            main_threshold = 40 - sensitivity * 2
            alternate_threshold = main_threshold + 5
            rare_variant_threshold = main_threshold + 8
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as keyword_file:
                keyword_file.write(f"hey mario head /1e-{main_threshold}/\n")
                keyword_file.write(f"hey mario had /1e-{alternate_threshold}/\n")
                keyword_file.write(f"hey mario hat /1e-{alternate_threshold}/\n")
                keyword_file.write(f"hey marie head /1e-{alternate_threshold}/\n")
                keyword_file.write(f"hey marie had /1e-{rare_variant_threshold}/\n")
                keyword_file.write(f"hey marie hat /1e-{rare_variant_threshold}/\n")
                keyword_file.write(f"hey mariobritish head /1e-{alternate_threshold}/\n")
                keyword_file.write(f"hey mariobritish had /1e-{rare_variant_threshold}/\n")
                keyword_file.write(f"hey mariobritish hat /1e-{rare_variant_threshold}/\n")
                keywords_path = keyword_file.name
            decoder = self._create_decoder(
                pocketsphinx, acoustic_dir, dictionary_path,
                language_model_path, keywords_path,
            )
            devices = get_audio_device_names(iscapture=True)
            if not devices:
                raise RuntimeError("No microphone input device is available")
            if self.stop_event.is_set():
                return
            device = AudioDevice(
                devicename=devices[0],
                iscapture=True,
                frequency=SAMPLE_RATE,
                audioformat=AUDIO_S16,
                numchannels=1,
                chunksize=3200,
                allowed_changes=0,
                callback=self._capture,
            )
            self.device = device
            device.pause(0)
            self.failure_count = 0
            pre_roll = deque(maxlen=3)
            pre_roll_levels = deque(maxlen=3)
            calibration_levels = []
            calibrated = False
            in_speech = False
            quiet_chunks = 0
            speech_chunks = []
            voiced_chunks = 0
            speech_threshold = 350.0
            noise_floor = 100.0
            sensitivity = max(
                1,
                min(10, int(self.transcriber.preferences.get("wake_word_sensitivity", 5))),
            )
            cooldown_until = 0.0
            while not self.stop_event.is_set():
                try:
                    chunk = self.chunks.get(timeout=0.1)
                except queue.Empty:
                    continue
                if time.monotonic() < cooldown_until:
                    continue
                rms = self._rms(chunk)
                if not calibrated:
                    calibration_levels.append(rms)
                    if len(calibration_levels) < 5:
                        continue
                    calibration_levels.sort()
                    noise_floor = max(40.0, calibration_levels[len(calibration_levels) // 3])
                    calibrated = True
                    continue
                if not in_speech:
                    minimum_threshold = 350.0 - sensitivity * 20
                    speech_threshold = max(minimum_threshold, noise_floor * 2.2)
                    pre_roll.append(chunk)
                    pre_roll_levels.append(rms)
                    if rms < speech_threshold:
                        noise_floor = max(40.0, noise_floor * 0.98 + rms * 0.02)
                        continue
                    in_speech = True
                    quiet_chunks = 0
                    speech_chunks = list(pre_roll)
                    voiced_chunks = sum(
                        level >= speech_threshold and self._is_voiced(voiced_chunk)
                        for level, voiced_chunk in zip(pre_roll_levels, pre_roll)
                    )
                else:
                    speech_chunks.append(chunk)
                    if rms >= speech_threshold and self._is_voiced(chunk):
                        voiced_chunks += 1
                if rms < speech_threshold:
                    quiet_chunks += 1
                else:
                    quiet_chunks = 0
                if in_speech and (quiet_chunks >= 6 or len(speech_chunks) >= 15):
                    transcript = None
                    if voiced_chunks >= 1:
                        try:
                            transcript = self._recognize_wake_segment(
                                decoder, speech_chunks
                            )
                        except Exception as exc:
                            print(
                                f"MarioAssistant wake word: decoder failed on an audio segment; reinitializing: {type(exc).__name__}: {exc}",
                                file=sys.stderr,
                                flush=True,
                            )
                            decoder = self._create_decoder(
                                pocketsphinx, acoustic_dir, dictionary_path,
                                language_model_path, keywords_path,
                            )
                    if transcript:
                        self.events.put(transcript)
                        return
                    pre_roll.clear()
                    pre_roll_levels.clear()
                    in_speech = False
                    quiet_chunks = 0
                    speech_chunks = []
                    voiced_chunks = 0
                    cooldown_until = time.monotonic() + 0.75
        except Exception as exc:
            self.failed = True
            self.failure_count += 1
            self.retry_at = time.monotonic() + min(
                2 ** min(self.failure_count, 5), 60
            )
            if (isinstance(exc, ImportError) or "model files are missing" in str(exc)) and not self.reported_unavailable:
                print(
                    "MarioAssistant wake word: offline PocketSphinx is unavailable; install the pocketsphinx dependency",
                    file=sys.stderr,
                    flush=True,
                )
                self.reported_unavailable = True
                return
            print(
                f"MarioAssistant wake word: listener failed: {type(exc).__name__}: {exc}",
                file=sys.stderr,
                flush=True,
            )
        finally:
            self.device = None
            if keywords_path is not None:
                try:
                    os.unlink(keywords_path)
                except OSError:
                    pass
            if device is not None:
                try:
                    device.pause(1)
                    device.close()
                except Exception as exc:
                    print(
                        f"MarioAssistant wake word: microphone close failed: {exc}",
                        file=sys.stderr,
                        flush=True,
                    )


def interpret_voice_command(transcript):
    simon = re.fullmatch(r'\s*simon\s+says\b[\s,:]*(.*?)\s*', transcript, flags=re.IGNORECASE | re.DOTALL)
    if simon is not None:
        payload = simon.group(1).strip()
        return 'simon_says:' + payload if payload else None
    text = re.sub(r"[^a-z0-9']+", " ", transcript.lower().replace("’", "'")).strip()
    text = re.sub(r"\bdid\s+not\b", "didn't", text)
    words = set(text.split())

    def contains(phrase):
        return re.search(r"\b" + re.escape(phrase) + r"\b", text) is not None

    if re.fullmatch(r'stop(?: the)? music', text):
        return 'stop_music'
    if any(contains(phrase) for phrase in (
        "stop", "shut up", "skip", "silence", "shut your mouth", "stop it",
    )):
        return "stop"
    if contains("goodbye"):
        return "goodbye"
    if re.fullmatch(r"(?:hello|hi|howdy|hey)(?: there)?", text):
        return "hello"
    if re.fullmatch(r"eject (?:a )?cd", text):
        return "eject_cd"
    if (contains("what did you hear") or contains("what'd you hear")):
        return "what_heard"
    if (
        (
            contains("what's the time")
            or contains("what is the time")
            or contains("what time is it")
        )
    ):
        return "time_query"
    if contains("what day is it"):
        return "date_query"
    if re.fullmatch(r"(?:what's|what is) the (?:current )?weather(?: right now)?", text):
        return "weather_query"
    if re.fullmatch(r"(?:what's|what is) the (?:current )?wind(?: speed)?", text):
        return "wind_query"
    news = re.fullmatch(
        r"tell me the latest news from (.+?)(?: in (text|audio))?", text
    )
    if news is not None:
        network = news.group(1).strip()
        mode = news.group(2) or "auto"
        return f"news_query:{mode}:{network}" if network else None
    news_menu = re.fullmatch(r"show news menu for (.+)", text)
    if news_menu is not None:
        network = news_menu.group(1).strip()
        return f"news_menu:{network}" if network else None
    if any(contains(phrase) for phrase in (
        "i didn't say your name",
        "i didnt say your name",
        "i didn t say your name",
        "i didn't call you",
        "i didnt call you",
        "i didn t call you",
    )):
        return "ohsorry"
    volume_commands = (
        ("set volume to ", "set"),
        ("lower volume by ", "lower"),
        ("increase volume by ", "increase"),
    )
    for prefix, operation in volume_commands:
        if text.startswith(prefix):
            amount = parse_voice_number(text[len(prefix):])
            if amount is not None:
                return f"volume_{operation}:{amount}"
    if re.fullmatch(r"(?:what's|what is) the (?:current )?volume", text):
        return "volume_query"
    if "speak" in words or contains("say something"):
        return "speak"
    if "voice" in words and ("command" in words or "commands" in words):
        return "commands"
    if words.intersection({"quench", "clinch"}):
        if "hunger" in words and "thirst" not in words:
            return "quench_hunger"
        if "thirst" in words and "hunger" not in words:
            return "quench_thirst"
    if "move" in words or contains("out of the way") or contains("out of my way"):
        return "move"
    has_minigame = (
        "minigame" in words
        or "minigames" in words
        or ("mini" in words and "game" in words)
        or ("mini" in words and "games" in words)
    )
    if "play" in words and "random" in words and has_minigame:
        return "random_minigame"
    if re.fullmatch(r"play (?:a )?random song", text):
        return "random_song"
    cd_track = re.fullmatch(r"play(?: track)? (.+)", text)
    if cd_track is not None:
        track_number = parse_voice_number(cd_track.group(1))
        if track_number is not None and float(track_number).is_integer():
            track_number = int(track_number)
            if 1 <= track_number <= 99:
                return f"cd_track:{track_number}"
    if (
        "minigames" in words
        and ("open" in words or "interactive" in words or "mario" in words)
    ):
        return "minigames"
    if (
        ("play" in words or "mario" in words)
        and "tunnel" in words
        and ("doom" in words or "do" in words or "doo" in words)
    ):
        return "tunnel"
    if (
        ("play" in words or "mario" in words)
        and "something" in words
        and "eye" in words
    ):
        return "eye"
    if text.startswith('play '):
        song_query = text[5:].strip()
        if song_query and song_query not in ('a song', 'song'):
            return f'song_query:{song_query}'
    if "debug" in words:
        return "superdebug"
    if "pet" in words and "care" in words:
        return "petcare"
    if "settings" in words or "configure" in words:
        return "settings"
    return None


def parse_voice_number(text):
    tokens = text.strip().split()
    if tokens and tokens[-1] == "percent":
        tokens.pop()
    if not tokens:
        return None
    if len(tokens) == 1:
        try:
            number = float(tokens[0])
        except ValueError:
            number = None
        if number is not None and 0 <= number <= 100:
            return number
    small_numbers = {
        "zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3,
        "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
        "thirteen": 13, "fourteen": 14, "fifteen": 15,
        "sixteen": 16, "seventeen": 17, "eighteen": 18,
        "nineteen": 19,
    }
    tens = {
        "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
        "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    }
    tokens = [token for token in tokens if token != "and"]
    if tokens == ["hundred"] or tokens in (["a", "hundred"], ["one", "hundred"]):
        return 100
    if len(tokens) == 2 and tokens[0] in tens and tokens[1] in small_numbers:
        number = tens[tokens[0]] + small_numbers[tokens[1]]
        return number if number <= 100 else None
    if len(tokens) == 1:
        return small_numbers.get(tokens[0], tens.get(tokens[0]))
    if len(tokens) in (2, 3) and tokens[0] in small_numbers and tokens[1] == "hundred":
        remainder = 0
        if len(tokens) == 3:
            remainder = small_numbers.get(tokens[2], tens.get(tokens[2], -1))
            if remainder < 0:
                return None
        number = small_numbers[tokens[0]] * 100 + remainder
        return number if number <= 100 else None
    return None


class LoudSoundListener:
    def __init__(self, events, cooldown=12.0):
        self.events = events
        self.cooldown = cooldown
        self.stop_event = threading.Event()
        self.thread = None
        self.device = None
        self.chunks = queue.Queue(maxsize=8)

    def start(self):
        if self.thread is not None and self.thread.is_alive():
            return False
        self.stop_event.clear()
        while True:
            try:
                self.chunks.get_nowait()
            except queue.Empty:
                break
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        return True

    def stop(self):
        self.stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2)

    def _capture(self, device, audio):
        try:
            self.chunks.put_nowait(bytes(audio))
        except queue.Full:
            try:
                self.chunks.get_nowait()
            except queue.Empty:
                pass
            try:
                self.chunks.put_nowait(bytes(audio))
            except queue.Full:
                pass

    def _rms(self, chunk):
        count = len(chunk) // 2
        if count == 0:
            return 0.0
        square_sum = sum(
            sample[0] * sample[0]
            for sample in struct.iter_unpack("<h", chunk[:count * 2])
        )
        return math.sqrt(square_sum / count)

    def _listen(self):
        device = None
        try:
            devices = get_audio_device_names(iscapture=True)
            if not devices:
                raise RuntimeError("No microphone input device is available")
            device = AudioDevice(
                devicename=devices[0],
                iscapture=True,
                frequency=SAMPLE_RATE,
                audioformat=AUDIO_S16,
                numchannels=1,
                chunksize=1600,
                allowed_changes=0,
                callback=self._capture,
            )
            self.device = device
            device.pause(0)
            noise_floor = 300.0
            last_alert = 0.0
            calibrated_at = time.monotonic()
            while not self.stop_event.is_set():
                try:
                    chunk = self.chunks.get(timeout=0.1)
                except queue.Empty:
                    continue
                now = time.monotonic()
                rms = self._rms(chunk)
                threshold = max(1800.0, noise_floor * 3.4)
                if (now - calibrated_at >= 2.0 and rms >= threshold
                        and now - last_alert >= self.cooldown):
                    self.events.put(now)
                    last_alert = now
                if rms < noise_floor:
                    noise_floor = max(80.0, noise_floor * 0.96 + rms * 0.04)
                else:
                    noise_floor = min(6000.0, noise_floor * 0.995 + rms * 0.005)
        except Exception as exc:
            print(
                f"MarioAssistant away mode: microphone listener failed: "
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr,
                flush=True,
            )
        finally:
            if device is not None:
                try:
                    device.pause(1)
                    device.close()
                except Exception:
                    pass
            self.device = None
