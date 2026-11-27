"""Moving on the Ground timing minigame."""

import random
import sys
import time
from pathlib import Path


TITLE = "Moving on the Ground"
ACTION = "moving_on_ground"
EXTENDED_ACTION = "moving_on_ground_extended"
EXTENDED_TITLE = "Moving on the Ground Extended"


class MovingOnGroundSession:
    """Pygame-loop state machine for the in-window versions of the game."""

    def __init__(self, extended=False, get_inventory=None, award_coins=None,
                 play_sound=None, on_finished=None):
        self.extended = bool(extended)
        self.get_inventory = get_inventory or (lambda: {})
        self.award_coins = award_coins or (lambda amount: None)
        self.play_sound = play_sound or (lambda name: None)
        self.on_finished = on_finished
        self.key_labels = {}
        self.reset()

    def reset(self):
        self.score = 0
        self.misses = 0
        self.prompt_key = None
        self.prompt_label = ""
        self.prompt_active = False
        self.prompt_deadline = 0.0
        self.prompt_started = False
        self.next_prompt_at = 0.0
        self.prompting_finished = False
        self.finished = False
        self.result = ""
        self.status = "Get ready…"

    def start(self, now, key_labels):
        if int((self.get_inventory() or {}).get("movingontheground", 0) or 0) <= 0:
            self.status = 'You need the shop item "movingontheground" to play.'
            return False
        self.key_labels = dict(key_labels)
        self.reset()
        self.started_at = now
        return True

    def _show_prompt(self, now):
        if self.finished or self.prompting_finished or self.prompt_active or not self.key_labels:
            return False
        self.prompt_key = random.choice(tuple(self.key_labels))
        self.prompt_label = self.key_labels[self.prompt_key]
        self.prompt_active = True
        self.prompt_deadline = now + 1.35
        self.status = f"PRESS THE {self.prompt_label} KEY!"
        return True

    def update(self, position, now):
        if self.finished:
            return None
        if self.prompt_active and now >= self.prompt_deadline:
            self.miss()
            return "miss"
        if position >= 8500:
            if self.extended:
                self.prompting_finished = False
                self.prompt_started = False
                return "loop"
            self.prompting_finished = True
            self.status = ""
            return None
        if position >= 4000 and not self.prompt_started:
            self.prompt_started = True
            self._show_prompt(now)
            return "prompt"
        if (self.prompt_started and not self.prompt_active
                and position < 8500 and now >= self.next_prompt_at):
            self._show_prompt(now)
            return "prompt"
        return None

    def _resume(self):
        self.prompt_active = False
        self.prompt_key = None
        self.prompt_label = ""
        self.next_prompt_at = time.monotonic() + 0.35
        self.status = "Keep going!"

    def press(self, key):
        if self.finished or not self.prompt_active:
            return None
        if int(key) == int(self.prompt_key):
            self.score += 10
            self.status = "Great! +10"
            self.play_sound("pass.mp3")
            self._resume()
            return "hit"
        self.score -= 1
        self.status = "Wrong key! -1"
        self.play_sound("fail.mp3")
        self._resume()
        return "wrong"

    def miss(self):
        if self.finished or not self.prompt_active:
            return False
        self.score -= 10
        self.misses += 1
        self.status = "Miss! -10"
        self.play_sound("fail.mp3")
        self._resume()
        if self.extended and self.misses >= 3:
            self.finish()
        return True

    def finish(self):
        if self.finished:
            return
        self.finished = True
        self.award_coins(self.score)
        if self.score < 0:
            self.result = f"You failed: {self.score:+d} points"
            self.play_sound("disappointment.mp3")
        elif self.score > 0:
            self.result = f"You won: {self.score:+d} points"
            self.play_sound("kaching.wav")
        else:
            self.result = "No points scored"
        self.status = self.result
        if self.on_finished:
            self.on_finished()

    def cancel(self):
        if self.finished:
            return
        self.finished = True
        self.result = "Game cancelled"
        self.status = self.result
        if self.on_finished:
            self.on_finished()


def create_moving_on_ground_window(
    QtCore, QtWidgets, assets_dir, get_inventory, award_coins, on_close=None,
    play_sound_callback=None, extended=False, on_finished=None,
):
    """Create the video timing game window.

    ``award_coins`` is called exactly once at the end with the signed score.
    """
    from PySide6 import QtGui
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget

    class GameWindow(QtWidgets.QWidget):
        def closeEvent(self, event):
            player.stop()
            prompt_timer.stop()
            deadline_timer.stop()
            if on_close:
                on_close()
            super().closeEvent(event)

        def keyPressEvent(self, event):
            handle_key(event.key())
            if not event.isAccepted():
                super().keyPressEvent(event)

    window = GameWindow()
    window.setWindowTitle(EXTENDED_TITLE if extended else TITLE)
    window.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
    window.resize(820, 700)
    layout = QtWidgets.QVBoxLayout(window)
    video = QVideoWidget(window)
    video.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
    layout.addWidget(video, 1)
    prompt = QtWidgets.QLabel("", window)
    prompt.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    prompt.setStyleSheet("font-size: 28px; font-weight: bold; color: #ffd83d; padding: 8px;")
    layout.addWidget(prompt)
    score_label = QtWidgets.QLabel("Score: 0", window)
    score_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(score_label)
    status = QtWidgets.QLabel("", window)
    status.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(status)

    player = QMediaPlayer(window)
    audio = QAudioOutput(window)
    player.setAudioOutput(audio)
    player.setVideoOutput(video)
    audio.setVolume(1.0)
    prompt_timer = QtCore.QTimer(window)
    prompt_timer.setSingleShot(True)
    deadline_timer = QtCore.QTimer(window)
    deadline_timer.setInterval(25)

    score = 0
    expected_key = None
    prompt_active = False
    prompt_started = False
    prompting_finished = False
    settled = False
    misses = 0
    deadline = 0.0
    rng = random.SystemRandom()
    key_labels = {
        **{int(getattr(QtCore.Qt.Key, f"Key_{letter}")): letter for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"},
        **{int(getattr(QtCore.Qt.Key, f"Key_{digit}")): digit for digit in "0123456789"},
        int(QtCore.Qt.Key.Key_Left): "LEFT",
        int(QtCore.Qt.Key.Key_Right): "RIGHT",
        int(QtCore.Qt.Key.Key_Up): "UP",
        int(QtCore.Qt.Key.Key_Down): "DOWN",
        int(QtCore.Qt.Key.Key_Space): "SPACE",
        int(QtCore.Qt.Key.Key_Return): "ENTER",
        int(QtCore.Qt.Key.Key_Enter): "ENTER",
        int(QtCore.Qt.Key.Key_Backspace): "BACKSPACE",
        int(QtCore.Qt.Key.Key_Control): "CONTROL" if sys.platform == "darwin" else "CTRL",
        int(QtCore.Qt.Key.Key_Shift): "SHIFT",
        int(QtCore.Qt.Key.Key_Alt): "OPTION" if sys.platform == "darwin" else "ALT",
        int(QtCore.Qt.Key.Key_Tab): "TAB",
    }
    keys = tuple(key_labels)

    def owned():
        try:
            return int((get_inventory() or {}).get("movingontheground", 0) or 0) > 0
        except Exception:
            return False

    def update_score():
        score_label.setText(f"Score: {score:+d}")

    def play_sound(name):
        if play_sound_callback is not None:
            try:
                play_sound_callback(name)
                return
            except Exception:
                pass
        try:
            from PySide6.QtMultimedia import QSoundEffect
            effect = QSoundEffect(window)
            sound_path = Path(assets_dir) / name
            if not sound_path.is_file() and name == "disappointment.mp3":
                sound_path = Path(assets_dir) / "disappointment.wav"
            effect.setSource(QUrl.fromLocalFile(str(sound_path)))
            effect.setVolume(1.0)
            effect.play()
            # Keep the effect alive until playback finishes.
            window._moving_sounds = getattr(window, "_moving_sounds", [])
            window._moving_sounds.append(effect)
            effect.playingChanged.connect(lambda e=effect: window._moving_sounds.remove(e) if not e.isPlaying() and e in window._moving_sounds else None)
        except Exception:
            pass

    def show_prompt():
        nonlocal expected_key, prompt_active, deadline
        if settled or prompting_finished or prompt_active or player.position() >= 8500:
            return
        expected_key = rng.choice(keys)
        prompt_active = True
        deadline = time.monotonic() + 1.35
        prompt.setText(f"PRESS THE {key_labels[expected_key]} KEY!")
        prompt.show()
        player.pause()
        deadline_timer.start()

    def resume_after_prompt():
        nonlocal prompt_active
        prompt_active = False
        prompt.clear()
        deadline_timer.stop()
        if not settled:
            player.play()
            if player.position() < 8500 and not prompting_finished:
                prompt_timer.start(350)

    def miss_prompt():
        nonlocal score, misses
        if not prompt_active:
            return
        score -= 10
        misses += 1
        update_score()
        status.setText("Miss! -10")
        play_sound("fail.mp3")
        if extended and misses >= 3:
            prompt.clear()
            deadline_timer.stop()
            # End immediately on the third timed miss.
            resume_after_prompt()
            finished()
            return
        resume_after_prompt()

    def handle_key(key):
        nonlocal score
        if not prompt_active:
            return
        if key != expected_key:
            score -= 1
            update_score()
            status.setText("Wrong key! -1")
            play_sound("fail.mp3")
            resume_after_prompt()
            return
        score += 10
        update_score()
        status.setText("Great! +10")
        play_sound("pass.mp3")
        resume_after_prompt()

    def check_deadline():
        if prompt_active and time.monotonic() >= deadline:
            miss_prompt()

    def position_changed(position):
        nonlocal prompt_started, prompting_finished
        if settled:
            return
        if position >= 8500:
            if extended and not settled:
                player.setPosition(4000)
                prompting_finished = False
                show_prompt()
                return
            prompting_finished = True
            prompt_timer.stop()
            if prompt_active:
                miss_prompt()
        elif position >= 4000 and not prompt_started:
            prompt_started = True
            show_prompt()

    def finished():
        nonlocal settled, prompting_finished
        if settled:
            return
        settled = True
        prompt_timer.stop()
        deadline_timer.stop()
        player.stop()
        if prompt_active:
            miss_prompt()
        prompt.clear()
        try:
            award_coins(score)
        finally:
            if score < 0:
                play_sound("disappointment.mp3")
                status.setText(f"You failed: {score:+d} points")
            elif score > 0:
                play_sound("kaching.wav")
                status.setText(f"You won: {score:+d} points")
            else:
                status.setText("No points scored")
            if on_finished is not None:
                try:
                    on_finished()
                except Exception:
                    pass
            # Return focus/control to Mario after briefly showing the result.
            QtCore.QTimer.singleShot(1500, window.hide)

    def start():
        nonlocal score, expected_key, prompt_active, prompt_started, prompting_finished, settled, misses
        if not owned():
            status.setText('You need the shop item "movingontheground" to play.')
            if on_finished is not None:
                on_finished()
            return
        score = 0
        misses = 0
        expected_key = None
        prompt_active = prompt_started = prompting_finished = settled = False
        update_score()
        prompt.clear()
        status.setText("Get ready…")
        player.setSource(QUrl.fromLocalFile(str(Path(assets_dir) / "movingontheground.avi")))
        window.setFocus()
        player.play()

    player.positionChanged.connect(position_changed)
    player.mediaStatusChanged.connect(
        lambda media_status: finished() if media_status == QMediaPlayer.MediaStatus.EndOfMedia else None
    )
    deadline_timer.timeout.connect(check_deadline)
    prompt_timer.timeout.connect(show_prompt)
    window.start_game = start
    window.presence_stats = lambda: f"Score {score:+d}"
    window.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
    return window
