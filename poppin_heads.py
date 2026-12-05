import math
import random
import json
import hashlib
import io
import os
import pickle
import subprocess
import sys
import threading
import time as host_time
import traceback
import zlib
from pathlib import Path


ACTION = 'poppin_heads'
TITLE = "Mario's Poppin' Some Heads!"
POPPIN_SAVE_MAGIC = b'MARIO-POPPIN-WIN\x00'


def read_poppin_save(path):
    raw_save = Path(path).read_bytes()
    if raw_save.startswith(POPPIN_SAVE_MAGIC):
        payload = pickle.loads(zlib.decompress(raw_save[len(POPPIN_SAVE_MAGIC):]))
    else:
        payload = json.loads(raw_save.decode('utf-8'))
    if not isinstance(payload, dict):
        raise ValueError('Invalid Poppin Heads autosave')
    return payload


def write_poppin_save(path, payload):
    Path(path).write_bytes(POPPIN_SAVE_MAGIC + zlib.compress(pickle.dumps(payload, protocol=5), 9))


def play_exception_shutdown_sound(sound_path):
    if not sound_path or not Path(sound_path).is_file():
        return
    try:
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
        sound = pygame.mixer.Sound(str(sound_path))
        channel = sound.play()
        deadline = host_time.monotonic() + max(1.0, sound.get_length() + .25)
        while channel is not None and channel.get_busy() and host_time.monotonic() < deadline:
            pygame.time.wait(20)
    except Exception as error:
        print(
            f'Poppin Heads exception audio failed: {type(error).__name__}: {error}',
            file=sys.stderr,
            flush=True,
        )
SOUND_LINES = (
    ('pong', 'Pong!'),
    ('gold', 'Gold hit!'),
    ('chain', 'Chain reaction!'),
    ('clear', 'All clear!'),
    ('crash', 'crashnoise'),
    ('first-hit', 'First hit clear!'),
    ('first-turn', 'First turn clear!'),
    ('plane', r'\wplayallvariants\planenoises'),
    ('pacer', r'\hidden\pacerspeedbeep'),
    ('pacerstartbeep', r'\hidden\pacerstartbeep'),
    ('pacerlapfinish', r'\hidden\pacerlapfinish'),
    ('ow', 'Ow!'),
    ('moving-crash', 'moving on the ow moving on the ow moving on the crashnoise'),
)


def create_poppin_heads_window(QtCore, QtWidgets, on_close, add_coins=None,
                               get_coins=None, autosave_path=None, on_loss=None):
    class Board(QtWidgets.QWidget):
        def __init__(self):
            super().__init__()
            self.setMinimumSize(640, 720)
            self.setMouseTracking(True)
            self.level = 1
            self.lives = 10
            self.score = 0
            self.pegcoins = int(get_coins() if get_coins else 0)
            self.pegs = []
            self.ball = None
            self.aim_x = 0.5
            self.shots_until_pot = random.randint(1, 5)
            self.pot = True
            self.shop_open = False
            self.autosave_path = Path(autosave_path) if autosave_path else None
            self.timer = QtCore.QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.timer.start(16)
            self.reset_level()
            self.load_state()

        def load_state(self):
            if self.autosave_path is None or not self.autosave_path.is_file():
                return
            try:
                payload = read_poppin_save(self.autosave_path)
                self.level = max(1, int(payload.get('level', self.level)))
                self.lives = max(0, int(payload.get('lives', self.lives)))
                self.score = max(0, int(payload.get('score', self.score)))
                self.pegcoins = max(0, int(payload.get('pegcoins', self.pegcoins)))
                self.aim_x = float(payload.get('aim_x', self.aim_x))
                self.shots_until_pot = max(0, int(payload.get('shots_until_pot', self.shots_until_pot)))
                self.pot = bool(payload.get('pot', self.pot))
                pegs = payload.get('pegs')
                if isinstance(pegs, list) and pegs:
                    self.pegs = pegs
            except (OSError, ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError,
                    EOFError, pickle.PickleError, zlib.error):
                pass

        def save_state(self):
            if self.autosave_path is None:
                return
            payload = {
                'level': self.level, 'lives': self.lives, 'score': self.score,
                'pegcoins': self.pegcoins, 'aim_x': self.aim_x,
                'shots_until_pot': self.shots_until_pot, 'pot': self.pot,
                'pegs': self.pegs,
            }
            try:
                self.autosave_path.parent.mkdir(parents=True, exist_ok=True)
                write_poppin_save(self.autosave_path, payload)
            except (OSError, pickle.PickleError, zlib.error):
                pass

        def reset_level(self):
            self.pegs = []
            rows = min(8 + self.level // 2, 13)
            for row in range(rows):
                count = 7 + (row % 2)
                for col in range(count):
                    x = 55 + col * 76 + (38 if row % 2 else 0)
                    y = 90 + row * 52
                    self.pegs.append({'x': x, 'y': y, 'gold': random.random() < .12, 'alive': True})
            self.ball = None
            self.shots_until_pot = random.randint(1, 5)
            self.pot = True
            self.update()

        def mouseMoveEvent(self, event):
            self.aim_x = max(.05, min(.95, event.position().x() / max(1, self.width())))
            self.update()

        def mousePressEvent(self, event):
            if event.button() == QtCore.Qt.MouseButton.LeftButton and self.ball is None and not self.shop_open:
                x = self.width() * self.aim_x
                self.ball = [x, 35.0, (self.aim_x - .5) * 5.0, 3.8]
                self.shots_until_pot -= 1
                if self.shots_until_pot <= 0:
                    self.pot = True
                self.save_state()
                self.update()

        def tick(self):
            if self.ball is None or self.shop_open:
                return
            x, y, vx, vy = self.ball
            vy += .16
            x += vx
            y += vy
            if x < 12 or x > self.width() - 12:
                vx = -vx
                x = max(12, min(self.width() - 12, x))
            for peg in self.pegs:
                if not peg['alive']:
                    continue
                dx, dy = x - peg['x'], y - peg['y']
                if dx * dx + dy * dy <= 22 * 22:
                    peg['alive'] = False
                    self.pop_peg(peg)
                    vy = -abs(vy) * .9
                    break
            if y >= self.height() - 22:
                if self.pot and abs(x - self.width() / 2) < 48:
                    self.lives += 1
                else:
                    self.lives -= 1
                    self.pot = False
                self.ball = None
                if not any(peg['alive'] for peg in self.pegs):
                    self.level += 1
                    if self.level % 3 == 0:
                        self.open_shop()
                    else:
                        self.reset_level()
                elif self.lives <= 0:
                    if on_loss:
                        on_loss(self.score)
                    QtWidgets.QMessageBox.information(self, 'Mario\'s Peggle', 'You ran out of lives!')
                    self.level = 1
                    self.lives = 10
                    self.score = 0
                    self.reset_level()
            else:
                self.ball = [x, y, vx, vy]
            self.update()

        def pop_peg(self, peg):
            if peg['gold']:
                triggered = []
                for other in self.pegs:
                    if not other['alive'] or other is peg:
                        continue
                    dx, dy = other['x'] - peg['x'], other['y'] - peg['y']
                    if (dx == 0 or dy == 0 or abs(dx) == abs(dy)) and (
                            abs(dx) <= 8 * 76 or abs(dy) <= 8 * 52):
                        other['alive'] = False
                        triggered.append(other)
                amount = 25 + len(triggered) * 5
                self.score += 15 + len(triggered) * 5
            else:
                amount = 5
                self.score += 5
            self.pegcoins += amount
            self.save_state()
            if add_coins:
                add_coins(amount)

        def open_shop(self):
            self.shop_open = True
            dialog = QtWidgets.QDialog(self)
            dialog.setWindowTitle('Mario\'s Peggle Shop')
            dialog.setStyleSheet('QDialog { background: #f4f1e8; } QPushButton { padding: 6px; }')
            layout = QtWidgets.QVBoxLayout(dialog)
            layout.addWidget(QtWidgets.QLabel(f'PegCoins: {self.pegcoins}'))
            for label, price, apply in (
                ('Extra life (+1)', 50, lambda: setattr(self, 'lives', self.lives + 1)),
                ('Wide pot', 75, lambda: setattr(self, 'pot', True)),
                ('Lucky diamonds', 100, lambda: setattr(self, 'score', self.score + 100)),
            ):
                button = QtWidgets.QPushButton(f'{label} — {price} PegCoins')
                button.setEnabled(self.pegcoins >= price)
                def buy(checked=False, price=price, apply=apply, button=button):
                    if self.pegcoins < price:
                        return
                    self.pegcoins -= price
                    if add_coins:
                        add_coins(-price)
                    apply()
                    button.setEnabled(False)
                button.clicked.connect(buy)
                layout.addWidget(button)
            done = QtWidgets.QPushButton('Continue')
            done.clicked.connect(dialog.accept)
            layout.addWidget(done)
            dialog.exec()
            self.shop_open = False
            self.reset_level()

        def paintEvent(self, event):
            painter = QtGui.QPainter(self)
            painter.fillRect(self.rect(), QtGui.QColor('#17243b'))
            painter.setPen(QtGui.QPen(QtGui.QColor('#f5f7ff'), 1))
            painter.drawText(12, 22, f'Level {self.level}   Lives: {self.lives}   PegCoins: {self.pegcoins}   Score: {self.score}')
            painter.setPen(QtGui.QPen(QtGui.QColor('#9ab8ff'), 2))
            painter.drawLine(self.width() * self.aim_x, 30, self.width() * self.aim_x, 65)
            for peg in self.pegs:
                if not peg['alive']:
                    continue
                color = '#ffd34d' if peg['gold'] else '#ff7d55'
                painter.setBrush(QtGui.QColor(color))
                painter.setPen(QtGui.QPen(QtGui.QColor('#fff3c4'), 1))
                painter.drawEllipse(int(peg['x'] - 10), int(peg['y'] - 10), 20, 20)
            if self.ball is not None:
                painter.setBrush(QtGui.QColor('#d9e7ff'))
                painter.drawEllipse(int(self.ball[0] - 8), int(self.ball[1] - 8), 16, 16)
            if self.pot:
                painter.setBrush(QtGui.QColor('#4ed36a'))
                painter.drawRect(int(self.width() / 2 - 45), self.height() - 25, 90, 14)
                painter.setPen(QtGui.QPen(QtGui.QColor('#061208')))
                painter.drawText(int(self.width() / 2 - 38), self.height() - 14, 'EXTRA LIFE!')

    from PySide6 import QtGui
    window = Board()
    window.setWindowTitle(TITLE)
    window.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
    window.destroyed.connect(on_close)
    return window


class UrsinaPoppinWindow:
    def __init__(self, QtCore, autosave_path, on_close, add_coins=None, get_coins=None,
                 on_loss=None, pong_sound=None, gold_sound=None, chain_sound=None,
                 clear_sound=None, crash_sound=None, kaching_sound=None,
                 first_hit_sound=None, first_turn_sound=None, get_vocoder_midi=None,
                 prepared_sounds=None, moving_crash_sound=None):
        class CompletionBridge(QtCore.QObject):
            completed = QtCore.Signal()

        self.autosave_path = str(autosave_path) if autosave_path else ''
        self.on_close = on_close
        self.add_coins = add_coins
        self.get_coins = get_coins
        self.on_loss = on_loss
        prepared_sounds = dict(prepared_sounds or {})
        self.pong_sound = str(prepared_sounds.get('pong', pong_sound) or '')
        self.pong_variants = os.pathsep.join(
            str(prepared_sounds[key]) for key in sorted(prepared_sounds)
            if key.startswith('pong-') and prepared_sounds[key]
        )
        self.gold_sound = str(prepared_sounds.get('gold', gold_sound) or '')
        self.chain_sound = str(prepared_sounds.get('chain', chain_sound) or '')
        self.clear_sound = str(prepared_sounds.get('clear', clear_sound) or '')
        self.crash_sound = str(prepared_sounds.get('crash', crash_sound) or '')
        self.plane_sound = str(prepared_sounds.get('plane', '') or '')
        self.pacer_sound = str(prepared_sounds.get('pacer', '') or '')
        self.pacerstart_sound = str(prepared_sounds.get('pacerstartbeep', '') or '')
        self.pacerlap_sound = str(prepared_sounds.get('pacerlapfinish', '') or '')
        self.ow_sound = str(prepared_sounds.get('ow', '') or '')
        self.moving_crash_sound = str(
            prepared_sounds.get('moving-crash', moving_crash_sound) or ''
        )
        self.kaching_sound = str(kaching_sound) if kaching_sound else ''
        self.first_hit_sound = str(prepared_sounds.get('first-hit', first_hit_sound) or '')
        self.first_turn_sound = str(prepared_sounds.get('first-turn', first_turn_sound) or '')
        self.get_vocoder_midi = get_vocoder_midi
        self.process = None
        self.log_handle = None
        self.starting_coins = 0
        self.completion_bridge = CompletionBridge()
        self.completion_bridge.completed.connect(self._finish_on_main_thread)
        self.completion_handled = False

    def show(self):
        if self.process is None or self.process.poll() is not None:
            self.completion_handled = False
            self.starting_coins = max(0, int(self.get_coins() if self.get_coins else 0))
            log_path = Path(__file__).resolve().parent / 'logs' / 'poppinheads-runtime.log'
            log_path.parent.mkdir(parents=True, exist_ok=True)
            self.log_handle = log_path.open('a', encoding='utf-8', buffering=1)
            vocoder_midi = self.get_vocoder_midi() if self.get_vocoder_midi else None
            self.process = subprocess.Popen([
                sys.executable, '-u', str(Path(__file__).resolve()), '--ursina', self.autosave_path,
                str(self.starting_coins), self.pong_sound, self.pong_variants, self.gold_sound,
                self.chain_sound, self.clear_sound, self.crash_sound, self.kaching_sound,
                self.first_hit_sound, self.first_turn_sound,
                self.plane_sound,
                self.pacer_sound,
                self.pacerstart_sound,
                self.pacerlap_sound,
                self.ow_sound,
                self.moving_crash_sound,
                str(vocoder_midi) if vocoder_midi else '',
            ], stdout=self.log_handle, stderr=subprocess.STDOUT)
            threading.Thread(target=self._wait, daemon=True).start()

    def _wait(self):
        if self.process is not None:
            self.process.wait()
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None
        self.completion_bridge.completed.emit()

    def _finish_on_main_thread(self):
        if self.completion_handled:
            return
        self.completion_handled = True
        if self.autosave_path:
            try:
                payload = read_poppin_save(self.autosave_path)
                ending_coins = max(0, int(payload.get('pegcoins', self.starting_coins)))
                coin_change = ending_coins - self.starting_coins
                if coin_change and self.add_coins:
                    self.add_coins(coin_change)
                game_over = bool(payload.pop('game_over', False))
                score = int(payload.pop('loss_score', 0) or 0)
                if score and self.on_loss:
                    self.on_loss(score)
                if game_over:
                    Path(self.autosave_path).unlink(missing_ok=True)
                else:
                    write_poppin_save(self.autosave_path, payload)
            except (OSError, ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError,
                    EOFError, pickle.PickleError, zlib.error):
                pass
        self.on_close()

    def raise_(self):
        return None

    def activateWindow(self):
        return None

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

    def hide(self):
        self.close()

    def isVisible(self):
        return self.process is not None and self.process.poll() is None

    def presence_stats(self):
        if not self.autosave_path:
            return 'Score: 0 - Stage: 1 - Turn: 0'
        try:
            payload = read_poppin_save(self.autosave_path)
            return (
                f"Score: {int(payload.get('score', 0))} - "
                f"Stage: {int(payload.get('level', 1))} - "
                f"Turn: {int(payload.get('shot_number', 0))}"
            )
        except (OSError, ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError,
                EOFError, pickle.PickleError, zlib.error):
            return 'Score: 0 - Stage: 1 - Turn: 0'


def create_poppin_heads_window(QtCore, QtWidgets, on_close, add_coins=None,
                               get_coins=None, autosave_path=None, on_loss=None,
                               pong_sound=None, gold_sound=None, chain_sound=None,
                               clear_sound=None, crash_sound=None, kaching_sound=None,
                               first_hit_sound=None, first_turn_sound=None,
                               get_vocoder_midi=None, prepared_sounds=None,
                               moving_crash_sound=None):
    return UrsinaPoppinWindow(
        QtCore, autosave_path, on_close, add_coins, get_coins, on_loss,
        pong_sound, gold_sound, chain_sound, clear_sound, crash_sound, kaching_sound,
        first_hit_sound, first_turn_sound, get_vocoder_midi, prepared_sounds,
        moving_crash_sound,
    )


def run_ursina_game(autosave_path, initial_pegcoins=0, pong_sound_path='',
                    pong_variants_path='', gold_sound_path='', chain_sound_path='', clear_sound_path='',
                    crash_sound_path='', kaching_sound_path='', first_hit_sound_path='',
                    first_turn_sound_path='', plane_sound_path='', pacer_sound_path='',
                    pacerstart_sound_path='', pacerlap_sound_path='', ow_sound_path='', moving_crash_sound_path='',
                    vocoder_midi_path=''):
    from panda3d.core import loadPrcFileData, SamplerState, AntialiasAttrib, DisplayInformation
    from ursina.texture import Texture
    loadPrcFileData('', 'audio-library-name null')
    from ursina import Ursina, Entity, Text, Button, color, mouse, held_keys, time, Vec3, camera, window, destroy, distance, application, scene, load_texture
    from ursina.shaders import unlit_shader
    from ursina.shader import Shader
    try:
        from ursina import DirectionalLight, AmbientLight
    except ImportError:
        DirectionalLight = AmbientLight = None

    app = Ursina(borderless=False, fullscreen=False, size=(960, 720), vsync=True,
                 show_ursina_splash=False, editor_ui_enabled=False)
    framebuffer_fragment = '''
#version 430
uniform sampler2D tex;
uniform vec2 framebuffer_size;
uniform float corruption_seed;
in vec2 uv;
out vec4 color;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

vec2 random_center(float index) {
    return vec2(hash21(vec2(index, corruption_seed)),
                hash21(vec2(index + 71.0, corruption_seed + 19.0)));
}

bool in_box(vec2 point, vec2 center, vec2 size) {
    return abs(point.x - center.x) <= size.x * .5 &&
           abs(point.y - center.y) <= size.y * .5;
}

void main() {
    vec2 pixel = 1.0 / max(framebuffer_size, vec2(1.0));
    vec3 rgb = texture(tex, uv).rgb;
    vec2 tile64 = vec2(64.0) * pixel;
    vec2 tile128 = vec2(128.0) * pixel;

    for (float index = 0.0; index < 10.0; index += 1.0) {
        vec2 center = random_center(index);
        if (in_box(uv, center, tile64)) {
            float shift = 4.0 + floor(hash21(vec2(index + 11.0, corruption_seed)) * 61.0);
            vec2 offset = vec2(mod(shift, 64.0), floor(shift / 8.0)) * pixel;
            rgb = texture(tex, fract(uv + offset)).rgb;
        }
    }

    vec2 invert_center = random_center(31.0);
    if (in_box(uv, invert_center, tile128)) {
        rgb = vec3(1.0) - rgb;
    }

    for (float index = 0.0; index < 5.0; index += 1.0) {
        vec2 center = random_center(index + 40.0);
        if (in_box(uv, center, tile128)) {
            float selector = floor(hash21(vec2(index + 80.0, corruption_seed)) * 4.0);
            vec2 offset = pixel * 128.0 * vec2(
                selector == 1.0 || selector == 3.0 ? 1.0 : -1.0,
                selector >= 2.0 ? 1.0 : -1.0
            );
            vec3 scrambled = texture(tex, fract(uv + offset)).rgb;
            rgb = vec3(scrambled.b, scrambled.r, scrambled.g);
        }
    }
    color = vec4(rgb, 1.0);
}
'''
    shader_cache_dir = Path('/tmp/marioassistant/poppin/shaders')
    shader_cache_dir.mkdir(parents=True, exist_ok=True)
    shader_hash = hashlib.sha256(framebuffer_fragment.encode('utf-8')).hexdigest()[:24]
    shader_cache_path = shader_cache_dir / f'framebuffer_corruption_{shader_hash}.glsl'
    try:
        if shader_cache_path.is_file():
            framebuffer_fragment = shader_cache_path.read_text(encoding='utf-8')
        else:
            temporary_shader_cache = shader_cache_path.with_suffix('.tmp')
            temporary_shader_cache.write_text(framebuffer_fragment, encoding='utf-8')
            temporary_shader_cache.replace(shader_cache_path)
    except OSError as exc:
        print(f'Poppin Heads shader cache unavailable: {type(exc).__name__}: {exc}', flush=True)
    framebuffer_corruption_shader = Shader(
        name='poppin_framebuffer_corruption', language=Shader.GLSL,
        fragment=framebuffer_fragment,
        default_input={
            'framebuffer_size': (960.0, 720.0),
            'corruption_seed': 0.0,
        },
    )
    try:
        framebuffer_corruption_shader.compile()
        (shader_cache_dir / f'framebuffer_corruption_{shader_hash}.compiled').write_text(
            'Panda3D GLSL shader compiled successfully\n', encoding='utf-8'
        )
    except Exception as exc:
        print(f'Poppin Heads framebuffer shader compile deferred: {type(exc).__name__}: {exc}', flush=True)
    try:
        display_info = DisplayInformation()
        mode_index = display_info.get_current_display_mode_index()
        refresh_rate = (
            display_info.get_display_mode_refresh_rate(mode_index)
            if mode_index >= 0 else 0
        )
        application.target_fps = max(1, int(refresh_rate or 60))
    except Exception as exc:
        application.target_fps = 60
        print(f'Poppin Heads refresh-rate detection failed: {type(exc).__name__}: {exc}', flush=True)
    default_max_fps = max(1, int(application.target_fps or 60))
    visual_corruption_update_interval = max(1, round(default_max_fps / 5))
    pong_sound = None
    gold_sound = None
    chain_sound = None
    clear_sound = None
    crash_sound = None
    kaching_sound = None
    first_hit_sound = None
    first_turn_sound = None
    plane_sound = None
    pacer_sound = None
    pacerstart_sound = None
    pacerlap_sound = None
    ow_sound = None
    moving_crash_sound = None
    pop_sound = None
    gold_peg_sound = None
    trampoline_sound = None
    stretch_sound = None
    swing_sound = None
    woohoo_sound = None
    meow_sound = None
    sizzle_sound = None
    portal_blue_sound = None
    portal_orange_sound = None
    portal_close_sound = None
    portal_teleport_sound = None
    fail_sound = None
    disappointment_sound = None
    pong_sounds = []
    pong_variant_index = 0
    effect_channels = []
    rate_sound_cache = {}
    rate_cache_dir = Path('/tmp/marioassistant/poppin/spedup')
    announcement_queue = []
    announcement_channel = None
    sabotage_channel = None
    sabotage_target = Vec3(0, 0, 0)
    try:
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
        pygame.mixer.set_num_channels(max(128, pygame.mixer.get_num_channels()))
        pygame.mixer.set_reserved(2)
        announcement_channel = pygame.mixer.Channel(0)
        sabotage_channel = pygame.mixer.Channel(1)
        def load_voice_sound(sound_path):
            if not sound_path or not Path(sound_path).is_file():
                return None
            audio_data = Path(sound_path).read_bytes()
            if vocoder_midi_path and Path(vocoder_midi_path).is_file():
                from vocoder_engine import apply as apply_vocoder
                audio_data = apply_vocoder(audio_data, Path(vocoder_midi_path))
            return pygame.mixer.Sound(file=io.BytesIO(audio_data))

        def load_effect_sound(sound_path, gain_db=0):
            if not sound_path or not Path(sound_path).is_file():
                return None
            if not gain_db:
                return pygame.mixer.Sound(str(sound_path))
            rendered = subprocess.run(
                [
                    'ffmpeg', '-hide_banner', '-loglevel', 'error', '-i', str(sound_path),
                    '-af', f'volume={gain_db}dB', '-f', 'wav', 'pipe:1',
                ], stdout=subprocess.PIPE, check=True)
            return pygame.mixer.Sound(file=io.BytesIO(rendered.stdout))

        fail_sound = load_effect_sound(Path(__file__).resolve().parent / 'assets' / 'fail.mp3')
        disappointment_sound = load_effect_sound(Path(__file__).resolve().parent / 'assets' / 'disappointment.wav')
        pong_sound = load_voice_sound(pong_sound_path)
        pong_sounds = [load_voice_sound(path) for path in pong_variants_path.split(os.pathsep) if path]
        pong_sounds = [sound for sound in pong_sounds if sound is not None]
        if not pong_sounds and pong_sound is not None:
            pong_sounds = [pong_sound]
        gold_sound = load_voice_sound(gold_sound_path)
        chain_sound = load_voice_sound(chain_sound_path)
        clear_sound = load_voice_sound(clear_sound_path)
        crash_sound = load_voice_sound(crash_sound_path)
        if kaching_sound_path and Path(kaching_sound_path).is_file():
            kaching_sound = pygame.mixer.Sound(kaching_sound_path)
        first_hit_sound = load_voice_sound(first_hit_sound_path)
        first_turn_sound = load_voice_sound(first_turn_sound_path)
        plane_sound = load_voice_sound(plane_sound_path) if plane_sound_path else None
        pacer_sound = load_voice_sound(pacer_sound_path) if pacer_sound_path else None
        pacerstart_sound = load_voice_sound(pacerstart_sound_path) if pacerstart_sound_path else None
        pacerlap_sound = load_voice_sound(pacerlap_sound_path) if pacerlap_sound_path else None
        ow_sound = load_voice_sound(ow_sound_path) if ow_sound_path else None
        moving_crash_sound = (
            load_voice_sound(moving_crash_sound_path) if moving_crash_sound_path else None
        )
        pop_sound_dir = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'pop'
        pop_path = pop_sound_dir / 'normal.ogg'
        gold_peg_path = pop_sound_dir / 'gold.ogg'
        pop_sound = load_effect_sound(pop_path, gain_db=7.5)
        gold_peg_sound = load_effect_sound(gold_peg_path)
        trampoline_path = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'BOING.wav'
        trampoline_sound = load_effect_sound(trampoline_path)
        slingshot_dir = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'slingshot'
        stretch_sound = load_effect_sound(slingshot_dir / 'stretch.flac')
        swing_sound = load_effect_sound(slingshot_dir / 'swing.flac')
        woohoo_sound = load_effect_sound(Path(__file__).resolve().parent / 'assets' / 'poppin' / 'woohoo.flac')
        meow_sound = load_effect_sound(Path(__file__).resolve().parent / 'assets' / 'poppin' / 'meow.flac')
        sizzle_sound = load_effect_sound(Path(__file__).resolve().parent / 'assets' / 'poppin' / 'sizzle.mp3')
        portal_sound_dir = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'portalgun'
        portal_blue_sound = load_effect_sound(portal_sound_dir / 'blue.wav')
        portal_orange_sound = load_effect_sound(portal_sound_dir / 'orange.wav')
        portal_close_sound = load_effect_sound(portal_sound_dir / 'close.wav')
        portal_teleport_sound = load_effect_sound(portal_sound_dir / 'teleport.wav')
        print(
            'Poppin Heads sounds: '
            f'pong={pong_sound is not None} gold={gold_sound is not None} '
            f'chain={chain_sound is not None} clear={clear_sound is not None} '
            f'crash={crash_sound is not None} first-hit={first_hit_sound is not None} '
            f'first-turn={first_turn_sound is not None} plane={plane_sound is not None} '
            f'pacer={pacer_sound is not None} pop={pop_sound is not None} '
            f'gold-pop={gold_peg_sound is not None} '
            f'boing={trampoline_sound is not None} fail={fail_sound is not None} '
            f'stretch={stretch_sound is not None} swing={swing_sound is not None} '
            f'woohoo={woohoo_sound is not None} '
            f'meow={meow_sound is not None} '
            f'sizzle={sizzle_sound is not None} '
            f'portal-blue={portal_blue_sound is not None} '
            f'portal-orange={portal_orange_sound is not None} '
            f'portal-close={portal_close_sound is not None} '
            f'portal-teleport={portal_teleport_sound is not None} '
            f'kaching={kaching_sound is not None}',
            flush=True,
        )
    except Exception as exc:
        print(f'Poppin Heads sound initialization failed: {type(exc).__name__}: {exc}', flush=True)

    poppin_assets_dir = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'bgm'
    bgm_paths = sorted(
        (
            path for path in poppin_assets_dir.glob('bgm*.ogg')
            if path.is_file() and path.stem[3:].isdigit()
        ),
        key=lambda path: int(path.stem[3:]),
    )
    bgm_enabled = False
    bgm_index = 0
    music_chord_armed = False

    def set_bgm_enabled(enabled):
        nonlocal bgm_enabled
        bgm_enabled = bool(enabled)
        if not bgm_enabled:
            pygame.mixer.music.stop()
            return
        if not bgm_paths:
            bgm_enabled = False
            return
        path = bgm_paths[bgm_index]
        if path.is_file():
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.play(loops=-1)

    def select_bgm(index):
        nonlocal bgm_index
        if not bgm_paths:
            bgm_index = 0
            return
        bgm_index = index % len(bgm_paths)
        if bgm_enabled:
            set_bgm_enabled(True)

    def play_overlap(sound):
        if sound is not None:
            channel = sound.play()
            if channel is not None:
                effect_channels.append(channel)
            return channel
        return None

    def make_rate_variant(sound, rate=1.5):
        if sound is None or abs(float(rate) - 1.0) < .001:
            return sound
        try:
            source_raw = bytes(sound.get_raw())
            source_hash = hashlib.sha256(source_raw).hexdigest()
        except Exception:
            return sound
        normalized_rate = round(float(rate), 4)
        cache_key = (source_hash, normalized_rate)
        cached = rate_sound_cache.get(cache_key)
        if cached is not None:
            return cached
        rate_token = format(normalized_rate, '.4f').replace('.', 'p')
        cache_path = rate_cache_dir / f'{source_hash}-{rate_token}.wav'
        try:
            if cache_path.is_file():
                cached = pygame.mixer.Sound(str(cache_path))
                rate_sound_cache[cache_key] = cached
                return cached
        except Exception:
            pass
        try:
            import numpy as np
            samples = pygame.sndarray.array(sound)
            if samples is None or len(samples) < 2:
                return sound
            indices = np.arange(0, len(samples), normalized_rate, dtype=np.float64)
            indices = np.minimum(indices.astype(np.int64), len(samples) - 1)
            rendered = pygame.sndarray.make_sound(samples[indices])
            rate_sound_cache[cache_key] = rendered
            try:
                import wave
                mixer_info = pygame.mixer.get_init()
                if mixer_info is not None:
                    frequency, sample_format, channels = mixer_info
                    sample_width = max(1, abs(int(sample_format)) // 8)
                    rate_cache_dir.mkdir(parents=True, exist_ok=True)
                    temporary_path = cache_path.with_suffix('.tmp')
                    with wave.open(str(temporary_path), 'wb') as output:
                        output.setnchannels(int(channels))
                        output.setsampwidth(sample_width)
                        output.setframerate(int(frequency))
                        output.writeframes(bytes(rendered.get_raw()))
                    temporary_path.replace(cache_path)
            except Exception:
                pass
            return rendered
        except Exception:
            return sound

    def play_rate(sound, rate=1.0):
        return play_overlap(make_rate_variant(sound, rate))

    def prepare_rate_variants(sounds, rate=1.5):
        unique = []
        seen = set()
        for sound in sounds:
            if sound is not None and id(sound) not in seen:
                seen.add(id(sound))
                unique.append(sound)
        for sound in unique:
            make_rate_variant(sound, rate)

    prepare_rate_variants((pacer_sound, pacerstart_sound, pacerlap_sound, ow_sound, pop_sound,
                           gold_peg_sound, trampoline_sound, disappointment_sound,
                           crash_sound))

    def play_pong():
        nonlocal pong_variant_index
        if not pong_sounds:
            return
        sound = pong_sounds[pong_variant_index % len(pong_sounds)]
        pong_variant_index = (pong_variant_index + 1) % len(pong_sounds)
        play_overlap(sound)

    def play_crash_interrupt(replacement_sound=None):
        nonlocal sabotage_entity, sabotage_sound_suppressed
        sabotage_sound_suppressed = True
        announcement_queue.clear()
        for channel in effect_channels:
            channel.stop()
        effect_channels.clear()
        if announcement_channel is not None:
            announcement_channel.stop()
            interrupt_sound = replacement_sound if replacement_sound is not None else crash_sound
            if interrupt_sound is not None:
                announcement_channel.play(interrupt_sound)
        if sabotage_channel is not None:
            sabotage_channel.stop()

    def lag_entities():
        entities = []
        if ball is not None:
            entities.append(ball)
        entities.extend(extra['entity'] for extra in extra_balls)
        entities.extend(peg for peg in pegs if getattr(peg, 'enabled', True))
        entities.extend(peg for peg in fiery_pegs if getattr(peg, 'enabled', True))
        entities.extend(cat['entity'] for cat in cats if getattr(cat['entity'], 'enabled', True))
        if sabotage_entity is not None and getattr(sabotage_entity, 'enabled', False):
            entities.append(sabotage_entity)
        return [entity for entity in entities if entity is not None]

    def lag_random_position():
        return random.uniform(-4.25, 4.25), random.uniform(-4.0, 4.05)

    def stop_lag_payload():
        nonlocal lag_payload, lag_payload_remaining, lag_portal_pending, lag_portal_delay
        nonlocal lag_spawn_count, lag_spawn_timer
        nonlocal lag_saved_fps, lag_sound_channel
        lag_payload = None
        lag_payload_remaining = 0.0
        lag_portal_pending = False
        lag_portal_delay = 0.0
        lag_spawn_count = 0
        lag_spawn_timer = 0.0
        clear_visual_corruption()
        if lag_saved_fps is not None:
            try:
                application.target_fps = lag_saved_fps
            except Exception:
                pass
        lag_saved_fps = None
        if lag_sound_channel is not None:
            try:
                lag_sound_channel.stop()
            except Exception:
                pass
            lag_sound_channel = None

    def lag_assign_slingshots():
        riders = {id(rider.get('entity')) for rider in swing_riders}
        candidates = []
        if ball is not None:
            candidates.append(ball)
        candidates.extend(item['entity'] for item in extra_balls)
        candidates.extend(cat['entity'] for cat in cats)
        candidates.extend(peg for peg in fiery_pegs if getattr(peg, 'enabled', True))
        for entity in candidates:
            if entity is None or id(entity) in riders or not getattr(entity, 'enabled', True):
                continue
            anchor = (random.uniform(-4.0, 4.0), random.uniform(-2.8, 2.8))
            try:
                show_swing(entity, None, anchor)
                riders.add(id(entity))
            except Exception:
                continue

    def lag_spawn_entity_burst():
        entity_kind = random.choice(('ball', 'cat', 'peg', 'fire_peg', 'big_mario'))
        x, y = lag_random_position()
        if entity_kind == 'ball':
            nonlocal turn_ball_counter, turn_labels_enabled
            turn_ball_counter += 1
            turn_labels_enabled = True
            extra_balls.append(spawn_extra_ball_at(x, turn_ball_counter))
        elif entity_kind == 'cat':
            spawn_cat()
        elif entity_kind == 'peg':
            add_sabotage_peg()
        elif entity_kind == 'fire_peg':
            debug_add_fire_peg(x, y)
        elif entity_kind == 'big_mario':
            if sabotage_entity is not None:
                sabotage_entity.enabled = True
                sabotage_entity.x, sabotage_entity.y = x, y

    def lag_collect_all_orbs():
        nonlocal green_orb_active, red_orb_active, red_orb_consumed
        nonlocal fire_orb_active, orange_orb_active, lag_orb, lag_orb_label, lag_orb_active
        nonlocal lag_orb_consumed, lag_effect_active, lag_payload_next
        if green_orbs:
            for orb in list(green_orbs):
                destroy_orb(orb, green_orbs)
            green_orb_active = False
        if red_orbs:
            for orb in list(red_orbs):
                destroy_orb(orb, red_orbs)
            red_orb_active = False
            red_orb_consumed = True
            add_red_orb_pegs()
        if fire_orbs:
            for orb in list(fire_orbs):
                fire_x, fire_y = orb.x, orb.y
                destroy_orb(orb, fire_orbs)
                debug_add_fire_peg(fire_x, fire_y)
            fire_orb_active = False
        if orange_orbs:
            for orb in list(orange_orbs):
                destroy_orb(orb, orange_orbs)
            orange_orb_active = False
            corrupt_loaded_textures()
        if lag_orb_active and lag_orb is not None:
            destroy(lag_orb)
            destroy(lag_orb_label)
            lag_orb = None
            lag_orb_label = None
            lag_orb_active = False
            lag_orb_consumed = True
            lag_effect_active = True
            lag_payload_next = 1.0

    def lag_remove_ball(entity):
        nonlocal ball, extra_balls, pending_game_over
        if entity is ball:
            remove_ball_order_label(entity)
            release_entity_audio(entity)
            destroy(entity)
            ball = None
            clear_ball_afterimages()
        else:
            for extra in list(extra_balls):
                if extra['entity'] is entity:
                    remove_ball_order_label(entity)
                    release_entity_audio(entity)
                    destroy(entity)
                    extra_balls.remove(extra)
                    break
        state['lives'] -= 1
        if state['lives'] <= 0:
            state['game_over'] = True
            state['loss_score'] = state['score']
            pending_game_over = True

    def lag_split_balls():
        nonlocal ball, velocity, extra_balls, turn_ball_counter, turn_labels_enabled
        originals = []
        if ball is not None:
            originals.append((ball, velocity.x, velocity.y, True))
        originals.extend((item['entity'], item['velocity'].x, item['velocity'].y, False) for item in extra_balls)
        for entity, vx, vy, is_primary in originals:
            if entity is None or getattr(entity, 'enabled', False) is False:
                continue
            entity.scale *= .5
            if is_primary:
                entity.x += random.uniform(-.08, .08)
                entity.y += random.uniform(-.08, .08)
                velocity = Vec3(vx * .98, vy * .98, 0)
            else:
                item = next((candidate for candidate in extra_balls if candidate['entity'] is entity), None)
                if item is not None:
                    item['velocity'] = Vec3(vx * .98, vy * .98, 0)
            turn_ball_counter += 1
            turn_labels_enabled = True
            duplicate = spawn_extra_ball_at(entity.x + random.uniform(-.12, .12), turn_ball_counter)
            duplicate['entity'].y = entity.y + random.uniform(-.12, .12)
            duplicate['entity'].scale *= .5
            duplicate['velocity'] = Vec3(vx * .98 + random.uniform(-.8, .8), vy * .98, 0)
            extra_balls.append(duplicate)

    def lag_spawn_free_ball():
        nonlocal ball, velocity, turn_ball_counter, turn_labels_enabled
        x, _ = lag_random_position()
        turn_ball_counter += 1
        turn_labels_enabled = True
        if ball is None:
            spawn_ball_at(x, turn_ball_counter)
        else:
            extra_balls.append(spawn_extra_ball_at(x, turn_ball_counter))

    def begin_lag_payload():
        nonlocal lag_payload, lag_payload_remaining, lag_portal_pending, lag_portal_delay
        nonlocal lag_saved_fps, lag_sound_channel, lag_spawn_count, lag_spawn_timer
        stop_lag_payload()
        lag_payload = random.randint(1, 16)
        lag_payload_remaining = 1.0
        if lag_payload == 2:
            return
        if lag_payload == 3:
            try:
                lag_saved_fps = getattr(application, 'target_fps', 60) or 60
                application.target_fps = random.randint(2, 8)
            except Exception:
                lag_saved_fps = None
        elif lag_payload == 4:
            candidates = []
            if ball is not None:
                candidates.append(ball)
            candidates.extend(item['entity'] for item in extra_balls)
            candidates.extend(peg for peg in pegs if getattr(peg, 'enabled', True))
            candidates.extend(peg for peg in fiery_pegs if getattr(peg, 'enabled', True))
            candidates.extend(cat['entity'] for cat in cats if getattr(cat['entity'], 'enabled', True))
            if sabotage_entity is not None and getattr(sabotage_entity, 'enabled', False):
                candidates.append(sabotage_entity)
            for entity in random.sample(candidates, min(5, len(candidates))):
                entity.x, entity.y = lag_random_position()
            play_rate(pacer_sound, 1.5)
        elif lag_payload == 5:
            debug_add_fire_peg(*lag_random_position())
        elif lag_payload == 6:
            lag_spawn_free_ball()
        elif lag_payload == 7:
            hazards = [peg for peg in fiery_pegs if getattr(peg, 'enabled', True)]
            hazards += [item['entity'] for item in cats if getattr(item['entity'], 'enabled', True)]
            hazards.extend(green_orbs)
            hazards.extend(red_orbs)
            hazards.extend(fire_orbs)
            target = ball or (extra_balls[0]['entity'] if extra_balls else None)
            if target is not None and hazards:
                hazard = random.choice(hazards)
                hazard.x = max(-4.25, min(4.25, target.x + random.uniform(-1.0, 1.0)))
                hazard.y = max(-4.0, min(4.05, target.y + random.uniform(-1.0, 1.0)))
        elif lag_payload == 8:
            choices = [sound for sound in (
                pacer_sound, pacerlap_sound, ow_sound, pop_sound, gold_peg_sound,
                trampoline_sound, disappointment_sound, crash_sound,
            ) if sound is not None]
            if choices:
                lag_sound_channel = play_rate(random.choice(choices), 1.5)
        elif lag_payload == 9:
            lag_split_balls()
        elif lag_payload == 10:
            candidates = []
            if ball is not None:
                candidates.append(ball)
            candidates.extend(item['entity'] for item in extra_balls)
            if candidates:
                lag_remove_ball(random.choice(candidates))
        elif lag_payload == 11:
            blue = create_portal(*lag_random_position(), 'blue', forced=True)
            blue['forced'] = True
            lag_portal_pending = True
            lag_portal_delay = .5
        elif lag_payload == 12 and portals:
            random.choice(portals)['entity'].position = (*lag_random_position(), .12)
        elif lag_payload == 13:
            lag_spawn_count = 0
            lag_spawn_timer = .1
        elif lag_payload == 14:
            lag_assign_slingshots()
        elif lag_payload == 15:
            lag_collect_all_orbs()
        elif lag_payload == 16:
            start_visual_corruption()

    def update_lag_payload():
        nonlocal lag_payload, lag_payload_remaining, lag_payload_next, lag_saved_fps
        nonlocal lag_portal_pending, lag_portal_delay
        nonlocal lag_spawn_count, lag_spawn_timer
        if not lag_effect_active or not turn_active or pending_game_over:
            stop_lag_payload()
            return
        if lag_payload is None:
            lag_payload_next -= time.dt
            if lag_payload_next <= 0.0:
                begin_lag_payload()
            return
        lag_payload_remaining -= time.dt
        if lag_payload == 2:
            for entity in lag_entities():
                entity.x += random.randint(-15, 15) * .012
                entity.y += random.randint(-15, 15) * .012
        elif lag_payload == 13:
            lag_spawn_timer -= time.dt
            while lag_spawn_count < 10 and lag_spawn_timer <= 0.0:
                lag_spawn_entity_burst()
                lag_spawn_count += 1
                lag_spawn_timer += .1
        if lag_portal_pending:
            lag_portal_delay -= time.dt
            if lag_portal_delay <= 0.0:
                create_portal(*lag_random_position(), 'orange', forced=True)
                lag_portal_pending = False
        if lag_payload_remaining <= 0.0:
            clear_visual_corruption()
            lag_payload = None
            lag_payload_next = 1.0
            if lag_saved_fps is not None:
                try:
                    application.target_fps = lag_saved_fps
                except Exception:
                    pass
                lag_saved_fps = None

    def skip_shot():
        nonlocal ball, extra_balls, extra_ball_armed, extra_ball_cost
        nonlocal pot_active, shots_until_pot, trampoline_active, throws_until_trampoline
        nonlocal head_chasing
        if (ball is None and not extra_balls) or shop_open or pending_level_transition is not None:
            return
        play_crash_interrupt()
        if ball is not None:
            remove_ball_order_label(ball)
            release_entity_audio(ball)
            destroy(ball)
            ball = None
        for extra in extra_balls:
            remove_ball_order_label(extra['entity'])
            release_entity_audio(extra['entity'])
            destroy(extra['entity'])
        extra_balls = []
        if extra_ball_armed:
            state['pegcoins'] += extra_ball_cost
            extra_ball_armed = False
            extra_ball_cost = 0
        clear_ball_afterimages()
        head_chasing = False
        if trampoline_active:
            trampoline_active = False
            throws_until_trampoline = random.randint(1, 3)
            trampoline.enabled = False
            trampoline_label.enabled = False
        if pot_active:
            pot_active = False
            shots_until_pot = random.randint(1, 5)
            pot.enabled = False
            pot_label.enabled = False
        state['lives'] -= 1
        complete_turn()

    def forfeit_level_prompt():
        nonlocal ball, extra_balls, extra_ball_armed, extra_ball_cost
        if shop_open or pending_level_transition is not None or state.get('game_over'):
            return
        if int(state.get('pegcoins', 0)) < 50:
            play_overlap(fail_sound)
            return
        try:
            import tkinter as tk
            from tkinter import messagebox
            dialog_root = tk.Tk()
            dialog_root.withdraw()
            dialog_root.attributes('-topmost', True)
            dialog_root.update_idletasks()
            dialog_root.lift()
            dialog_root.focus_force()
            confirmed = messagebox.askyesno(
                "Skip level?",
                "Skip this level for 50 PegCoins?",
                parent=dialog_root,
            )
            dialog_root.destroy()
        except Exception:
            return
        if not confirmed:
            return
        state['pegcoins'] -= 50
        if ball is not None:
            remove_ball_order_label(ball)
            release_entity_audio(ball)
            destroy(ball)
            ball = None
        for extra in extra_balls:
            remove_ball_order_label(extra['entity'])
            release_entity_audio(extra['entity'])
            destroy(extra['entity'])
        extra_balls = []
        if extra_ball_armed:
            state['pegcoins'] += extra_ball_cost
            extra_ball_armed = False
            extra_ball_cost = 0
        clear_ball_afterimages()
        for peg in pegs:
            destroy(peg)
        pegs.clear()
        save()
        advance_level()

    def queue_announcement(sound, on_start=None):
        if sound is not None:
            announcement_queue.append((sound, on_start))
        elif on_start is not None:
            on_start()

    def update_audio_sequence():
        effect_channels[:] = [channel for channel in effect_channels if channel.get_busy()]
        if (announcement_channel is not None and not announcement_channel.get_busy()
                and not effect_channels and announcement_queue):
            sound, on_start = announcement_queue.pop(0)
            announcement_channel.play(sound)
            if on_start is not None:
                on_start()
        return bool(announcement_queue) or (
            announcement_channel is not None and announcement_channel.get_busy()
        )
    window.title = TITLE
    window.color = color.rgb32(48, 67, 92)
    window.size = (960, 720)
    try:
        window.always_on_top = True
    except Exception as exc:
        print(f'Poppin Heads always-on-top failed: {type(exc).__name__}: {exc}', flush=True)
    window.fps_counter.enabled = True
    try:
        window.fps_counter.parent = camera.ui
        window.fps_counter.enabled = True
        window.fps_counter.position = (-camera.aspect_ratio * .5 + .12, .47, -999)
        window.fps_counter.scale = .9
        window.fps_counter.color = color.white
    except Exception as exc:
        print(f'Poppin Heads FPS counter setup failed: {type(exc).__name__}: {exc}', flush=True)
    camera.orthographic = True
    camera.fov = 14.2
    camera.position = (0, 0, -20)
    camera.clip_plane_near = .1
    camera.clip_plane_far = 1000
    camera.rotation = (0, 0, 0)
    sprite_dir = Path(__file__).resolve().parent / 'assets' / 'poppin'
    sprite_textures = {}
    sprite_instances = []
    texture_corruption_backup = {}
    texture_corruption_current_images = {}
    texture_corruption_active = False
    texture_corruption_triggered = False
    visual_corruption_backup = None
    visual_corruption_triggered = False
    visual_corruption_active = False
    visual_corruption_layers = []
    visual_corruption_frame_counter = 0
    for sprite_name in ('mariopeg', 'marioball', 'mariofly', 'cat'):
        sprite_path = sprite_dir / f'{sprite_name}.png'
        texture = Texture(sprite_path, filtering='nearest')
        if texture._texture is None:
            raise RuntimeError(f'Could not load Poppin Heads sprite: {sprite_path}')
        sprite_textures[sprite_name] = texture
    try:
        from PIL import Image
        sprite_textures['memory_placeholder'] = Texture(
            Image.new('RGBA', (4, 4), (255, 255, 255, 255)), filtering='nearest'
        )
    except Exception:
        pass

    def attach_sprite(hitbox, texture_name, tint=None, scale=1):
        texture = sprite_textures.get(texture_name)
        if texture is None:
            return None
        aspect = texture.width / max(1, texture.height)
        hitbox.model = None
        hitbox.color = color.white
        sprite = Entity(parent=hitbox, model='quad', texture=texture,
                        scale=(aspect * scale, scale, 1), z=-.02,
                        color=tint or color.white, shader=unlit_shader,
                        double_sided=True)
        sprite.setAntialias(AntialiasAttrib.MNone)
        sprite_instances.append((sprite, texture_name))
        return sprite

    def corrupt_loaded_textures():
        nonlocal texture_corruption_active, texture_corruption_triggered
        try:
            from PIL import Image
            if texture_corruption_triggered:
                selected = random.sample(
                    list(texture_corruption_current_images),
                    min(5, len(texture_corruption_current_images)),
                )
            else:
                selected = random.sample(list(sprite_textures), min(5, len(sprite_textures)))
            for texture_name in selected:
                if texture_name in texture_corruption_current_images:
                    image = texture_corruption_current_images[texture_name].copy()
                    source_path = sprite_dir / f'{texture_name}.png'
                    original_bytes = source_path.read_bytes() if source_path.is_file() else b''
                else:
                    source_path = sprite_dir / f'{texture_name}.png'
                    if source_path.is_file():
                        original_bytes = source_path.read_bytes()
                    else:
                        generated = Image.new('RGBA', (4, 4), (255, 255, 255, 255))
                        generated_buffer = io.BytesIO()
                        generated.save(generated_buffer, format='PNG')
                        original_bytes = generated_buffer.getvalue()
                    image = Image.open(io.BytesIO(original_bytes)).convert('RGBA')
                original_texture = sprite_textures[texture_name]
                original_image = image.copy()
                if not texture_corruption_triggered:
                    texture_corruption_backup[texture_name] = (
                        original_texture, original_image.copy(), original_bytes
                    )
                rgba = bytearray(image.tobytes())
                corrupted_bytes = bytearray()
                for index in range(0, len(rgba), 4):
                    corrupted_bytes.extend(rgba[index:index + 3])
                total_bits = len(corrupted_bytes) * 8
                if total_bits > 1:
                    shift = random.randint(4, min(64, total_bits - 1))
                    value = int.from_bytes(corrupted_bytes, 'big')
                    mask = (1 << total_bits) - 1
                    value = ((value << shift) | (value >> (total_bits - shift))) & mask
                    corrupted_bytes = bytearray(value.to_bytes(len(corrupted_bytes), 'big'))
                for _ in range(10):
                    if len(corrupted_bytes) < 10:
                        break
                    start = random.randint(0, len(corrupted_bytes) - 10)
                    chunk = corrupted_bytes[start:start + 10]
                    bits = [(byte >> bit) & 1 for byte in chunk for bit in range(8)]
                    random.shuffle(bits)
                    for index in range(10):
                        rebuilt = 0
                        for bit in range(8):
                            rebuilt |= bits[index * 8 + bit] << bit
                        corrupted_bytes[start + index] = rebuilt
                output = bytearray()
                rgb_index = 0
                for alpha in rgba[3::4]:
                    output.extend(corrupted_bytes[rgb_index:rgb_index + 3])
                    output.append(alpha)
                    rgb_index += 3
                corrupted_image = Image.frombytes('RGBA', original_image.size, bytes(output))
                corrupted_texture = Texture(corrupted_image, filtering='nearest')
                texture_corruption_current_images[texture_name] = corrupted_image.copy()
                sprite_textures[texture_name] = corrupted_texture
                for sprite, attached_name in sprite_instances:
                    if attached_name == texture_name:
                        sprite.texture = corrupted_texture
            texture_corruption_triggered = bool(texture_corruption_backup)
            texture_corruption_active = bool(texture_corruption_backup)
        except Exception as exc:
            print(f'Poppin Heads texture corruption failed: {type(exc).__name__}: {exc}', flush=True)

    def restore_corrupted_textures():
        nonlocal texture_corruption_active, texture_corruption_triggered
        for texture_name, backup in list(texture_corruption_backup.items()):
            original_texture = backup[0]
            sprite_textures[texture_name] = original_texture
            for sprite, attached_name in sprite_instances:
                if attached_name == texture_name:
                    sprite.texture = original_texture
        texture_corruption_backup.clear()
        texture_corruption_current_images.clear()
        texture_corruption_active = False
        texture_corruption_triggered = False

    def start_visual_corruption():
        nonlocal visual_corruption_backup, visual_corruption_triggered, visual_corruption_active, visual_corruption_frame_counter
        if visual_corruption_active:
            return
        if not visual_corruption_triggered:
            visual_corruption_triggered = True
            visual_corruption_backup = {
                'camera_shader': camera.shader,
            }
        visual_corruption_active = True
        visual_corruption_frame_counter = 0
        camera.shader = framebuffer_corruption_shader
        camera.set_shader_input('framebuffer_size', (window.size[0], window.size[1]))
        camera.set_shader_input('corruption_seed', random.random() * 10000.0)

    def update_visual_corruption():
        nonlocal visual_corruption_frame_counter
        if not visual_corruption_active:
            return
        visual_corruption_frame_counter += 1
        if visual_corruption_frame_counter < visual_corruption_update_interval:
            return
        visual_corruption_frame_counter = 0
        camera.set_shader_input('corruption_seed', random.random() * 10000.0)

    def clear_visual_corruption():
        nonlocal visual_corruption_active
        if not visual_corruption_active:
            return
        previous_shader = visual_corruption_backup.get('camera_shader') if visual_corruption_backup else None
        if previous_shader is not None:
            camera.shader = previous_shader
        else:
            filter_manager = getattr(camera, 'filter_manager', None)
            if filter_manager is not None:
                try:
                    filter_manager.cleanup()
                except Exception:
                    pass
            camera.filter_manager = None
            camera.filter_quad = None
            camera.render_texture = None
            camera.depth_texture = None
            camera._shader = None
        visual_corruption_active = False

    def stop_visual_corruption():
        nonlocal visual_corruption_backup, visual_corruption_triggered, visual_corruption_active, visual_corruption_layers, visual_corruption_frame_counter
        clear_visual_corruption()
        visual_corruption_layers = []
        visual_corruption_backup = None
        visual_corruption_triggered = False
        visual_corruption_frame_counter = 0


    def hide_hitbox_render(hitbox):
        hitbox.hitbox_shape = 'sphere'
    if DirectionalLight is not None:
        DirectionalLight(rotation=(35, -35, 35), y=8)
        AmbientLight(color=color.rgba32(190, 210, 235, 180))
    state_path = Path(autosave_path) if autosave_path else None
    state = {
        'version': 5, 'level': 1, 'lives': 26, 'score': 0,
        'pegcoins': max(0, int(initial_pegcoins)), 'pot_width': 2.4,
        'gold_chance': .15,
        'portal_gun': False,
        'hunter': False,
        'move_history': [], 'sabotage': None, 'shot_number': 0,
    }
    if state_path and state_path.is_file():
        try:
            loaded = read_poppin_save(state_path)
            if int(loaded.get('version', 0)) < 2:
                loaded['lives'] = 26
            if int(loaded.get('version', 0)) < 4:
                loaded['pot_width'] = max(2.4, float(loaded.get('pot_width', 1.35)))
            if not isinstance(loaded.get('move_history'), list):
                loaded['move_history'] = []
            loaded['version'] = 5
            state.update({key: loaded.get(key, value) for key, value in state.items()})
        except (OSError, ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError,
                EOFError, pickle.PickleError, zlib.error):
            pass
    state['pegcoins'] = max(0, int(initial_pegcoins))
    board = Entity(parent=scene, model='quad', scale=(10, 13), color=color.rgb32(195, 225, 247), z=.35,
                   shader=unlit_shader)
    board_top = Entity(parent=scene, model='quad', scale=(9.96, 3.3), y=4.85,
                       color=color.rgb32(218, 237, 250), z=.34, shader=unlit_shader)
    header = Text(text='', origin=(0, 0), y=.47, scale=1.05, color=color.rgb32(35, 55, 80), z=-2)
    slime_notice = Text(parent=camera.ui, text='Uh-oh! Your ball is slimy! Try to get past that!', origin=(0, 0),
                        y=.36, scale=.78, color=color.rgb32(112, 28, 42), z=2,
                        always_on_top=True)
    slime_notice.enabled = False
    lag_notice = Text(parent=camera.ui, text="Uh-oh! Everything's lagging!", origin=(0, 0),
                      y=.36, scale=.82, color=color.rgb32(112, 28, 42), z=2,
                      always_on_top=True)
    lag_notice.enabled = False
    history_text = Text(text='', origin=(-.5, .5), x=-4.82, y=-.18, scale=.42,
                        color=color.rgb32(35, 55, 80), z=-2)
    hint = Text(text='Click anywhere on the board to throw', origin=(0, 0), y=-.47, scale=.72,
                color=color.rgb32(70, 95, 120), z=-2)
    skip_button = Button(parent=camera.ui, text='SKIP!', scale=(.18, .075), y=-.43, z=1,
                         color=color.rgb32(220, 85, 75), text_color=color.white,
                         highlight_color=color.rgb32(240, 110, 95), pressed_color=color.rgb32(190, 55, 50),
                         on_click=skip_shot)
    skip_button.enabled = False
    debug_mode = False
    debug_selected = 'normal_peg'
    debug_palette = []
    debug_entities = []
    debug_hotkey_latched = False
    debug_banner = Text(parent=camera.ui, text='DEBUG PLACEMENT', origin=(0, 0), y=.47, z=2,
                        scale=.72, color=color.rgb32(255, 235, 105))
    debug_banner.enabled = False
    debug_kinds = (
        ('normal_peg', 'Peg'), ('gold_peg', 'Gold'), ('burning_peg', 'Fire'),
        ('green_orb', 'Green orb'), ('red_orb', 'Red orb'), ('lag_orb', 'Lag orb'), ('purple_orb', 'Purple orb'), ('orange_orb', 'Orange orb'),
        ('blue_orb', 'Blue orb'), ('extra_life_pot', 'Life pot'),
        ('trampoline', 'Trampoline'), ('cat_pad', 'Cat pad'),
        ('rope', 'Slingshot'),
    )
    for index, (kind, label) in enumerate(debug_kinds):
        debug_button = Button(parent=camera.ui, text=label, scale=(.105, .045),
                              x=-.47 + (index % 5) * .235,
                              y=.405 - (index // 5) * .06, z=1,
                              color=color.rgb32(48, 83, 120), text_color=color.white,
                              highlight_color=color.rgb32(75, 120, 165),
                              pressed_color=color.rgb32(104, 170, 225),
                              on_click=lambda kind=kind: set_debug_selection(kind))
        debug_button.debug_kind = kind
        debug_button.enabled = False
        debug_palette.append(debug_button)
    aim = Entity(parent=scene, model='cube', scale=(.08, .52, .08), color=color.rgb32(45, 125, 215), z=0,
                 shader=unlit_shader)
    launcher = Entity(parent=scene, model='sphere', scale=.38, color=color.rgb32(75, 130, 205),
                      x=0, y=5.12, z=0, shader=unlit_shader)
    trajectory_dots = [Entity(parent=scene, model='sphere', scale=.075, color=color.rgb32(65, 125, 205),
                              z=0, shader=unlit_shader) for _ in range(22)]
    pot = Entity(parent=scene, model='cube', scale=(float(state['pot_width']), .22, .2), color=color.rgb32(65, 185, 110), y=-5.7,
                 z=0, shader=unlit_shader)
    pot_highlight = Entity(parent=pot, model='quad', scale=(.92, .22), y=.32, z=-.56,
                           color=color.rgba32(225, 255, 235, 115), shader=unlit_shader)
    pot_shadow = Entity(parent=pot, model='quad', scale=(.96, .18), y=-.32, z=-.56,
                        color=color.rgba32(15, 80, 45, 105), shader=unlit_shader)
    pot_label = Text(parent=scene, text='EXTRA LIFE!', origin=(0, 0), x=0, y=-5.7,
                     scale=6.5, color=color.black, z=-.3, always_on_top=True)
    trampoline = Entity(parent=scene, model='cube', scale=(2.8, .24, .2),
                        color=color.rgb32(127, 255, 212), y=-5.42, z=0,
                        shader=unlit_shader)
    trampoline_highlight = Entity(parent=trampoline, model='quad', scale=(.94, .24), y=.32, z=-.56,
                                  color=color.rgba32(240, 255, 252, 125), shader=unlit_shader)
    trampoline_shadow = Entity(parent=trampoline, model='quad', scale=(.97, .19), y=-.32, z=-.56,
                               color=color.rgba32(25, 115, 105, 110), shader=unlit_shader)
    trampoline_label = Text(parent=scene, text='TRAMPOLINE!', origin=(0, 0), x=0, y=-5.42,
                            scale=4.3, color=color.black, z=-.3, always_on_top=True)
    cat_pad = Entity(parent=scene, model='cube', scale=(3.8, .24, .2),
                     color=color.rgb32(35, 105, 185), y=-5.72, z=.16,
                     shader=unlit_shader)
    cat_pad_highlight = Entity(parent=cat_pad, model='quad', scale=(.94, .24), y=.32, z=-.56,
                               color=color.rgba32(170, 225, 255, 125), shader=unlit_shader)
    cat_pad_shadow = Entity(parent=cat_pad, model='quad', scale=(.97, .19), y=-.32, z=-.56,
                            color=color.rgba32(15, 45, 105, 110), shader=unlit_shader)
    cat_pad_label = Text(parent=scene, text='SPAWN CATS NEXT ROUND', origin=(0, 0), x=0, y=-5.72,
                         scale=2.6, color=color.white, z=-.3, always_on_top=True)
    cat_pad.enabled = False
    cat_pad_label.enabled = False
    green_orb = Entity(parent=scene, model='sphere', scale=.5, color=color.rgb32(80, 235, 125),
                       x=0, y=0, z=0, shader=unlit_shader)
    red_orb = Entity(parent=scene, model='sphere', scale=.78, color=color.rgb32(235, 70, 75),
                     x=0, y=0, z=0, shader=unlit_shader)
    fire_orb = Entity(parent=scene, model='sphere', scale=.9, color=color.rgb32(150, 45, 215),
                      x=0, y=0, z=0, shader=unlit_shader)
    orange_orb = Entity(parent=scene, model='sphere', scale=1.0, color=color.rgb32(245, 135, 35),
                        x=0, y=0, z=0, shader=unlit_shader)
    green_orb_label = Text(parent=scene, text='BOUNCE!', origin=(0, 0), scale=.45,
                           color=color.black, z=-.3, always_on_top=True)
    red_orb_label = Text(parent=scene, text='MORE PEGS!', origin=(0, 0), scale=.4,
                         color=color.white, z=-.3, always_on_top=True)
    lag_orb = Entity(parent=scene, model='sphere', scale=1.56, color=color.rgb32(248, 220, 48),
                     x=0, y=0, z=.01, shader=unlit_shader)
    lag_orb_label = Text(parent=scene, text='LAG!', origin=(0, 0), scale=3.8,
                         color=color.rgb32(70, 48, 10), z=-.3, always_on_top=True)
    fire_orb_label = Text(parent=scene, text="BURNIN' PEG!", origin=(0, 0), scale=4.0,
                          color=color.white, z=-.3, always_on_top=True)
    orange_orb_label = Text(parent=scene, text='CORRUPT!', origin=(0, 0), scale=4.0,
                            color=color.black, z=-.3, always_on_top=True)
    green_orb.enabled = False
    red_orb.enabled = False
    lag_orb.enabled = False
    fire_orb.enabled = False
    orange_orb.enabled = False
    green_orb_label.enabled = False
    red_orb_label.enabled = False
    lag_orb_label.enabled = False
    fire_orb_label.enabled = False
    orange_orb_label.enabled = False
    green_orbs = []
    red_orbs = []
    fire_orbs = []
    orange_orbs = []

    def spawn_orb(orb_kind, x, y):
        settings = {
            'green_orb': (.5, color.rgb32(80, 235, 125), 'SLINGSHOT!', 4.2, color.black),
            'red_orb': (.78, color.rgb32(235, 70, 75), 'MORE PEGS!', 3.8, color.white),
            'fire_orb': (.9, color.rgb32(150, 45, 215), "BURNIN' PEG!", 4.0, color.white),
            'orange_orb': (1.0, color.rgb32(245, 135, 35), 'CORRUPT!', 4.0, color.black),
        }
        scale, orb_color, label_text, label_scale, label_color = settings[orb_kind]
        orb = Entity(parent=scene, model='sphere', scale=scale, color=orb_color,
                     x=x, y=y, z=0, shader=unlit_shader)
        orb.label = Text(parent=scene, text=label_text, origin=(0, 0), x=x, y=y,
                         scale=label_scale, color=label_color, z=-.3, always_on_top=True)
        orb.orb_kind = orb_kind
        if orb_kind == 'green_orb':
            green_orbs.append(orb)
        elif orb_kind == 'red_orb':
            red_orbs.append(orb)
        elif orb_kind == 'orange_orb':
            orange_orbs.append(orb)
        else:
            fire_orbs.append(orb)
        return orb

    def destroy_orb(orb, group):
        if orb is None:
            return
        label = getattr(orb, 'label', None)
        if label is not None:
            destroy(label)
        destroy(orb)
        try:
            group.remove(orb)
        except ValueError:
            pass

    destroy(green_orb)
    destroy(red_orb)
    destroy(fire_orb)
    destroy(orange_orb)
    destroy(green_orb_label)
    destroy(red_orb_label)
    destroy(fire_orb_label)
    destroy(orange_orb_label)
    swing_entities = []
    swing_positions = []
    swing_riders = []
    ball_channel_index = 0
    cat_channel_index = 0
    lives_bg = Entity(parent=scene, model='quad', scale=(2.1, .14), x=-3.72, y=.42,
                      color=color.rgb32(180, 205, 225), z=-2, shader=unlit_shader)
    lives_fill = Entity(parent=scene, model='quad', scale=(2.1, .14), x=-3.72, y=.42,
                        color=color.rgb32(55, 175, 100), z=-2, shader=unlit_shader)
    level_bg = Entity(parent=scene, model='quad', scale=(2.1, .14), x=3.72, y=.42,
                      color=color.rgb32(180, 205, 225), z=-2, shader=unlit_shader)
    level_fill = Entity(parent=scene, model='quad', scale=(2.1, .14), x=3.72, y=.42,
                        color=color.rgb32(55, 125, 220), z=-2, shader=unlit_shader)
    lives_label = Text(text='Lives', origin=(-.5, 0), x=-4.75, y=.53, scale=.62, color=color.rgb32(45, 70, 95), z=-2)
    level_label = Text(text='Board', origin=(.5, 0), x=4.75, y=.53, scale=.62, color=color.rgb32(45, 70, 95), z=-2)
    pegs = []
    ball = None
    extra_ball_armed = False
    extra_ball_cost = 0
    extra_ball_aim_x = 0.0
    extra_balls = []
    turn_active = False
    turn_ball_counter = 0
    turn_labels_enabled = False
    ball_order_labels = []
    ball_afterimages = []
    ball_trail_positions = []
    velocity = Vec3(0, 0, 0)
    pot_direction = 1
    shots_until_pot = random.randint(1, 5)
    pot_active = False
    trampoline_active = False
    trampoline_direction = 1
    trampoline_behavior = 'roam'
    trampoline_behavior_timer = 0.0
    throws_until_trampoline = random.randint(1, 3)
    throws_until_green_orb = random.randint(1, 3)
    throws_until_red_orb = random.randint(1, 3)
    throws_until_lag_orb = random.randint(1, 3)
    throws_until_fire_orb = random.randint(1, 5)
    throws_until_orange_orb = random.randint(1, 5)
    green_orb_active = False
    red_orb_active = False
    red_orb_consumed = False
    lag_orb_active = False
    lag_orb_consumed = False
    lag_effect_active = False
    fire_orb_active = False
    orange_orb_active = False
    fiery_pegs = []
    cats_forced_next_round = False
    cats_active_round = False
    cat_pad_active = False
    throws_until_cat_pad = random.randint(1, 3)
    cat_pad_waiting = False
    cat_pad_channel = None
    cat_pad_consumed = False
    cats = []
    cat_spawn_timer = 0.0
    portals = []
    portal_next_kind = 'blue'
    portal_drag = None
    portal_channel_index = 0
    swing_active = False
    trampoline.enabled = False
    trampoline_label.enabled = False
    shot_number = int(state.get('shot_number', 0))
    ball_hit_count = 0
    level_start_peg_count = 0
    board_full_at_shot = False
    first_hit_clear_awarded = False
    round_elapsed = 0.0
    shot_elapsed = 0.0
    shop_open = False
    shop_entities = []
    pending_level_transition = None
    pending_game_over = False
    sabotage_entity = None
    sabotage_sprite = None
    sabotage_velocity = Vec3(0, 0, 0)
    sabotage_active = True
    sabotage_sound_suppressed = False
    head_chasing = False
    board_full_at_shot = False
    move_popped = 0
    slimy_stuck_remaining = 0.0
    slimy_stuck_x = 0.0
    slimy_stuck_y = 0.0
    slimy_stuck_direction = 1.0
    slimy_stuck_angle = 0.0
    slimy_stuck_pop = False
    slimy_stuck_peg = None
    lag_payload = None
    lag_payload_remaining = 0.0
    lag_payload_next = 1.0
    lag_spawn_count = 0
    lag_spawn_timer = 0.0
    lag_saved_fps = None
    lag_portal_pending = False
    lag_portal_delay = 0.0
    lag_sound_channel = None

    def debug_world_position():
        pointer = app.win.get_pointer(0)
        width = max(1, int(app.win.get_x_size()))
        height = max(1, int(app.win.get_y_size()))
        normalized_x = (2.0 * float(pointer.get_x()) / width) - 1.0
        normalized_y = 1.0 - (2.0 * float(pointer.get_y()) / height)
        return normalized_x * camera.fov * camera.aspect_ratio * .5, normalized_y * camera.fov * .5

    def portal_for_entity(candidate):
        while candidate is not None:
            for portal in portals:
                if candidate is portal['entity']:
                    return portal
            candidate = getattr(candidate, 'parent', None)
        return None

    def portal_partner(portal):
        if portal.get('pair_id') is None:
            return None
        other_kind = 'orange' if portal['kind'] == 'blue' else 'blue'
        for candidate in portals:
            if candidate is not portal and candidate['kind'] == other_kind and candidate.get('pair_id') == portal['pair_id']:
                return candidate
        return None

    def create_portal(x, y, kind, forced=False):
        nonlocal portal_channel_index
        portal_color = color.rgb32(45, 135, 255) if kind == 'blue' else color.rgb32(255, 135, 35)
        outer = Entity(parent=scene, model='quad', scale=(.76, 1.05), x=x, y=y, z=.12,
                       collider='box',
                       color=portal_color, shader=unlit_shader)
        Entity(parent=outer, model='quad', scale=(.68, .88), z=-.02, collider='box',
               color=color.rgb32(15, 25, 40), shader=unlit_shader)
        pair_id = None
        if kind == 'blue':
            pair_id = max((portal.get('pair_id') or 0 for portal in portals), default=0) + 1
            unpaired_orange = next((item for item in reversed(portals)
                                    if item['kind'] == 'orange' and item.get('pair_id') is None), None)
            if unpaired_orange is not None:
                pair_id = unpaired_orange['pair_id'] = pair_id
        else:
            unpaired_blue = next((item for item in reversed(portals)
                                  if item['kind'] == 'blue' and item.get('pair_id') is not None
                                  and portal_partner(item) is None), None)
            if unpaired_blue is not None:
                pair_id = unpaired_blue['pair_id']
        portal = {'entity': outer, 'kind': kind, 'pair_id': pair_id, 'forced': bool(forced)}
        channel = None
        if pygame.mixer.get_init():
            channel_index = 32 + portal_channel_index
            portal_channel_index += 1
            if channel_index >= pygame.mixer.get_num_channels():
                pygame.mixer.set_num_channels(channel_index + 1)
            channel = pygame.mixer.Channel(channel_index)
        portal['sound_channel'] = channel
        opening_sound = portal_blue_sound if kind == 'blue' else portal_orange_sound
        if channel is not None and opening_sound is not None:
            channel.play(opening_sound)
        portals.append(portal)
        return portal

    def remove_portal(portal):
        if portal in portals:
            portals.remove(portal)
        channel = portal.get('sound_channel')
        if channel is not None:
            if portal_close_sound is not None:
                channel.play(portal_close_sound)
            else:
                channel.stop()
        portal['sound_channel'] = None
        destroy(portal['entity'])

    def update_portal_drag():
        nonlocal portal_drag
        if portal_drag is None:
            return
        try:
            if portal_drag.get('entity') is None or portal_drag['entity'].enabled is False:
                portal_drag = None
                return
        except Exception:
            portal_drag = None
            return
        if not held_keys['left mouse']:
            portal_drag = None
            return
        x, y = debug_world_position()
        portal_drag['entity'].x = x
        portal_drag['entity'].y = y

    def teleport_entity(entity, velocity_ref=None):
        if entity is None or (not state.get('portal_gun') and not any(
                portal.get('forced') and portal_partner(portal) is not None for portal in portals
        )):
            return False
        cooldown = float(getattr(entity, '_portal_cooldown', 0.0))
        if cooldown > 0.0:
            entity._portal_cooldown = max(0.0, cooldown - time.dt)
            return False
        for portal in list(portals):
            if not state.get('portal_gun') and not portal.get('forced'):
                continue
            partner = portal_partner(portal)
            if partner is None:
                continue
            radius = max(.34, float(portal['entity'].scale_x) * .50)
            if math.hypot(entity.x - portal['entity'].x, entity.y - portal['entity'].y) > radius:
                continue
            entity.x = partner['entity'].x
            entity.y = partner['entity'].y
            entity.z = partner['entity'].z - .02
            entity._portal_cooldown = .24
            source_channel = portal.get('sound_channel')
            if source_channel is not None and portal_teleport_sound is not None:
                source_channel.play(portal_teleport_sound)
            if velocity_ref is not None:
                velocity_ref.x *= .98
                velocity_ref.y *= .98
            return True
        return False

    def debug_add_peg(x, y, gold=False):
        peg = Entity(parent=scene, model='sphere', scale=.31 if gold else .28,
                     x=x, y=y, z=0, color=color.rgba32(0, 0, 0, 0), shader=unlit_shader)
        peg.gold = gold
        peg.slime_glob = False
        peg.sprite = attach_sprite(peg, 'mariopeg', color.rgb32(246, 190, 70) if gold else color.white, scale=3.0)
        hide_hitbox_render(peg)
        peg.roam_velocity = Vec3(0, 0, 0)
        peg.roam_target = Vec3(x, y, 0)
        peg.fleeing = False
        pegs.append(peg)
        debug_entities.append(peg)

    def debug_add_fire_peg(x, y):
        fiery_peg = Entity(parent=scene, model='sphere', scale=.28,
                           color=color.rgb32(205, 45, 45), x=x, y=y, z=.02,
                           shader=unlit_shader)
        fiery_peg.sprite = attach_sprite(fiery_peg, 'mariopeg', color.rgb32(220, 55, 55), scale=3.0)
        hide_hitbox_render(fiery_peg)
        fiery_peg.smoke = [
            Entity(parent=fiery_peg, model='sphere', scale=.18 + index * .04,
                   color=color.rgba32(215, 215, 215, 225 - index * 30),
                   x=(index - 1) * .16, y=.55 + index * .22, z=-.08,
                   shader=unlit_shader)
            for index in range(5)
        ]
        fiery_peg.smoke_phase = 0.0
        fiery_peg.velocity = Vec3(0, 0, 0)
        fiery_peg.sling_launch_remaining = 0.0
        fiery_pegs.append(fiery_peg)
        debug_entities.append(fiery_peg)

    def debug_add_orb(x, y, orb_kind):
        nonlocal green_orb_active, red_orb_active, lag_orb_active, fire_orb_active, orange_orb_active
        orb_colors = {
            'green_orb': color.rgb32(80, 235, 125),
            'red_orb': color.rgb32(235, 70, 75),
            'lag_orb': color.rgb32(248, 220, 48),
            'purple_orb': color.rgb32(150, 45, 215),
            'orange_orb': color.rgb32(245, 135, 35),
            'blue_orb': color.rgb32(70, 155, 245),
        }
        if orb_kind == 'green_orb':
            spawn_orb('green_orb', x, y)
            green_orb_active = True
            return
        if orb_kind == 'red_orb':
            spawn_orb('red_orb', x, y)
            red_orb_active = True
            return
        if orb_kind == 'lag_orb' and not lag_orb_active and not lag_orb_consumed:
            lag_orb.x, lag_orb.y = x, y
            lag_orb_active = True
            lag_orb.enabled = True
            lag_orb_label.x, lag_orb_label.y = x, y
            lag_orb_label.enabled = True
            return
        if orb_kind == 'purple_orb':
            spawn_orb('fire_orb', x, y)
            fire_orb_active = True
            return
        if orb_kind == 'orange_orb':
            spawn_orb('orange_orb', x, y)
            orange_orb_active = True
            return
        orb = Entity(parent=scene, model='sphere', scale=1.56 if orb_kind == 'lag_orb' else (.72 if orb_kind == 'red_orb' else .58),
                     x=x, y=y, z=.01, color=orb_colors.get(orb_kind, color.white),
                     shader=unlit_shader)
        debug_entities.append(orb)

    def debug_add_pad(x, y, pad_kind):
        nonlocal pot_active
        if pad_kind == 'extra_life_pot' and not pot_active:
            pot.x, pot.y = x, y
            pot_active = True
            pot.enabled = True
            pot_label.x, pot_label.y = x, y
            pot_label.enabled = True
            return
        is_trampoline = pad_kind == 'trampoline'
        pad = Entity(parent=scene, model='cube', scale=(2.8 if is_trampoline else 3.8, .24, .2),
                     x=x, y=y, z=.04,
                     color=color.rgb32(127, 255, 212) if is_trampoline else color.rgb32(35, 105, 185),
                     shader=unlit_shader)
        debug_entities.append(pad)
        Text(parent=pad, text='TRAMPOLINE!' if is_trampoline else 'SPAWN CATS NEXT ROUND',
             origin=(0, 0), y=.05, scale=.18 if is_trampoline else .12,
             color=color.black if is_trampoline else color.white, always_on_top=True)

    def debug_add_rope(x, y):
        rope = Entity(parent=scene, model='cube', scale=(.11, 1.35, .06),
                      x=x, y=y + .78, z=.02, color=color.rgb32(75, 55, 40), shader=unlit_shader)
        plank = Entity(parent=scene, model='cube', scale=(1.85, .14, .12),
                       x=x, y=y + 1.48, z=.01, color=color.rgb32(160, 100, 45), shader=unlit_shader)
        swing_entities.extend((rope, plank))
        swing_riders.append({
            'entity': None, 'anchor_x': x, 'anchor_y': y, 'rope': rope, 'plank': plank,
            'elapsed': 0.0, 'launch_x': 1.0, 'launch_force': 5.0, 'sway_amplitude': .7,
            'launch_y': 5.1, 'stretch_duration': .8, 'released': True, 'cooldown': 0.0,
            'wander_phase': random.uniform(0.0, math.tau),
            'sway_angle': 0.0, 'sway_velocity': 0.0, 'queue': [],
            'sound_channel': None,
        })
        debug_entities.extend((rope, plank))

    def debug_place_selected():
        x, y = debug_world_position()
        if debug_selected == 'normal_peg':
            debug_add_peg(x, y, False)
        elif debug_selected == 'gold_peg':
            debug_add_peg(x, y, True)
        elif debug_selected == 'burning_peg':
            debug_add_fire_peg(x, y)
        elif debug_selected in ('green_orb', 'red_orb', 'lag_orb', 'purple_orb', 'orange_orb', 'blue_orb'):
            debug_add_orb(x, y, debug_selected)
        elif debug_selected in ('extra_life_pot', 'trampoline', 'cat_pad'):
            debug_add_pad(x, y, debug_selected)
        elif debug_selected == 'rope':
            debug_add_rope(x, y)

    def set_debug_selection(kind):
        nonlocal debug_selected
        debug_selected = kind
        for button in debug_palette:
            button.color = color.rgb32(104, 170, 225) if getattr(button, 'debug_kind', '') == kind else color.rgb32(48, 83, 120)

    def set_debug_mode(enabled):
        nonlocal debug_mode
        debug_mode = bool(enabled)
        for button in debug_palette:
            button.enabled = debug_mode
        debug_banner.enabled = debug_mode
        hint.text = 'DEBUG PLACEMENT: choose an item, then click the board' if debug_mode else 'Click anywhere on the board to throw'

    def save():
        if state_path:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            write_poppin_save(state_path, state)

    def clear_ball_afterimages():
        nonlocal ball_afterimages, ball_trail_positions
        for afterimage in ball_afterimages:
            destroy(afterimage)
        ball_afterimages = []
        ball_trail_positions = []

    def update_history_text():
        lines = ['Recent moves']
        for move in state.get('move_history', [])[-6:][::-1]:
            lines.append(
                f"{move.get('shot', '?')}: {move.get('popped', 0)} pops"
                f"  score {move.get('score', 0)}"
            )
        history_text.text = '\n'.join(lines)

    def build_level():
        nonlocal pegs, ball, shots_until_pot, pot_active, round_elapsed, ball_hit_count
        nonlocal extra_balls, extra_ball_armed, extra_ball_cost, turn_active
        nonlocal turn_ball_counter, turn_labels_enabled
        nonlocal throws_until_green_orb, throws_until_red_orb, throws_until_lag_orb, throws_until_fire_orb, throws_until_orange_orb, green_orb_active, red_orb_active, lag_orb, lag_orb_label, lag_orb_active, lag_orb_consumed, lag_effect_active, red_orb_consumed, fire_orb_active, orange_orb_active, swing_active, swing_entities, swing_positions, swing_riders
        nonlocal level_start_peg_count, board_full_at_shot, first_hit_clear_awarded
        nonlocal sabotage_entity, sabotage_sprite, sabotage_velocity, sabotage_target, sabotage_active, sabotage_sound_suppressed, head_chasing, trampoline_active, throws_until_trampoline, cats, cat_spawn_timer, fiery_pegs, cats_forced_next_round, cats_active_round, cat_pad_active, throws_until_cat_pad, cat_pad_waiting, cat_pad_channel, cat_pad_consumed
        nonlocal slimy_stuck_remaining, slimy_stuck_x, slimy_stuck_y, slimy_stuck_direction, slimy_stuck_angle, slimy_stuck_pop, slimy_stuck_peg, portals, portal_next_kind, portal_drag
        nonlocal lag_payload, lag_payload_remaining, lag_payload_next, lag_saved_fps, lag_portal_pending, lag_portal_delay
        for peg in pegs:
            destroy(peg)
        clear_ball_afterimages()
        for extra in extra_balls:
            release_entity_audio(extra['entity'])
            destroy(extra['entity'])
        extra_balls = []
        extra_ball_armed = False
        extra_ball_cost = 0
        turn_active = False
        turn_ball_counter = 0
        turn_labels_enabled = False
        clear_ball_order_labels()
        if sabotage_entity is not None:
            destroy(sabotage_entity)
            sabotage_entity = None
            sabotage_sprite = None
        if sabotage_channel is not None:
            sabotage_channel.stop()
        sabotage_active = True
        sabotage_sound_suppressed = False
        stop_lag_payload()
        stop_visual_corruption()
        restore_corrupted_textures()
        lag_payload_next = 1.0
        lag_notice.enabled = False
        head_chasing = False
        slimy_stuck_remaining = 0.0
        slimy_stuck_peg = None
        trampoline.enabled = False
        trampoline_label.enabled = False
        cat_pad.enabled = False
        cat_pad_label.enabled = False
        for orb in list(green_orbs):
            destroy_orb(orb, green_orbs)
        for orb in list(red_orbs):
            destroy_orb(orb, red_orbs)
        if lag_orb is None:
            lag_orb = Entity(parent=scene, model='sphere', scale=1.56,
                             color=color.rgb32(248, 220, 48), x=0, y=0, z=.01,
                             shader=unlit_shader)
            lag_orb_label = Text(parent=scene, text='LAG!', origin=(0, 0), scale=3.8,
                                 color=color.rgb32(70, 48, 10), z=-.3,
                                 always_on_top=True)
        lag_orb.enabled = False
        for orb in list(fire_orbs):
            destroy_orb(orb, fire_orbs)
        for orb in list(orange_orbs):
            destroy_orb(orb, orange_orbs)
        lag_orb_label.enabled = False
        for fiery_peg in fiery_pegs:
            destroy(fiery_peg)
        fiery_pegs = []
        for cat in cats:
            if cat.get('meow_channel') is not None:
                cat['meow_channel'].stop()
                cat['meow_channel'] = None
            destroy(cat['entity'])
        cats = []
        cat_spawn_timer = 0.0
        fire_orb_active = False
        throws_until_fire_orb = random.randint(1, 5)
        orange_orb_active = False
        throws_until_orange_orb = random.randint(1, 5)
        for swing_entity in swing_entities:
            destroy(swing_entity)
        for rider in swing_riders:
            if rider.get('sound_channel') is not None:
                rider['sound_channel'].stop()
                rider['sound_channel'] = None
        swing_entities = []
        swing_positions = []
        swing_riders = []
        swing_active = False
        for portal in portals:
            if portal.get('sound_channel') is not None:
                portal['sound_channel'].stop()
                portal['sound_channel'] = None
            destroy(portal['entity'])
        portals = []
        portal_drag = None
        portal_next_kind = 'blue'
        pegs = []
        columns = 4
        rows = 2
        for row in range(rows):
            for col in range(columns):
                is_gold = random.random() < max(.05, min(.45, float(state['gold_chance'])))
                peg = Entity(parent=scene, model='sphere', scale=.31 if is_gold else .28,
                             x=(col - 1.5) * 1.35 + (.25 if row % 2 else -.25),
                             y=2.65 - row * 1.25, z=0,
                             color=color.rgba32(0, 0, 0, 0),
                             shader=unlit_shader)
                peg.gold = peg.color == color.gold
                peg.gold = is_gold
                peg.sprite = attach_sprite(peg, 'mariopeg', color.rgb32(246, 190, 70) if is_gold else color.white, scale=3.0)
                hide_hitbox_render(peg)
                peg.roam_velocity = Vec3(random.uniform(-1.8, 1.8), random.uniform(-1.8, 1.8), 0)
                peg.roam_target = Vec3(random.uniform(-4.25, 4.25), random.uniform(-4.0, 4.0), 0)
                peg.fleeing = False
                pegs.append(peg)
        level_start_peg_count = len(pegs)
        state['sabotage'] = random.choice(('moving_pegs', 'rushing_head', 'slimy_ball', 'long_level', 'cats', 'lagging', 'texture_corruption')) if state['level'] % 3 == 0 else None
        cats_active_round = cats_forced_next_round or state['sabotage'] == 'cats'
        cats_forced_next_round = False
        red_orb_consumed = state['sabotage'] == 'long_level'
        lag_orb_active = False
        lag_orb_consumed = False
        lag_effect_active = state['sabotage'] == 'lagging'
        if state['sabotage'] == 'texture_corruption':
            corrupt_loaded_textures()
        slime_notice.enabled = state['sabotage'] == 'slimy_ball'
        lag_notice.enabled = state['sabotage'] == 'lagging'
        if state['sabotage'] == 'long_level':
            add_red_orb_pegs()
        if state['sabotage'] == 'rushing_head':
            sabotage_entity = Entity(parent=scene, model='sphere', scale=.95,
                                     color=color.rgba32(0, 0, 0, 0), x=0, y=1.1, z=-.05,
                                     shader=unlit_shader)
            sabotage_sprite = attach_sprite(sabotage_entity, 'mariofly', scale=2.0)
            hide_hitbox_render(sabotage_entity)
            sabotage_entity.enabled = False
            sabotage_velocity = Vec3(0, 0, 0)
            sabotage_target = Vec3(random.uniform(-4.1, 4.1), random.uniform(-3.8, 3.8), -.05)
        ball = None
        ball_hit_count = 0
        board_full_at_shot = False
        first_hit_clear_awarded = False
        state['move_history'] = state.get('move_history', [])[-40:]
        save()
        round_elapsed = 0.0
        shots_until_pot = random.randint(1, 5)
        pot_active = False
        pot.enabled = False
        pot_label.enabled = False
        trampoline_active = False
        throws_until_trampoline = random.randint(1, 3)
        trampoline.enabled = False
        trampoline_label.enabled = False
        throws_until_green_orb = random.randint(1, 3)
        throws_until_red_orb = random.randint(1, 3)
        throws_until_lag_orb = random.randint(1, 3)
        green_orb_active = False
        red_orb_active = False
        cat_pad_active = False
        throws_until_cat_pad = random.randint(1, 3)
        cat_pad_waiting = False
        cat_pad_channel = None
        cat_pad_consumed = False

    def add_sabotage_peg():
        is_gold = random.random() < max(.05, min(.45, float(state['gold_chance'])))
        peg = Entity(parent=scene, model='sphere', scale=.31 if is_gold else .28,
                     x=random.uniform(-3.8, 3.8), y=random.uniform(-3.5, 3.2), z=0,
                     color=color.rgba32(0, 0, 0, 0),
                     shader=unlit_shader)
        peg.gold = is_gold
        peg.sprite = attach_sprite(peg, 'mariopeg', color.rgb32(246, 190, 70) if is_gold else color.white, scale=3.0)
        hide_hitbox_render(peg)
        pegs.append(peg)
        state['move_history'].append({'shot': shot_number, 'popped': 0,
                                      'score': state['score'], 'event': 'head hit'})

    def spend_pegcoins(price):
        price = int(price)
        if state['pegcoins'] < price:
            return False
        state['pegcoins'] -= price
        save()
        return True

    def open_shop():
        nonlocal shop_open, shop_entities, pegs
        shop_open = True
        for peg in pegs:
            destroy(peg)
        pegs = []
        launcher.enabled = False
        aim.enabled = False
        pot.enabled = False
        pot_label.enabled = False
        for dot in trajectory_dots:
            dot.enabled = False
        overlay = Entity(parent=camera.ui, model='quad', scale=(.68, .86), z=2,
                         color=color.rgb32(224, 241, 252), shader=unlit_shader)
        title = Text(parent=camera.ui, text="Mario's Shop!!!", origin=(0, 0), y=.36, z=1,
                     scale=1.55, color=color.rgb32(31, 57, 82))
        coins_label = Text(parent=camera.ui, text='', origin=(0, 0), y=.29, z=1,
                           scale=1.05, color=color.rgb32(44, 101, 151))
        shop_entities = [overlay, title, coins_label]
        buttons = []

        def refresh():
            coins_label.text = f'PegCoins: {state["pegcoins"]}'
            for button, price, available in buttons:
                button.disabled = state['pegcoins'] < price or not available()
                button.color = color.rgb32(200, 211, 220) if button.disabled else color.rgb32(247, 251, 254)

        def add_item(label, description, price, action, available, y):
            button = Button(parent=camera.ui,
                            text=f'{label}\n{description}\n{price} PegCoins',
                            scale=(.55, .115), y=y, z=1,
                            color=color.rgb32(247, 251, 254),
                            text_color=color.rgb32(30, 58, 82),
                            highlight_color=color.rgb32(213, 235, 249),
                            pressed_color=color.rgb32(177, 216, 241))

            def buy():
                if not button.disabled and spend_pegcoins(price):
                    action()
                    play_overlap(kaching_sound)
                    pot.scale_x = float(state['pot_width'])
                    save()
                    refresh()

            button.on_click = buy
            buttons.append((button, price, available))
            shop_entities.append(button)

        add_item('Extra lives', 'Adds 3 lives immediately.', 50,
                 lambda: state.__setitem__('lives', state['lives'] + 3), lambda: True, .24)
        add_item('Wide EXTRA LIFE pot', 'Makes the moving pot 20% wider.', 75,
                 lambda: state.__setitem__('pot_width', min(4.0, float(state['pot_width']) * 1.2)),
                 lambda: float(state['pot_width']) < 4.0, .12)
        add_item('Lucky gold heads', 'Raises gold-head odds by 5%.', 100,
                 lambda: state.__setitem__('gold_chance', min(.45, float(state['gold_chance']) + .05)),
                 lambda: float(state['gold_chance']) < .45, 0.0)
        add_item('Score boost', 'Adds 250 points to this run.', 100,
                 lambda: state.__setitem__('score', state['score'] + 250), lambda: True, -.12)
        add_item('Portal gun', 'Place paired blue and orange teleport portals.', 200,
                 lambda: state.__setitem__('portal_gun', True),
                 lambda: not bool(state.get('portal_gun')), -.24)
        add_item('Hunter', '75% chance to catch each cat.', 500,
                 lambda: state.__setitem__('hunter', True),
                 lambda: not bool(state.get('hunter')), -.36)

        def close_shop():
            nonlocal shop_open, shop_entities
            for entity in shop_entities:
                destroy(entity)
            shop_entities = []
            shop_open = False
            launcher.enabled = True
            aim.enabled = True
            build_level()
            save()

        continue_button = Button(parent=camera.ui, text='Continue', scale=(.25, .075), y=-.47, z=1,
                                 color=color.rgb32(64, 148, 209), text_color=color.white,
                                 highlight_color=color.rgb32(88, 169, 224), on_click=close_shop)
        shop_entities.append(continue_button)
        refresh()
        save()

    def aim_x_from_mouse():
        x, _ = debug_world_position()
        return max(-4.45, min(4.45, x))

    def update_aim_preview():
        x0 = aim_x_from_mouse()
        launcher.x = x0
        aim.x = x0
        horizontal = (x0 / 5) * 4.2
        start_y = 5.1
        for index, dot in enumerate(trajectory_dots):
            t = .065 * (index + 1)
            dot.x = x0 + horizontal * t
            dot.y = start_y - 1.4 * t - .5 * 15.5 * t * t
            dot.enabled = (ball is None and not extra_balls or extra_ball_armed) and dot.y > -5.45 and abs(dot.x) < 4.7

    def add_ball_order_label(entity, order):
        label = Text(parent=camera.ui, text=str(order), origin=(0, 0), scale=2.2,
                     color=color.black, z=-.8, always_on_top=True)
        ball_order_labels.append((entity, label))

    def attach_slime_drips(entity):
        drip_colors = (
            color.rgb32(65, 190, 75),
            color.rgb32(95, 225, 90),
            color.rgb32(45, 160, 60),
        )
        for index, x in enumerate((-.34, -.08, .18, .38)):
            drip = Entity(
                parent=entity, model='sphere',
                scale=(.18 if index % 2 else .22, .42 + (index % 3) * .12, .18),
                x=x, y=-.78 - (index % 2) * .08, z=-.58,
                color=drip_colors[index % len(drip_colors)], shader=unlit_shader,
            )
            drip.setAntialias(AntialiasAttrib.MNone)

    def update_ball_order_labels():
        for entity, label in list(ball_order_labels):
            try:
                label.enabled = turn_labels_enabled or bool(extra_balls)
                label.x = entity.x / (camera.fov * camera.aspect_ratio / 2)
                label.y = (entity.y + .48) / (camera.fov / 2)
            except Exception:
                remove_ball_order_label(entity)

    def clear_ball_order_labels():
        nonlocal ball_order_labels
        for _, label in ball_order_labels:
            destroy(label)
        ball_order_labels = []

    def remove_ball_order_label(entity):
        nonlocal ball_order_labels
        remaining = []
        for tracked_entity, label in ball_order_labels:
            if tracked_entity is entity:
                destroy(label)
            else:
                remaining.append((tracked_entity, label))
        ball_order_labels = remaining

    def spawn_ball_at(x, order=1):
        nonlocal ball, velocity
        ball = Entity(parent=scene, model='sphere', scale=.36, color=color.rgba32(0, 0, 0, 0),
                      shader=unlit_shader, z=0, x=x, y=5.1)
        attach_sprite(
            ball, 'marioball',
            tint=color.rgb32(95, 220, 110) if state.get('sabotage') == 'slimy_ball' else None,
            scale=2.5,
        )
        if state.get('sabotage') == 'slimy_ball':
            attach_slime_drips(ball)
        hide_hitbox_render(ball)
        add_ball_order_label(ball, order)
        clear_ball_afterimages()
        ball_afterimages.extend(
            Entity(parent=scene, model='sphere', scale=.32 - index * .018,
                   color=color.rgba32(22, 31, 43, max(25, 105 - index * 16)),
                   shader=unlit_shader, z=.02, x=x, y=5.1)
            for index in range(5)
        )
        ball_trail_positions.clear()
        ball_trail_positions.extend([(x, 5.1)] * 14)
        velocity = Vec3((x / 5) * 4.2, -1.4, 0)

    def spawn_extra_ball_at(x, order):
        entity = Entity(parent=scene, model='sphere', scale=.36, color=color.rgba32(0, 0, 0, 0),
                        shader=unlit_shader, z=0, x=x, y=5.1)
        attach_sprite(
            entity, 'marioball',
            tint=color.rgb32(95, 220, 110) if state.get('sabotage') == 'slimy_ball' else None,
            scale=2.5,
        )
        if state.get('sabotage') == 'slimy_ball':
            attach_slime_drips(entity)
        hide_hitbox_render(entity)
        add_ball_order_label(entity, order)
        return {
            'entity': entity,
            'velocity': Vec3((x / 5) * 4.2, -1.4, 0),
            'slime_remaining': 0.0,
            'slime_x': x,
            'slime_y': 5.1,
            'slime_direction': 1.0,
            'slime_angle': 0.0,
            'slime_pop': False,
            'slime_peg': None,
        }

    def pop_peg_at(x, y, extra=None, allow_stick=True):
        nonlocal move_popped, ball_hit_count, first_hit_clear_awarded
        nonlocal trampoline_active, throws_until_trampoline
        for peg in list(pegs):
            offset_x, offset_y = x - peg.x, y - peg.y
            combined_radius = .48 if getattr(peg, 'gold', False) else .465
            if offset_x * offset_x + offset_y * offset_y > combined_radius * combined_radius:
                continue
            if (
                allow_stick
                and extra is not None
                and state.get('sabotage') == 'slimy_ball'
                and extra.get('slime_remaining', 0.0) <= 0.0
                and random.random() < .5
            ):
                extra['slime_remaining'] = .35 if getattr(peg, 'slime_glob', False) else .25
                extra['slime_x'] = peg.x
                extra['slime_y'] = peg.y
                extra['slime_direction'] = 1.0 if peg.x < 0 else -1.0
                extra['slime_angle'] = math.atan2(y - peg.y, x - peg.x)
                extra['slime_pop'] = random.random() < .5
                extra['slime_peg'] = peg
                peg.slime_glob = True
                return (offset_x, offset_y, combined_radius, True)
            board_was_full = len(pegs) == level_start_peg_count
            ball_hit_count += 1
            pending = [peg]
            queued = {id(peg)}
            gold_pops = 0
            while pending:
                popped = pending.pop(0)
                if popped not in pegs:
                    continue
                popped_x, popped_y = popped.x, popped.y
                popped_gold = bool(getattr(popped, 'gold', False))
                destroy(popped)
                pegs.remove(popped)
                move_popped += 1
                state['score'] += 15 if popped_gold else 5
                state['pegcoins'] += 25 if popped_gold else 5
                play_overlap(pop_sound)
                if not popped_gold:
                    play_pong()
                    continue
                gold_pops += 1
                play_overlap(gold_peg_sound)
                play_overlap(gold_sound)
                for other in list(pegs):
                    if id(other) in queued:
                        continue
                    ray_x, ray_y = other.x - popped_x, other.y - popped_y
                    angle = math.atan2(ray_y, ray_x)
                    ray_angle = round(angle / (math.pi / 4)) * (math.pi / 4)
                    if abs(ray_x * math.sin(ray_angle) - ray_y * math.cos(ray_angle)) <= .34:
                        queued.add(id(other))
                        pending.append(other)
            if board_was_full and ball_hit_count == 1 and not pegs:
                first_hit_clear_awarded = True
                queue_announcement(first_hit_sound)
            elif board_full_at_shot and not pegs:
                queue_announcement(first_turn_sound)
            if not pegs and trampoline_active:
                trampoline_active = False
                throws_until_trampoline = random.randint(1, 3)
                trampoline.enabled = False
                trampoline_label.enabled = False
            if gold_pops > 1:
                queue_announcement(chain_sound)
            save()
            return (offset_x, offset_y, combined_radius, False)
        return None

    def register_throw():
        nonlocal shot_number, shots_until_pot, pot_active
        nonlocal throws_until_trampoline, trampoline_active, trampoline_direction, trampoline_behavior, trampoline_behavior_timer
        nonlocal throws_until_green_orb, green_orb_active, throws_until_red_orb, red_orb_active, red_orb_consumed, throws_until_lag_orb, lag_orb_active, lag_orb_consumed, lag_effect_active, throws_until_fire_orb, fire_orb_active, throws_until_orange_orb, orange_orb_active, throws_until_cat_pad, cat_pad_active, cat_pad_consumed
        shot_number += 1
        state['shot_number'] = shot_number
        shots_until_pot -= 1
        if shots_until_pot <= 0:
            pot_active = True
            pot.enabled = True
            pot_label.enabled = True
        if not trampoline_active:
            throws_until_trampoline -= 1
            if throws_until_trampoline <= 0:
                trampoline_active = True
                trampoline.x = random.uniform(-3.9, 3.9)
                trampoline_direction = random.choice((-1, 1))
                trampoline_behavior = 'roam'
                trampoline_behavior_timer = random.uniform(1.5, 3.5)
                trampoline.enabled = True
                trampoline_label.enabled = True
        throws_until_green_orb -= 1
        if throws_until_green_orb <= 0:
            spawn_orb('green_orb', random.uniform(-2.4, 2.4), random.uniform(-.5, 1.8))
            green_orb_active = True
            throws_until_green_orb = random.randint(1, 3)
        if not red_orb_consumed:
            throws_until_red_orb -= 1
            if throws_until_red_orb <= 0:
                spawn_orb('red_orb', random.uniform(-2.4, 2.4), random.uniform(-.5, 1.8))
                red_orb_active = True
                throws_until_red_orb = random.randint(1, 3)
        if not lag_orb_active and not lag_orb_consumed and not lag_effect_active:
            throws_until_lag_orb -= 1
            if throws_until_lag_orb <= 0:
                lag_orb_active = True
                lag_orb.x = random.uniform(-2.2, 2.2)
                lag_orb.y = random.uniform(-.2, 1.9)
                lag_orb_label.x = lag_orb.x
                lag_orb_label.y = lag_orb.y
                lag_orb.enabled = True
                lag_orb_label.enabled = True
        throws_until_fire_orb -= 1
        if throws_until_fire_orb <= 0:
            spawn_orb('fire_orb', random.uniform(-3.8, 3.8), random.uniform(-1.0, 3.5))
            fire_orb_active = True
            throws_until_fire_orb = random.randint(1, 5)
        throws_until_orange_orb -= 1
        if throws_until_orange_orb <= 0:
            spawn_orb('orange_orb', random.uniform(-3.6, 3.6), random.uniform(-1.0, 3.5))
            orange_orb_active = True
            throws_until_orange_orb = random.randint(1, 5)
        if not cat_pad_active and not cat_pad_consumed:
            throws_until_cat_pad -= 1
            if throws_until_cat_pad <= 0:
                cat_pad_active = True
                cat_pad.x = random.uniform(-2.8, 2.8)
                cat_pad_label.x = cat_pad.x
                cat_pad.enabled = True
                cat_pad_label.enabled = True

    def shoot():
        nonlocal ball, velocity, shots_until_pot, pot_active, shot_number, ball_hit_count, shot_elapsed, trampoline_active, throws_until_trampoline
        nonlocal throws_until_green_orb, throws_until_red_orb, green_orb_active, red_orb_active
        nonlocal extra_ball_armed, extra_ball_cost, extra_ball_aim_x, turn_active
        nonlocal slimy_stuck_remaining, slimy_stuck_x, slimy_stuck_y, slimy_stuck_direction, slimy_stuck_angle, slimy_stuck_pop, slimy_stuck_peg
        nonlocal turn_ball_counter, turn_labels_enabled
        nonlocal board_full_at_shot, first_hit_clear_awarded, move_popped, sabotage_sound_suppressed, head_chasing, trampoline_direction, trampoline_behavior, trampoline_behavior_timer
        nonlocal lag_payload, lag_payload_next
        if ball is not None or extra_balls:
            if extra_ball_armed:
                extra_ball_aim_x = aim_x_from_mouse()
                turn_ball_counter += 1
                turn_labels_enabled = True
                extra_balls.append(spawn_extra_ball_at(extra_ball_aim_x, turn_ball_counter))
                register_throw()
                extra_ball_armed = False
                extra_ball_cost = 0
                save()
            return
        if extra_balls or shop_open or pending_level_transition is not None:
            return
        turn_active = True
        slimy_stuck_remaining = 0.0
        slimy_stuck_peg = None
        sabotage_sound_suppressed = False
        stop_lag_payload()
        lag_payload_next = 1.0
        shot_elapsed = 0.0
        if state.get('sabotage') == 'moving_pegs':
            for peg in pegs:
                peg.fleeing = random.random() < .5
        elif state.get('sabotage') == 'rushing_head':
            head_chasing = random.random() < .5
        x = aim_x_from_mouse()
        turn_ball_counter = 1
        turn_labels_enabled = False
        spawn_ball_at(x, turn_ball_counter)
        ball_hit_count = 0
        board_full_at_shot = len(pegs) == level_start_peg_count
        first_hit_clear_awarded = False
        move_popped = 0
        for dot in trajectory_dots:
            dot.enabled = False
        register_throw()
        save()

    def input(key):
        nonlocal music_chord_armed, extra_ball_armed, extra_ball_cost, debug_hotkey_latched, portal_next_kind, portal_drag
        normalized_key = str(key).lower().replace(' ', '')
        if normalized_key in {
            'controlup', 'leftcontrolup', 'rightcontrolup', 'mup',
        }:
            music_chord_armed = False
            return
        if 'f1' in normalized_key:
            if not debug_hotkey_latched:
                set_debug_mode(not debug_mode)
                debug_hotkey_latched = True
            return
        if state.get('portal_gun') and key in ('right mouse down', 'right mouse') and not shop_open:
            hovered_portal = portal_for_entity(getattr(mouse, 'hovered_entity', None))
            if hovered_portal is not None:
                remove_portal(hovered_portal)
            else:
                x, y = debug_world_position()
                create_portal(x, y, portal_next_kind)
                portal_next_kind = 'orange' if portal_next_kind == 'blue' else 'blue'
            return
        if state.get('portal_gun') and key == 'left mouse down' and not shop_open:
            portal_drag = portal_for_entity(getattr(mouse, 'hovered_entity', None))
            if portal_drag is not None:
                return
        if debug_mode and key == 'left mouse down':
            if getattr(mouse, 'hovered_entity', None) in debug_palette:
                return
            debug_place_selected()
            return
        if key == 'f' and held_keys['control']:
            forfeit_level_prompt()
            return
        if key == 'b' and held_keys['control']:
            if ball is None and not extra_balls or extra_ball_armed or shop_open:
                return
            if int(state.get('pegcoins', 0)) < 15:
                play_overlap(fail_sound)
                return
            state['pegcoins'] -= 15
            extra_ball_cost = 15
            extra_ball_armed = True
            play_overlap(pacerlap_sound)
            save()
            return
        if key == 'm' and held_keys['control']:
            music_chord_armed = True
            return
        if music_chord_armed:
            if key in (',', 'comma'):
                set_bgm_enabled(not bgm_enabled)
                return
            if key in ('left arrow', 'left'):
                select_bgm(bgm_index - 1)
                return
            if key in ('right arrow', 'right'):
                select_bgm(bgm_index + 1)
                return
            if key.lower() == 'r':
                select_bgm(0)
                return
        if key == 'left mouse down':
            shoot()

    def advance_level():
        nonlocal ball, pending_level_transition, trampoline_active, throws_until_trampoline
        cleared = not pegs
        if ball is not None:
            remove_ball_order_label(ball)
            release_entity_audio(ball)
            destroy(ball)
            ball = None
        if cleared and trampoline_active:
            trampoline_active = False
            throws_until_trampoline = random.randint(1, 3)
            trampoline.enabled = False
            trampoline_label.enabled = False
        completed_level = state['level']
        state['level'] += 1
        if cleared:
            pending_level_transition = 'shop' if completed_level % 3 == 0 else 'level'
            queue_announcement(clear_sound, finish_level_transition)
        elif completed_level % 3 == 0:
            open_shop()
        else:
            build_level()
        save()

    def finish_level_transition():
        nonlocal pending_level_transition
        transition = pending_level_transition
        pending_level_transition = None
        if transition == 'shop':
            open_shop()
        elif transition == 'level':
            build_level()
        save()

    def complete_turn():
        nonlocal pending_game_over, turn_active, turn_ball_counter, turn_labels_enabled
        nonlocal extra_ball_armed, extra_ball_cost
        if extra_ball_armed:
            state['pegcoins'] += int(extra_ball_cost)
            extra_ball_armed = False
            extra_ball_cost = 0
        stop_lag_payload()
        turn_active = False
        lag_notice.enabled = False
        turn_ball_counter = 0
        turn_labels_enabled = False
        clear_ball_order_labels()
        state['move_history'].append({
            'shot': shot_number,
            'popped': move_popped,
            'score': state['score'],
            'lives': state['lives'],
            'sabotage': state.get('sabotage'),
        })
        if not pegs:
            advance_level()
        elif state['lives'] <= 0:
            state['game_over'] = True
            state['loss_score'] = state['score']
            pending_game_over = True
        save()

    def choose_swing_parameters(entity, plank_x, plank_y):
        cat_entity = any(cat['entity'] is entity for cat in cats)
        fire_entity = any(peg is entity for peg in fiery_pegs)
        def entity_alive(candidate):
            if candidate is None or candidate is entity:
                return False
            try:
                return candidate.enabled is not False and math.isfinite(candidate.x) and math.isfinite(candidate.y)
            except Exception:
                return False

        live_targets = [
            candidate for candidate in ([ball] if ball is not None else [])
            if entity_alive(candidate)
        ]
        live_targets.extend(
            extra['entity'] for extra in extra_balls if entity_alive(extra['entity'])
        )
        remembered_target = getattr(entity, 'sling_target_entity', None)
        if not entity_alive(remembered_target):
            remembered_target = None
        targets = [remembered_target] if remembered_target is not None else list(live_targets)
        if not targets:
            targets = [peg for peg in pegs if entity_alive(peg)]
        if cat_entity:
            target = min(
                live_targets,
                key=lambda candidate: math.hypot(candidate.x - plank_x, candidate.y - plank_y),
                default=None,
            )
            if target is None:
                return (-1.0 if plank_x >= 0 else 1.0, 4.5)
            distance = math.hypot(target.x - plank_x, target.y - plank_y)
            return (1.0 if target.x >= plank_x else -1.0, max(3.8, min(8.5, 3.8 + distance * .9)))

        if fire_entity:
            candidates = []
            for candidate, candidate_velocity in (
                [(ball, velocity)] if ball is not None and ball is not entity else []
            ):
                candidates.append((candidate, candidate_velocity))
            candidates.extend(
                (extra['entity'], extra['velocity'])
                for extra in extra_balls if extra['entity'] is not entity
            )
            target = None
            target_velocity = Vec3(0, 0, 0)
            projected_x = plank_x
            projected_y = plank_y
            best_score = None
            for candidate, candidate_velocity in candidates:
                for prediction_time in (.25, .5, .75, 1.0, 1.5, 2.0):
                    prediction_x = candidate.x + candidate_velocity.x * prediction_time
                    prediction_y = candidate.y + candidate_velocity.y * prediction_time - 7.75 * prediction_time ** 2
                    score = math.hypot(prediction_x - plank_x, prediction_y - plank_y) + prediction_time * .18
                    if best_score is None or score < best_score:
                        best_score = score
                        target = candidate
                        target_velocity = candidate_velocity
                        projected_x = prediction_x
                        projected_y = prediction_y
            if target is None:
                return (-1.0 if plank_x >= 0 else 1.0, 4.5)
            distance = math.hypot(projected_x - plank_x, projected_y - plank_y)
            return (1.0 if projected_x >= plank_x else -1.0, max(3.8, min(8.5, 4.2 + distance * .72)))

        hazards = []
        hazards.extend((orb.x, orb.y, 1.5) for orb in red_orbs)
        hazards.extend((orb.x, orb.y, 1.8) for orb in fire_orbs)
        if cat_pad_active:
            hazards.append((cat_pad.x, cat_pad.y, 1.25))
        if sabotage_entity is not None and sabotage_entity.enabled:
            hazards.append((sabotage_entity.x, sabotage_entity.y, 1.6))
        hazards.extend((peg.x, peg.y, 1.0) for peg in fiery_pegs)
        hazards.extend((peg.x, peg.y, .55) for peg in pegs if getattr(peg, 'slime_glob', False))
        hazards.extend((cat['entity'].x, cat['entity'].y, 1.45) for cat in cats)
        for rider in swing_riders:
            hazards.append((rider['plank'].x, rider['plank'].y,
                            1.75 if rider.get('entity') is entity else 1.35))

        trajectory_choice = None
        if targets:
            def target_velocity(target):
                if target is ball:
                    return velocity
                for extra in extra_balls:
                    if extra['entity'] is target:
                        return extra['velocity']
                return Vec3(0, 0, 0)

            def score_trajectory(direction, force):
                position_x = plank_x
                position_y = plank_y + .28
                velocity_x = direction * force
                velocity_y = math.sqrt(2 * 15.5 * max(0.0, 5.1 - position_y))
                best_distance = float('inf')
                path_hazard_penalty = 0.0
                benefit_bonus = 0.0
                chain_bonus = 0.0
                visited_slingshots = set()
                portal_cooldown = 0.0
                bounced = False
                for step in range(160):
                    elapsed = (step + 1) * .045
                    portal_cooldown = max(0.0, portal_cooldown - .045)
                    velocity_y -= 15.5 * .045
                    next_x = position_x + velocity_x * .045
                    next_y = position_y + velocity_y * .045
                    if next_x < -4.48 or next_x > 4.48:
                        next_x = max(-4.48, min(4.48, next_x))
                        velocity_x *= -.92
                    if (
                        trampoline_active
                        and position_y > -5.18 >= next_y
                        and abs(next_x - trampoline.x) <= float(trampoline.scale_x) * .5 + .28
                    ):
                        next_y = -5.18
                        velocity_y = math.sqrt(2 * 15.5 * max(0.0, 5.1 - next_y)) * .97
                        velocity_x *= .92
                        bounced = True
                    position_x, position_y = next_x, next_y
                    if elapsed > .55:
                        source_distance = math.hypot(position_x - plank_x, position_y - plank_y)
                        if source_distance < 1.05:
                            path_hazard_penalty += (1.05 - source_distance) * .22
                    for hazard_x, hazard_y, penalty in hazards:
                        hazard_distance = math.hypot(position_x - hazard_x, position_y - hazard_y)
                        if hazard_distance < 1.15:
                            path_hazard_penalty += penalty * (1.15 - hazard_distance) * .035
                    current_target_distance = min(
                        math.hypot(position_x - target.x, position_y - target.y)
                        for target in targets
                    )
                    for rider in swing_riders:
                        rider_plank = rider['plank']
                        if rider_plank.x == plank_x and rider_plank.y == plank_y:
                            continue
                        slingshot_distance = math.hypot(
                            position_x - rider_plank.x, position_y - rider_plank.y
                        )
                        rider_key = id(rider)
                        if slingshot_distance < .78:
                            future_target_distance = min(
                                math.hypot(rider_plank.x - target.x, rider_plank.y - target.y)
                                for target in targets
                            )
                            if rider_key not in visited_slingshots:
                                if future_target_distance < current_target_distance:
                                    chain_bonus += min(
                                        .85, (current_target_distance - future_target_distance) * .32
                                    )
                                else:
                                    chain_bonus -= .18
                                visited_slingshots.add(rider_key)
                        elif rider_key in visited_slingshots and slingshot_distance > 1.25:
                            visited_slingshots.remove(rider_key)
                    for green_orb in green_orbs:
                        orb_distance = math.hypot(position_x - green_orb.x, position_y - green_orb.y)
                        if orb_distance < .78:
                            orb_target_distance = min(
                                math.hypot(green_orb.x - target.x, green_orb.y - target.y)
                                for target in targets
                            )
                            if orb_target_distance < current_target_distance:
                                chain_bonus += min(
                                    .7, (current_target_distance - orb_target_distance) * .26
                                )
                            else:
                                chain_bonus -= .12
                        if orb_distance < .55:
                            benefit_bonus += .08
                    if portals and portal_cooldown <= 0.0:
                        for portal in portals:
                            partner = portal_partner(portal)
                            if partner is None:
                                continue
                            portal_radius = max(.34, float(portal['entity'].scale_x) * .50)
                            if math.hypot(position_x - portal['entity'].x, position_y - portal['entity'].y) <= portal_radius:
                                before_distance = min(
                                    math.hypot(position_x - target.x, position_y - target.y)
                                    for target in targets
                                )
                                position_x = partner['entity'].x
                                position_y = partner['entity'].y
                                after_distance = min(
                                    math.hypot(position_x - target.x, position_y - target.y)
                                    for target in targets
                                )
                                benefit_bonus += max(-.42, min(.42, (before_distance - after_distance) * .16))
                                portal_cooldown = .3
                                break
                    for target in targets:
                        target_velocity_ref = target_velocity(target)
                        target_x = target.x + target_velocity_ref.x * elapsed
                        target_y = target.y + target_velocity_ref.y * elapsed - 7.75 * elapsed * elapsed
                        distance_to_target = math.hypot(position_x - target_x, position_y - target_y)
                        best_distance = min(best_distance, distance_to_target)
                    if position_y < -5.9:
                        break
                endpoint_hazard_penalty = 0.0
                for hazard_x, hazard_y, penalty in hazards:
                    endpoint_hazard_penalty += penalty / max(.4, math.hypot(position_x - hazard_x, position_y - hazard_y))
                return (
                    best_distance + endpoint_hazard_penalty + path_hazard_penalty
                    - benefit_bonus - chain_bonus - (.38 if bounced else 0.0)
                )

            for direction in (-1.0, 1.0):
                for force in (3.8, 4.5, 5.2, 6.0, 6.8, 7.6, 8.5):
                    score = score_trajectory(direction, force)
                    if trajectory_choice is None or score < trajectory_choice[0]:
                        trajectory_choice = (score, direction, force)

        best = None
        for direction in (-1.0, 1.0):
            safe_score = -abs(plank_x + direction * 2.6) * .18
            reachable = [
                peg for peg in pegs
                if (peg.x - plank_x) * direction > .1
                and abs(peg.x - (plank_x + direction * 2.0)) < 2.8
            ]
            safe_score += len(reachable) * .8
            for hazard_x, hazard_y, penalty in hazards:
                projected_x = plank_x + direction * max(1.2, abs(hazard_y - plank_y) * .55)
                distance = math.hypot(projected_x - hazard_x, plank_y - hazard_y)
                safe_score -= penalty / max(.35, distance)
            if targets:
                safe_score += max(
                    (1.0 / max(.5, math.hypot(target.x - (plank_x + direction * 2.0), target.y - plank_y))
                     for target in targets),
                    default=0.0,
                )
            candidate = (safe_score, direction)
            if best is None or candidate[0] > best[0]:
                best = candidate
        if trajectory_choice is not None:
            direction = trajectory_choice[1]
            force = trajectory_choice[2]
        else:
            direction = best[1] if best is not None else (-1.0 if plank_x >= 0 else 1.0)
            force = 4.5 + min(3.5, len(pegs) * .12)
        if state.get('sabotage') == 'slimy_ball':
            force *= .92
        return direction, max(3.8, min(8.5, force))

    def swing_stretch_duration(force):
        return .55 + max(0.0, min(1.0, (force - 3.8) / 4.7)) * .65

    def remember_sling_target(entity):
        if any(peg is entity for peg in fiery_pegs):
            return
        existing_target = getattr(entity, 'sling_target_entity', None)
        if existing_target is not None and existing_target is not entity:
            try:
                if existing_target.enabled is not False:
                    return
            except Exception:
                pass
        candidates = [candidate for candidate in ([ball] if ball is not None else []) if candidate is not entity]
        candidates.extend(extra['entity'] for extra in extra_balls if extra['entity'] is not entity)
        if not candidates:
            candidates = list(pegs)
        if candidates:
            entity.sling_target_entity = min(
                candidates,
                key=lambda candidate: math.hypot(
                    candidate.x - entity.x, candidate.y - entity.y
                ),
            )
            entity.sling_target_position = (
                entity.sling_target_entity.x, entity.sling_target_entity.y
            )
        else:
            entity.sling_target_entity = None
            entity.sling_target_position = None

    def clear_swing_preview(rider):
        marker = rider.get('target_marker')
        if marker is not None:
            for entity in marker:
                destroy(entity)
                if entity in swing_entities:
                    swing_entities.remove(entity)
        for entity in rider.get('path_markers', []):
            destroy(entity)
            if entity in swing_entities:
                swing_entities.remove(entity)
        rider['target_marker'] = []
        rider['path_markers'] = []

    def create_swing_preview(rider):
        clear_swing_preview(rider)
        return
        targets = [candidate for candidate in ([ball] if ball is not None else [])]
        targets.extend(extra['entity'] for extra in extra_balls)
        if not targets:
            return
        path_markers = []
        path_samples = []
        position_x = rider['anchor_x']
        position_y = rider['anchor_y'] + .28
        velocity_x = rider['launch_x'] * rider['launch_force']
        velocity_y = math.sqrt(2 * 15.5 * max(0.0, 5.1 - position_y))
        for step in range(1, 86):
            elapsed = step * .045
            velocity_y -= 15.5 * .045
            next_x = position_x + velocity_x * .045
            next_y = position_y + velocity_y * .045
            if next_x < -4.48 or next_x > 4.48:
                next_x = max(-4.48, min(4.48, next_x))
                velocity_x *= -.92
            if (
                trampoline_active
                and position_y > -5.18 >= next_y
                and abs(next_x - trampoline.x) <= float(trampoline.scale_x) * .5 + .28
            ):
                next_y = -5.18
                velocity_y = math.sqrt(2 * 15.5 * max(0.0, 5.1 - next_y)) * .97
                velocity_x *= .92
            position_x, position_y = next_x, next_y
            path_samples.append((position_x, position_y, elapsed))
            if step % 3 == 0 and position_y >= -5.7:
                path_markers.append(Entity(
                    parent=scene, model='sphere', scale=.075, z=-.5,
                    x=position_x, y=position_y,
                    color=color.rgb32(255, 35, 45), shader=unlit_shader,
                    always_on_top=True,
                ))
            if position_y < -5.7:
                break
        rider['path_markers'] = path_markers
        def target_velocity(target):
            if target is ball:
                return velocity
            for extra in extra_balls:
                if extra['entity'] is target:
                    return extra['velocity']
            return Vec3(0, 0, 0)
        target_candidates = []
        for candidate in targets:
            candidate_velocity = target_velocity(candidate)
            for sample_x, sample_y, sample_time in path_samples:
                predicted_x = candidate.x + candidate_velocity.x * sample_time
                predicted_y = (
                    candidate.y + candidate_velocity.y * sample_time
                    - 7.75 * sample_time * sample_time
                )
                target_candidates.append((
                    math.hypot(sample_x - predicted_x, sample_y - predicted_y),
                    candidate, predicted_x, predicted_y, sample_x, sample_y,
                ))
        _, target, _, _, target_x, target_y = min(
            target_candidates,
            key=lambda item: item[0],
            default=(0.0, targets[0], targets[0].x, targets[0].y, targets[0].x, targets[0].y),
        )
        rider['target_entity'] = target
        rider['target_marker_position'] = (target_x, target_y)
        marker = []
        ring_segments = 24
        ring_radius = .48
        for index in range(ring_segments):
            angle_a = math.tau * index / ring_segments
            angle_b = math.tau * (index + 1) / ring_segments
            point_a_x = target_x + math.cos(angle_a) * ring_radius
            point_a_y = target_y + math.sin(angle_a) * ring_radius
            point_b_x = target_x + math.cos(angle_b) * ring_radius
            point_b_y = target_y + math.sin(angle_b) * ring_radius
            segment_x = (point_a_x + point_b_x) * .5
            segment_y = (point_a_y + point_b_y) * .5
            segment_length = math.hypot(point_b_x - point_a_x, point_b_y - point_a_y)
            segment = Entity(
                parent=scene, model='cube', scale=(segment_length, .055, .025),
                x=segment_x, y=segment_y, z=-.55,
                color=color.rgb32(255, 35, 45), shader=unlit_shader,
                always_on_top=True,
            )
            segment.rotation_z = math.degrees(math.atan2(
                point_b_y - point_a_y, point_b_x - point_a_x
            ))
            marker.append(segment)
        rider['target_marker'] = marker

    def show_swing(entity, velocity_ref=None, anchor=None):
        nonlocal swing_active, swing_entities, swing_positions, swing_riders
        swing_active = True
        if anchor is None:
            anchor = (0.0, 0.0)
        anchor_x, anchor_y = anchor
        swing_positions.append((anchor_x, anchor_y))
        remember_sling_target(entity)
        launch_x, launch_force = choose_swing_parameters(entity, anchor_x, anchor_y)
        sway_amplitude = max(.42, min(1.05, .34 + launch_force * .12))
        rope = Entity(parent=scene, model='cube', scale=(.085, 1.35, .06),
                      x=anchor_x, y=anchor_y + .78, z=.02,
                      color=color.rgb32(90, 65, 45), shader=unlit_shader)
        swing_entities.append(rope)
        plank = Entity(parent=scene, model='cube', scale=(1.85, .14, .12),
                       x=anchor_x, y=anchor_y + 1.48, z=.01,
                       color=color.rgb32(160, 100, 45), shader=unlit_shader)
        swing_entities.append(plank)
        slingshot_channel = pygame.mixer.find_channel() if pygame.mixer.get_init() else None
        if slingshot_channel is not None and stretch_sound is not None:
            slingshot_channel.play(stretch_sound)
        swing_riders.append({
            'entity': entity,
            'anchor_x': anchor_x,
            'anchor_y': anchor_y,
            'rope': rope,
            'plank': plank,
            'elapsed': 0.0,
            'launch_x': launch_x,
            'launch_force': launch_force,
            'sway_amplitude': sway_amplitude,
            'launch_y': 5.1,
            'stretch_duration': swing_stretch_duration(launch_force),
            'released': False,
            'cooldown': 0.0,
            'wander_phase': random.uniform(0.0, math.tau),
            'sway_angle': 0.0,
            'sway_velocity': 0.0,
            'queue': [],
            'velocity_ref': velocity_ref,
            'sound_channel': slingshot_channel,
            'target_marker': [],
            'path_markers': [],
            'preview_remaining': None,
        })
        create_swing_preview(swing_riders[-1])

    def update_swing_riders():
        nonlocal swing_riders
        for rider in list(swing_riders):
            entity = rider['entity']
            if entity is not None:
                try:
                    entity_enabled = entity.enabled
                except Exception:
                    rider['entity'] = None
                    entity = None
                if entity is not None and entity_enabled is False:
                    rider['entity'] = None
                    entity = None
            rider['elapsed'] += time.dt
            rider['cooldown'] = max(0.0, rider['cooldown'] - time.dt)
            if rider.get('preview_remaining') is not None:
                rider['preview_remaining'] -= time.dt
                if rider['preview_remaining'] <= 0.0:
                    clear_swing_preview(rider)
                    rider['preview_remaining'] = None
            plank_x = rider['anchor_x']
            plank_y = rider['anchor_y'] + 1.48
            if rider['released']:
                rider['sway_angle'] += rider['sway_velocity'] * time.dt
                rider['sway_velocity'] *= math.exp(-3.2 * time.dt)
                swing_offset = math.sin(rider['sway_angle']) * rider['sway_amplitude']
                rope_bottom_x = rider['anchor_x'] + swing_offset
                rope_bottom_y = rider['anchor_y'] + .28 + math.cos(rider['sway_angle']) * .08
            else:
                phase = min(1.0, rider['elapsed'] / max(.05, rider.get('stretch_duration', .8)))
                swing_offset = math.sin(phase * math.pi * .5) * rider['launch_x'] * rider['sway_amplitude']
                rope_bottom_x = rider['anchor_x'] + swing_offset
                rope_bottom_y = rider['anchor_y'] + .28 + math.sin(phase * math.pi) * .15
            rider['plank'].x = plank_x
            rider['plank'].y = plank_y
            rider['rope_bottom_x'] = rope_bottom_x
            rider['rope_bottom_y'] = rope_bottom_y
            waiting = []
            queue_direction = -1.0 if plank_x >= 0 else 1.0
            for queue_index, queued in enumerate(rider.get('queue', [])):
                queued_entity = queued['entity']
                try:
                    alive = queued.get('hidden_by_queue', False) or queued_entity.enabled is not False
                    if not alive:
                        waiting.append(queued)
                        continue
                    queue_x = plank_x + queue_direction * .48 * (queue_index + 1)
                    queued['hidden_by_queue'] = abs(queue_x) > 4.5
                    queued_entity.enabled = not queued['hidden_by_queue']
                    if queued['hidden_by_queue']:
                        waiting.append(queued)
                        continue
                    queued_entity.x = queue_x
                    queued_entity.y = plank_y + .28
                    queued_entity.z = .02 + queue_index * .01
                    queued['velocity'].x = 0.0
                    queued['velocity'].y = 0.0
                    waiting.append(queued)
                except Exception:
                    continue
            rider['queue'] = waiting
            if not rider['released'] and entity is not None:
                try:
                    entity.x = rope_bottom_x
                    entity.y = rope_bottom_y
                except Exception:
                    rider['entity'] = None
                    entity = None
            rope = rider['rope']
            rope.x = (plank_x + rope_bottom_x) * .5
            rope.y = (plank_y + rope_bottom_y) * .5
            rope.scale_y = max(.1, math.hypot(rope_bottom_x - plank_x,
                                               rope_bottom_y - plank_y))
            rope.rotation_z = math.degrees(math.atan2(rope_bottom_y - plank_y,
                                                      rope_bottom_x - plank_x))
            if not rider['released'] and rider['elapsed'] >= rider.get('stretch_duration', .8):
                velocity_ref = rider.get('velocity_ref')
                if velocity_ref is None:
                    velocity_ref = velocity if entity is ball else next(
                        (extra['velocity'] for extra in extra_balls if extra['entity'] is entity), None
                    )
                if velocity_ref is not None and entity is not None:
                    velocity_ref.x = rider['launch_x'] * rider['launch_force']
                    velocity_ref.y = math.sqrt(2 * 15.5 * max(0.0, rider['launch_y'] - entity.y))
                    entity.sling_launch_remaining = max(
                        float(getattr(entity, 'sling_launch_remaining', 0.0)), 1.05
                    )
                    entity._portal_cooldown = max(
                        float(getattr(entity, '_portal_cooldown', 0.0)), .28
                    )
                if rider.get('sound_channel') is not None and swing_sound is not None:
                    rider['sound_channel'].play(swing_sound)
                if (not any(cat.get('entity') is entity for cat in cats)
                        and not any(peg is entity for peg in fiery_pegs)):
                    woohoo_channel = get_ball_sound_channel(entity)
                    if woohoo_channel is not None and woohoo_sound is not None:
                        woohoo_channel.play(woohoo_sound)
                play_cat_meow(entity)
                next_rider = rider['queue'].pop(0) if rider['queue'] else None
                if entity is not None:
                    entity.sling_locked_rope = rider['rope']
                if next_rider is None:
                    rider['preview_remaining'] = 2.5
                    rider['sway_angle'] = math.atan2(
                        rope_bottom_x - rider['anchor_x'],
                        max(.01, rope_bottom_y - rider['anchor_y'] - .28),
                    )
                    rider['sway_velocity'] = rider['launch_x'] * 2.2
                    rider['released'] = True
                    rider['cooldown'] = 1.0
                    rider['entity'] = None
                else:
                    clear_swing_preview(rider)
                    rider['preview_remaining'] = None
                    next_entity = next_rider['entity']
                    next_entity.sling_locked_rope = None
                    rider['entity'] = next_entity
                    rider['velocity_ref'] = next_rider['velocity']
                    rider['elapsed'] = 0.0
                    rider['released'] = False
                    rider['cooldown'] = 0.0
                    rider['launch_y'] = 5.1
                    rider['stretch_duration'] = swing_stretch_duration(rider['launch_force'])
                    rider['sway_angle'] = 0.0
                    rider['sway_velocity'] = 0.0
                    rider['launch_x'], rider['launch_force'] = choose_swing_parameters(
                        next_entity, plank_x, plank_y
                    )
                    rider['sway_amplitude'] = max(.42, min(1.05, .34 + rider['launch_force'] * .12))
                    next_entity.enabled = True
                    next_entity.x = plank_x
                    next_entity.y = plank_y + .28
                    next_entity.z = 0.0
                    next_entity.sling_launch_remaining = 0.0
                    next_entity._portal_cooldown = max(
                        float(getattr(next_entity, '_portal_cooldown', 0.0)), .18
                    )
                    next_rider['velocity'].x = 0.0
                    next_rider['velocity'].y = 0.0
                    if rider.get('sound_channel') is not None and stretch_sound is not None:
                        rider['sound_channel'].play(stretch_sound)
                    create_swing_preview(rider)

    def swing_holds(entity):
        return any(
            rider['entity'] is entity and not rider['released']
            and rider['elapsed'] < rider.get('stretch_duration', .8)
            for rider in swing_riders
        )

    def swing_queued(entity):
        return any(
            any(item.get('entity') is entity for item in rider.get('queue', []))
            for rider in swing_riders
        )

    def attach_ball_to_rope(entity, velocity_ref, previous_x, previous_y):
        nonlocal ball, extra_balls
        if float(getattr(entity, 'sling_launch_remaining', 0.0)) > 0.0:
            return False
        if float(getattr(entity, '_portal_cooldown', 0.0)) > 0.0:
            return False
        for rider in swing_riders:
            if rider['cooldown'] > 0.0:
                continue
            if getattr(entity, 'sling_locked_rope', None) is rider['rope']:
                continue
            if rider['entity'] is entity and not rider['released']:
                continue
            plank = rider['plank']
            start_x = rider.get('rope_bottom_x', rider['anchor_x'])
            start_y = rider.get('rope_bottom_y', rider['anchor_y'] + .28)
            dx, dy = plank.x - start_x, plank.y - start_y
            length_sq = dx * dx + dy * dy
            projection = 0.0 if length_sq <= .0001 else max(0.0, min(1.0, ((entity.x - start_x) * dx + (entity.y - start_y) * dy) / length_sq))
            point_x, point_y = start_x + projection * dx, start_y + projection * dy
            distance_now = math.hypot(entity.x - point_x, entity.y - point_y)
            previous_projection = 0.0 if length_sq <= .0001 else max(0.0, min(1.0, ((previous_x - start_x) * dx + (previous_y - start_y) * dy) / length_sq))
            previous_point_x, previous_point_y = start_x + previous_projection * dx, start_y + previous_projection * dy
            distance_previous = math.hypot(previous_x - previous_point_x, previous_y - previous_point_y)
            plank_half_width = max(.2, float(getattr(plank, 'scale_x', 1.85)) * .5)
            plank_contact = (
                min(previous_x, entity.x) <= plank.x + plank_half_width + .24
                and max(previous_x, entity.x) >= plank.x - plank_half_width - .24
                and min(previous_y, entity.y) <= plank.y + .24
                and max(previous_y, entity.y) >= plank.y - .24
            )
            if min(distance_now, distance_previous) > .34 and not plank_contact:
                continue
            if rider['entity'] is not None and not rider['released']:
                fire_entity = any(peg is entity for peg in fiery_pegs)
                if fire_entity and rider.get('queue') and random.random() < .5:
                    survivors = []
                    for queued in rider['queue']:
                        queued_entity = queued['entity']
                        is_mario_ball = queued_entity is ball or any(
                            extra['entity'] is queued_entity for extra in extra_balls
                        )
                        if not is_mario_ball:
                            survivors.append(queued)
                            continue
                        release_entity_audio(queued_entity)
                        remove_ball_order_label(queued_entity)
                        if queued_entity is ball:
                            destroy(queued_entity)
                            ball = None
                        else:
                            for extra in list(extra_balls):
                                if extra['entity'] is queued_entity:
                                    destroy(queued_entity)
                                    extra_balls.remove(extra)
                                    break
                    rider['queue'] = survivors
                if not any(item['entity'] is entity for item in rider.get('queue', [])):
                    rider.setdefault('queue', []).append({
                        'entity': entity, 'velocity': velocity_ref, 'hidden_by_queue': False,
                    })
                velocity_ref.x = 0.0
                velocity_ref.y = 0.0
                return True
            rider['entity'] = entity
            rider['velocity_ref'] = velocity_ref
            entity.sling_locked_rope = None
            entity.sling_launch_remaining = 0.0
            remember_sling_target(entity)
            if rider.get('sound_channel') is None and pygame.mixer.get_init():
                rider['sound_channel'] = pygame.mixer.find_channel()
            if rider.get('sound_channel') is not None and stretch_sound is not None:
                rider['sound_channel'].play(stretch_sound)
            rider['elapsed'] = 0.0
            rider['released'] = False
            rider['launch_y'] = 5.1
            rider['launch_x'], rider['launch_force'] = choose_swing_parameters(
                entity, plank.x, plank.y
            )
            rider['sway_amplitude'] = max(.42, min(1.05, .34 + rider['launch_force'] * .12))
            rider['stretch_duration'] = swing_stretch_duration(rider['launch_force'])
            rider['preview_remaining'] = None
            create_swing_preview(rider)
            entity.x = plank.x
            entity.y = plank.y + .2
            velocity_ref.x = 0.0
            velocity_ref.y = 0.0
            return True
        return False

    def resolve_ball_collisions():
        active = []
        if ball is not None:
            try:
                _ = ball.x
                active.append((ball, velocity))
            except Exception:
                pass
        for extra in list(extra_balls):
            try:
                _ = extra['entity'].x
                active.append((extra['entity'], extra['velocity']))
            except Exception:
                continue
        for index, (first, first_velocity) in enumerate(active):
            for second, second_velocity in active[index + 1:]:
                dx = second.x - first.x
                dy = second.y - first.y
                distance = math.hypot(dx, dy)
                minimum_distance = .44
                if distance >= minimum_distance:
                    continue
                if distance < .0001:
                    nx, ny = 1.0, 0.0
                    distance = minimum_distance
                else:
                    nx, ny = dx / distance, dy / distance
                overlap = minimum_distance - distance
                first.x -= nx * overlap * .5
                first.y -= ny * overlap * .5
                second.x += nx * overlap * .5
                second.y += ny * overlap * .5
                relative_velocity = (second_velocity.x - first_velocity.x) * nx + (second_velocity.y - first_velocity.y) * ny
                if relative_velocity < 0:
                    impulse = -relative_velocity * .88
                    first_velocity.x -= impulse * nx
                    first_velocity.y -= impulse * ny
                    second_velocity.x += impulse * nx
                    second_velocity.y += impulse * ny

    def add_red_orb_pegs():
        nonlocal level_start_peg_count
        for peg in pegs:
            if getattr(peg, 'gold', False):
                peg.gold = False
                peg.scale = .28
                if getattr(peg, 'sprite', None) is not None:
                    peg.sprite.color = color.white
        protected_positions = []
        if ball is not None:
            protected_positions.append((ball.x, ball.y))
        protected_positions.extend(
            (extra['entity'].x, extra['entity'].y) for extra in extra_balls
        )
        for row in range(5):
            for col in range(7):
                x = (col - 3) * 1.25
                y = 3.65 - row * 1.15
                if any(math.hypot(peg.x - x, peg.y - y) < .62 for peg in pegs):
                    continue
                if any(math.hypot(px - x, py - y) < 1.05 for px, py in protected_positions):
                    continue
                is_gold = False
                peg = Entity(parent=scene, model='sphere', scale=.31 if is_gold else .28,
                             x=x, y=y, z=0, color=color.rgba32(0, 0, 0, 0), shader=unlit_shader)
                peg.gold = is_gold
                peg.slime_glob = False
                peg.sprite = attach_sprite(peg, 'mariopeg', color.rgb32(246, 190, 70) if is_gold else color.white, scale=3.0)
                hide_hitbox_render(peg)
                peg.roam_velocity = Vec3(random.uniform(-1.8, 1.8), random.uniform(-1.8, 1.8), 0)
                peg.roam_target = Vec3(random.uniform(-4.25, 4.25), random.uniform(-4.0, 4.0), 0)
                peg.fleeing = False
                pegs.append(peg)
        level_start_peg_count = len(pegs)

    def check_orb_collision(entity, velocity_ref, allow_swing=True):
        nonlocal green_orb_active, red_orb_active, red_orb_consumed, throws_until_green_orb, throws_until_red_orb
        nonlocal lag_orb, lag_orb_label, lag_orb_active, lag_orb_consumed, lag_effect_active, throws_until_lag_orb, lag_payload_next
        nonlocal fire_orb_active, orange_orb_active, throws_until_fire_orb, fiery_pegs
        for green_orb in list(green_orbs):
            if math.hypot(entity.x - green_orb.x, entity.y - green_orb.y) <= .48:
                anchor = (green_orb.x, green_orb.y)
                destroy_orb(green_orb, green_orbs)
                green_orb_active = bool(green_orbs)
                throws_until_green_orb = random.randint(1, 3)
                entity.y = anchor[1]
                if allow_swing:
                    velocity_ref.x = 0
                    velocity_ref.y = 0
                    show_swing(entity, velocity_ref, anchor)
                else:
                    velocity_ref.y = max(velocity_ref.y, 3.8)
                return True
        for red_orb in list(red_orbs):
            if math.hypot(entity.x - red_orb.x, entity.y - red_orb.y) <= .48:
                red_orb_consumed = True
                for remaining_red_orb in list(red_orbs):
                    destroy_orb(remaining_red_orb, red_orbs)
                red_orb_active = False
                throws_until_red_orb = random.randint(1, 3)
                add_red_orb_pegs()
                break
        if lag_orb_active and math.hypot(entity.x - lag_orb.x, entity.y - lag_orb.y) <= .96:
            lag_orb_active = False
            lag_orb_consumed = True
            lag_effect_active = True
            throws_until_lag_orb = random.randint(1, 3)
            destroy(lag_orb)
            destroy(lag_orb_label)
            lag_orb = None
            lag_orb_label = None
            lag_payload_next = 1.0
            play_overlap(pacerstart_sound)
        for fire_orb in list(fire_orbs):
            if math.hypot(entity.x - fire_orb.x, entity.y - fire_orb.y) > .68:
                continue
            fire_x, fire_y = fire_orb.x, fire_orb.y
            destroy_orb(fire_orb, fire_orbs)
            fire_orb_active = bool(fire_orbs)
            throws_until_fire_orb = random.randint(1, 5)
            fiery_peg = Entity(parent=scene, model='sphere', scale=.28,
                               color=color.rgb32(205, 45, 45), x=fire_x, y=fire_y, z=.02,
                               shader=unlit_shader)
            attach_sprite(fiery_peg, 'mariopeg', color.rgb32(220, 55, 55), scale=3.0)
            hide_hitbox_render(fiery_peg)
            fiery_peg.smoke = [
                    Entity(parent=fiery_peg, model='sphere', scale=.18 + index * .04,
                           color=color.rgba32(215, 215, 215, 225 - index * 30),
                           x=(index - 1) * .16, y=.55 + index * .22, z=-.08,
                           shader=unlit_shader)
                    for index in range(5)
            ]
            fiery_peg.smoke_phase = 0.0
            fiery_peg.velocity = Vec3(0, 0, 0)
            fiery_peg.sling_launch_remaining = 0.0
            fiery_pegs.append(fiery_peg)
            break
        for orange_orb in list(orange_orbs):
            if math.hypot(entity.x - orange_orb.x, entity.y - orange_orb.y) <= .74:
                destroy_orb(orange_orb, orange_orbs)
                orange_orb_active = bool(orange_orbs)
                corrupt_loaded_textures()
                break
        return False

    def check_fiery_peg_collision(entity):
        nonlocal ball, extra_balls, pending_game_over
        for fiery_peg in fiery_pegs:
            if math.hypot(entity.x - fiery_peg.x, entity.y - fiery_peg.y) <= .31:
                play_overlap(ow_sound)
                play_overlap(sizzle_sound)
                state['lives'] -= 1
                if entity is ball:
                    remove_ball_order_label(entity)
                    release_entity_audio(entity)
                    destroy(entity)
                    ball = None
                    clear_ball_afterimages()
                else:
                    for extra in list(extra_balls):
                        if extra['entity'] is entity:
                            remove_ball_order_label(entity)
                            release_entity_audio(entity)
                            destroy(entity)
                            extra_balls.remove(extra)
                            break
                if state['lives'] <= 0:
                    state['game_over'] = True
                    state['loss_score'] = state['score']
                    pending_game_over = True
                save()
                return True
        return False

    def spawn_cat():
        nonlocal cat_channel_index
        targets = []
        if ball is not None:
            targets.append(ball)
        targets.extend(extra['entity'] for extra in extra_balls)
        if not targets:
            return
        if state.get('hunter') and random.random() < .75:
            return
        cat_entity = Entity(parent=scene, model='sphere', scale=.62,
                            color=color.rgba32(0, 0, 0, 0), z=-.27,
                            shader=unlit_shader)
        cat_sprite = attach_sprite(cat_entity, 'cat', scale=2.5)
        hide_hitbox_render(cat_entity)
        side = random.choice((-1, 1))
        if cat_sprite is not None and side < 0:
            cat_sprite.scale_x *= -1
        cat_entity.x = side * 5.8
        cat_entity.y = random.uniform(-1.2, 3.8)
        cat_channel = None
        if pygame.mixer.get_init():
            channel_index = 96 + cat_channel_index
            cat_channel_index += 1
            if channel_index >= pygame.mixer.get_num_channels():
                pygame.mixer.set_num_channels(channel_index + 1)
            cat_channel = pygame.mixer.Channel(channel_index)
        if cat_channel is not None and meow_sound is not None:
            cat_channel.play(meow_sound)
        cat_velocity = Vec3(-side * random.uniform(7.0, 8.5), random.uniform(4.0, 5.8), 0)
        cats.append({
            'entity': cat_entity,
            'vx': cat_velocity.x,
            'vy': cat_velocity.y,
            'velocity': cat_velocity,
            'meow_channel': cat_channel,
        })

    def play_cat_meow(entity):
        for cat in cats:
            if cat.get('entity') is entity:
                channel = cat.get('meow_channel')
                if channel is not None and meow_sound is not None:
                    channel.play(meow_sound)
                return

    def get_ball_sound_channel(entity):
        nonlocal ball_channel_index
        if entity is None or not pygame.mixer.get_init():
            return None
        channel = getattr(entity, '_poppin_woohoo_channel', None)
        if channel is not None:
            return channel
        channel_index = 64 + ball_channel_index
        ball_channel_index += 1
        if channel_index >= pygame.mixer.get_num_channels():
            pygame.mixer.set_num_channels(channel_index + 1)
        channel = pygame.mixer.Channel(channel_index)
        entity._poppin_woohoo_channel = channel
        return channel

    def release_entity_audio(entity, stop=True):
        if entity is None:
            return
        channel = getattr(entity, '_poppin_woohoo_channel', None)
        if channel is not None:
            if stop:
                channel.stop()
            entity._poppin_woohoo_channel = None
        for cat in cats:
            if cat.get('entity') is entity:
                channel = cat.get('meow_channel')
                if channel is not None:
                    if stop:
                        channel.stop()
                    cat['meow_channel'] = None
                break

    def cat_catch(entity, cat_entity=None):
        nonlocal ball, extra_balls, pending_game_over
        if cat_entity is not None:
            play_cat_meow(cat_entity)
        play_overlap(ow_sound)
        state['lives'] -= 1
        if entity is ball:
            remove_ball_order_label(entity)
            release_entity_audio(entity)
            destroy(entity)
            ball = None
            clear_ball_afterimages()
        else:
            for extra in list(extra_balls):
                if extra['entity'] is entity:
                    remove_ball_order_label(entity)
                    release_entity_audio(entity)
                    destroy(entity)
                    extra_balls.remove(extra)
                    break
        if state['lives'] <= 0:
            state['game_over'] = True
            state['loss_score'] = state['score']
            pending_game_over = True
        save()

    def finish_game_over():
        reward = max(0, math.floor(int(state['score']) / 1.75))
        stop_visual_corruption()
        restore_corrupted_textures()
        try:
            import tkinter as tk
            from tkinter import messagebox
            dialog_root = tk.Tk()
            dialog_root.withdraw()
            dialog_root.attributes('-topmost', True)
            dialog_root.update_idletasks()
            dialog_root.lift()
            dialog_root.focus_force()
            dialog_root.update()
            messagebox.showinfo(
                "Mario's Poppin' Some Heads!",
                f'You ran out of lives!\n\nFinal score: {state["score"]}\nMarioCoins earned: {reward}',
                parent=dialog_root,
            )
            dialog_root.destroy()
        except Exception as exc:
            print(f'Poppin Heads loss dialog failed: {type(exc).__name__}: {exc}', flush=True)
        pygame.mixer.music.stop()
        application.quit()

    def update():
        nonlocal ball, velocity, pot_direction, shots_until_pot, pot_active, round_elapsed, shot_elapsed, head_chasing
        nonlocal trampoline_active, trampoline_direction, trampoline_behavior, trampoline_behavior_timer, throws_until_trampoline
        nonlocal pending_game_over, ball_hit_count, first_hit_clear_awarded, move_popped
        nonlocal sabotage_target
        nonlocal debug_hotkey_latched
        nonlocal extra_ball_armed, extra_ball_cost, extra_balls
        nonlocal cat_spawn_timer, cat_pad_active, throws_until_cat_pad, cats_forced_next_round, cat_pad_waiting, cat_pad_channel, cat_pad_consumed
        nonlocal slimy_stuck_remaining, slimy_stuck_x, slimy_stuck_y, slimy_stuck_direction, slimy_stuck_angle, slimy_stuck_pop, slimy_stuck_peg
        update_visual_corruption()
        control_down = bool(held_keys['control'] or held_keys['left control'] or held_keys['right control'])
        f1_down = bool(held_keys['f1'])
        if control_down and f1_down and not debug_hotkey_latched:
            set_debug_mode(not debug_mode)
            debug_hotkey_latched = True
        elif not f1_down:
            debug_hotkey_latched = False
        if shop_open:
            return
        round_elapsed += time.dt
        if ball is not None or extra_balls:
            shot_elapsed += time.dt
        else:
            shot_elapsed = 0.0
        header.text = f"Level {state['level']}    Lives {state['lives']}    Score {state['score']}    PegCoins {state['pegcoins']}"
        slime_notice.enabled = state.get('sabotage') == 'slimy_ball'
        lag_notice.enabled = lag_effect_active and turn_active
        lives_fill.scale_x = 2.1 * max(0, min(1, state['lives'] / 26))
        lives_fill.x = -3.72 - (2.1 - lives_fill.scale_x) / 2
        level_fill.scale_x = 2.1 * max(0, min(1, len([p for p in pegs if p.enabled]) / max(1, len(pegs))))
        level_fill.x = 3.72 - (2.1 - level_fill.scale_x) / 2
        pot.x += pot_direction * time.dt * 1.35
        pot_label.x = pot.x
        pot_limit = max(.5, 4.8 - float(state['pot_width']) / 2)
        if abs(pot.x) > pot_limit:
            pot.x = max(-pot_limit, min(pot_limit, pot.x))
            pot_direction *= -1
        if trampoline_active:
            trampoline_behavior_timer -= time.dt
            if trampoline_behavior_timer <= 0:
                trampoline_behavior = random.choice(('roam', 'turn', 'chase'))
                trampoline_behavior_timer = random.uniform(1.5, 3.5)
                if trampoline_behavior == 'turn':
                    trampoline_direction *= -1
            if trampoline_behavior == 'chase' and ball is not None:
                trampoline.x += max(-1, min(1, ball.x - trampoline.x)) * time.dt * 1.5
            else:
                trampoline.x += trampoline_direction * time.dt * 1.35
            trampoline_limit = max(.8, 4.7 - trampoline.scale_x / 2)
            if abs(trampoline.x) > trampoline_limit:
                trampoline.x = max(-trampoline_limit, min(trampoline_limit, trampoline.x))
                trampoline_direction *= -1
            trampoline_label.x = trampoline.x
        if cat_pad_active:
            cat_pad.x += trampoline_direction * time.dt * .85
            cat_pad_limit = max(.8, 4.7 - cat_pad.scale_x / 2)
            if abs(cat_pad.x) > cat_pad_limit:
                cat_pad.x = max(-cat_pad_limit, min(cat_pad_limit, cat_pad.x))
                trampoline_direction *= -1
            cat_pad_label.x = cat_pad.x
        update_portal_drag()
        update_aim_preview()
        update_lag_payload()
        sequence_active = update_audio_sequence()
        if shop_open:
            return
        if cat_pad_waiting:
            if cat_pad_channel is None or not cat_pad_channel.get_busy():
                cat_pad_waiting = False
                cat_pad_channel = None
                advance_level()
            return
        if pending_game_over:
            if not sequence_active and not effect_channels:
                pending_game_over = False
                finish_game_over()
            return
        if cats_active_round:
            cat_spawn_timer += time.dt
            cat_spawn_interval = .5 if lag_effect_active else 1.0
            if cat_spawn_timer >= cat_spawn_interval:
                cat_spawn_timer -= cat_spawn_interval
                spawn_cat()
            targets = []
            if ball is not None:
                targets.append(ball)
            targets.extend(extra['entity'] for extra in extra_balls)
            target = min(targets, key=lambda item: item.y) if targets else None
            for cat in list(cats):
                cat_entity = cat['entity']
                if swing_holds(cat_entity) or swing_queued(cat_entity):
                    continue
                cat_velocity = cat.setdefault('velocity', Vec3(cat.get('vx', 0.0), cat.get('vy', 0.0), 0))
                cat_velocity.y -= 9.8 * time.dt
                cat_velocity.x *= .985
                previous_x, previous_y = cat_entity.x, cat_entity.y
                cat_entity.x += cat_velocity.x * time.dt
                cat_entity.y += cat_velocity.y * time.dt
                teleport_entity(cat_entity, cat_velocity)
                if attach_ball_to_rope(cat_entity, cat_velocity, previous_x, previous_y):
                    cat['vx'], cat['vy'] = cat_velocity.x, cat_velocity.y
                    continue
                check_orb_collision(cat_entity, cat_velocity, allow_swing=True)
                cat['vx'], cat['vy'] = cat_velocity.x, cat_velocity.y
                if swing_holds(cat_entity):
                    continue
                if target is not None:
                    cat_distance = math.hypot(target.x - cat_entity.x, target.y - cat_entity.y)
                    if cat_distance < .6:
                        cat_catch(target, cat_entity)
                        targets = [item for item in targets if item is not target]
                        target = min(targets, key=lambda item: item.y) if targets else None
                if abs(cat_entity.x) > 6.0 or cat_entity.y < -6.1 or cat_entity.y > 6.2:
                    play_cat_meow(cat_entity)
                    release_entity_audio(cat_entity, stop=False)
                    destroy(cat_entity)
                    cats.remove(cat)
        skip_button.enabled = bool((ball is not None or extra_balls) and shot_elapsed >= 10.0 and not shop_open)
        update_ball_order_labels()
        if ball is None and not extra_balls:
            head_chasing = False
            for peg in pegs:
                peg.fleeing = False
        if sabotage_active and state.get('sabotage') == 'moving_pegs':
            for index, peg in enumerate(pegs):
                peg_velocity = getattr(peg, 'roam_velocity', Vec3(0, 0, 0))
                if ball is not None and getattr(peg, 'fleeing', False):
                    away_x = peg.x - ball.x
                    away_y = peg.y - ball.y
                    away_distance = max(.001, math.hypot(away_x, away_y))
                    peg_target = Vec3(
                        peg.x + away_x / away_distance * 2,
                        peg.y + away_y / away_distance * 2,
                        0,
                    )
                else:
                    peg_target = getattr(peg, 'roam_target', Vec3(0, 0, 0))
                target_delta = Vec3(peg_target.x - peg.x, peg_target.y - peg.y, 0)
                target_distance = math.hypot(target_delta.x, target_delta.y)
                if target_distance < .3:
                    peg.roam_target = Vec3(random.uniform(-4.25, 4.25), random.uniform(-4.0, 4.0), 0)
                    target_delta = Vec3(peg.roam_target.x - peg.x, peg.roam_target.y - peg.y, 0)
                    target_distance = max(.001, math.hypot(target_delta.x, target_delta.y))
                roam_speed = 1.15 + math.hypot(peg_velocity.x, peg_velocity.y) * .18
                if getattr(peg, 'gold', False):
                    roam_speed *= 2
                peg.x += target_delta.x / target_distance * roam_speed * time.dt
                peg.y += target_delta.y / target_distance * roam_speed * time.dt
                teleport_entity(peg, getattr(peg, 'roam_velocity', None))
                peg.x = max(-4.35, min(4.35, peg.x))
                peg.y = max(-4.05, min(4.05, peg.y))
        elif sabotage_active and state.get('sabotage') == 'rushing_head' and sabotage_entity is not None:
            sabotage_entity.enabled = True
            if ball is not None and head_chasing:
                to_target = Vec3(ball.x - sabotage_entity.x, ball.y - sabotage_entity.y, 0)
            else:
                to_target = Vec3(
                    sabotage_target.x - sabotage_entity.x,
                    sabotage_target.y - sabotage_entity.y,
                    0,
                )
            distance_to_target = math.hypot(to_target.x, to_target.y)
            if distance_to_target < .35:
                sabotage_target = Vec3(
                    random.uniform(-4.1, 4.1), random.uniform(-3.8, 3.8), -.05
                )
            elif distance_to_target > 0:
                speed = 3.1 if ball is not None and head_chasing else 6.2
                previous_head_x, previous_head_y = sabotage_entity.x, sabotage_entity.y
                sabotage_entity.x += to_target.x / distance_to_target * speed * time.dt
                sabotage_entity.y += to_target.y / distance_to_target * speed * time.dt
                teleported = teleport_entity(sabotage_entity, sabotage_velocity)
                if sabotage_sprite is not None and getattr(sabotage_sprite, 'enabled', False):
                    if teleported:
                        movement_x, movement_y = to_target.x, to_target.y
                    else:
                        movement_x = sabotage_entity.x - previous_head_x
                        movement_y = sabotage_entity.y - previous_head_y
                    movement_length = math.hypot(movement_x, movement_y)
                    if movement_length > 1e-5:
                        sabotage_sprite.rotation_z = math.degrees(
                            math.atan2(movement_y, movement_x)
                        )
            if (sabotage_channel is not None and plane_sound is not None
                    and not sabotage_sound_suppressed and not sabotage_channel.get_busy()):
                sabotage_channel.play(plane_sound, loops=-1)
            if ball is not None and ((sabotage_entity.x - ball.x) ** 2 + (sabotage_entity.y - ball.y) ** 2 < .75 ** 2):
                remove_ball_order_label(ball)
                release_entity_audio(ball)
                destroy(ball)
                ball = None
                if extra_ball_armed:
                    state['pegcoins'] += extra_ball_cost
                    extra_ball_armed = False
                    extra_ball_cost = 0
                head_chasing = False
                clear_ball_afterimages()
                add_sabotage_peg()
                state['lives'] -= 1
                play_crash_interrupt()
                if state['lives'] <= 0:
                    state['game_over'] = True
                    state['loss_score'] = state['score']
                    pending_game_over = True
                save()
                return
        update_swing_riders()
        for fiery_peg in list(fiery_pegs):
            if swing_holds(fiery_peg) or swing_queued(fiery_peg):
                continue
            fiery_peg.smoke_phase += time.dt
            launch_remaining = float(getattr(fiery_peg, 'sling_launch_remaining', 0.0))
            if launch_remaining > 0.0:
                fiery_peg.sling_launch_remaining = max(0.0, launch_remaining - time.dt)
                fiery_peg.velocity.y -= 15.5 * time.dt
                fiery_peg.velocity.x *= math.exp(-0.12 * time.dt)
                previous_x, previous_y = fiery_peg.x, fiery_peg.y
                next_x = previous_x + fiery_peg.velocity.x * time.dt
                next_y = previous_y + fiery_peg.velocity.y * time.dt
                fire_radius = .28
                wall_left = -4.7 + fire_radius
                wall_right = 4.7 - fire_radius
                if next_x < wall_left:
                    next_x = wall_left
                    fiery_peg.velocity.x = abs(fiery_peg.velocity.x) * .94
                elif next_x > wall_right:
                    next_x = wall_right
                    fiery_peg.velocity.x = -abs(fiery_peg.velocity.x) * .94
                if next_y > 5.35 - fire_radius:
                    next_y = 5.35 - fire_radius
                    fiery_peg.velocity.y = -abs(fiery_peg.velocity.y) * .94
                fiery_peg.x, fiery_peg.y = next_x, next_y
                for peg in pegs:
                    offset_x = fiery_peg.x - peg.x
                    offset_y = fiery_peg.y - peg.y
                    minimum_distance = fire_radius + (.31 if getattr(peg, 'gold', False) else .28)
                    distance = math.hypot(offset_x, offset_y)
                    if distance >= minimum_distance:
                        continue
                    if distance < .0001:
                        normal_x, normal_y = 0.0, 1.0
                    else:
                        normal_x, normal_y = offset_x / distance, offset_y / distance
                    fiery_peg.x = peg.x + normal_x * minimum_distance
                    fiery_peg.y = peg.y + normal_y * minimum_distance
                    approach = fiery_peg.velocity.x * normal_x + fiery_peg.velocity.y * normal_y
                    if approach < 0.0:
                        fiery_peg.velocity.x = (fiery_peg.velocity.x - 1.9 * approach * normal_x) * .94
                        fiery_peg.velocity.y = (fiery_peg.velocity.y - 1.9 * approach * normal_y) * .94
                teleport_entity(fiery_peg, fiery_peg.velocity)
                if fiery_peg.y < -6.2 or abs(fiery_peg.x) > 6.3:
                    release_entity_audio(fiery_peg, stop=False)
                    if fiery_peg in fiery_pegs:
                        fiery_pegs.remove(fiery_peg)
                    destroy(fiery_peg)
                    continue
                for index, smoke in enumerate(fiery_peg.smoke):
                    smoke.y = .55 + ((fiery_peg.smoke_phase * 2.3 + index * .18) % .95)
                    smoke.x = (index - 2) * .15 + math.sin(fiery_peg.smoke_phase * 5.5 + index) * .11
                continue
            target = ball
            if target is None and extra_balls:
                target = extra_balls[0]['entity']
            if target is not None:
                dx = target.x - fiery_peg.x
                dy = target.y - fiery_peg.y
                distance_to_target = max(.001, math.hypot(dx, dy))
                fiery_peg.velocity.x = dx / distance_to_target * .85
                fiery_peg.velocity.y = dy / distance_to_target * .85
                previous_x, previous_y = fiery_peg.x, fiery_peg.y
                fiery_peg.x += fiery_peg.velocity.x * time.dt
                fiery_peg.y += fiery_peg.velocity.y * time.dt
                teleport_entity(fiery_peg, fiery_peg.velocity)
                attach_ball_to_rope(fiery_peg, fiery_peg.velocity, previous_x, previous_y)
            for index, smoke in enumerate(fiery_peg.smoke):
                smoke.y = .55 + ((fiery_peg.smoke_phase * 2.3 + index * .18) % .95)
                smoke.x = (index - 2) * .15 + math.sin(fiery_peg.smoke_phase * 5.5 + index) * .11
        for extra in list(extra_balls):
            entity = extra['entity']
            extra_velocity = extra['velocity']
            if swing_holds(entity):
                continue
            if state.get('sabotage') == 'slimy_ball' and extra['slime_remaining'] > 0.0:
                extra['slime_remaining'] -= time.dt
                extra['slime_angle'] += time.dt * extra['slime_direction'] * 2.4
                entity.x = extra['slime_x'] + math.cos(extra['slime_angle']) * .49
                entity.y = extra['slime_y'] + math.sin(extra['slime_angle']) * .49
                if extra['slime_remaining'] <= 0.0:
                    if extra['slime_pop'] and extra['slime_peg'] in pegs:
                        pop_peg_at(extra['slime_x'], extra['slime_y'], allow_stick=False)
                    extra_velocity.x = extra['slime_direction'] * .8
                    extra_velocity.y = -.7
                continue
            gravity = 16.0 if state.get('sabotage') == 'slimy_ball' else 15.5
            extra_velocity.y -= gravity * time.dt
            if state.get('sabotage') == 'slimy_ball':
                extra_velocity.x *= .997
                extra_velocity.y *= .999
            previous_x, previous_y = entity.x, entity.y
            next_x = previous_x + extra_velocity.x * time.dt
            next_y = previous_y + extra_velocity.y * time.dt
            if abs(next_x) > 4.7:
                extra_velocity.x *= -.92
                next_x = max(-4.7, min(4.7, next_x))
            hit = pop_peg_at(next_x, next_y, extra)
            if hit is not None:
                offset_x, offset_y, combined_radius, stuck = hit
                normal_length = max(.001, math.hypot(offset_x, offset_y))
                normal_x, normal_y = offset_x / normal_length, offset_y / normal_length
                if not stuck:
                    dot_velocity = extra_velocity.x * normal_x + extra_velocity.y * normal_y
                    collision_resistance = .94 if state.get('sabotage') == 'slimy_ball' else .985
                    extra_velocity.x = (extra_velocity.x - 1.82 * dot_velocity * normal_x) * collision_resistance
                    extra_velocity.y = (extra_velocity.y - 1.82 * dot_velocity * normal_y) * collision_resistance
                entity.x = next_x + normal_x * (combined_radius + .015)
                entity.y = next_y + normal_y * (combined_radius + .015)
            else:
                entity.x, entity.y = next_x, next_y
            entity.x, entity.y = next_x, next_y
            teleport_entity(entity, extra_velocity)
            if attach_ball_to_rope(entity, extra_velocity, previous_x, previous_y):
                continue
            check_orb_collision(entity, extra_velocity)
            if check_fiery_peg_collision(entity):
                continue
            if entity.y >= -5.7:
                continue
            ball_half_width = .22
            collision_margin = .1
            caught_cat_pad = (
                cat_pad_active
                and abs(entity.x - cat_pad.x) <= float(cat_pad.scale_x) * .5 + ball_half_width + collision_margin
            )
            if caught_cat_pad:
                cats_forced_next_round = True
                cat_pad_consumed = True
                cat_pad_active = False
                throws_until_cat_pad = random.randint(1, 3)
                cat_pad.enabled = False
                cat_pad_label.enabled = False
                cat_pad_channel = disappointment_sound.play() if disappointment_sound is not None else None
                if not pegs:
                    cat_pad_waiting = True
                    remove_ball_order_label(entity)
                    release_entity_audio(entity)
                    destroy(entity)
                    extra_balls.remove(extra)
                    if ball is not None:
                        remove_ball_order_label(ball)
                        release_entity_audio(ball)
                        destroy(ball)
                        ball = None
                    for remaining in extra_balls:
                        remove_ball_order_label(remaining['entity'])
                        release_entity_audio(remaining['entity'])
                        destroy(remaining['entity'])
                    extra_balls = []
                    clear_ball_afterimages()
                    return
            caught_trampoline = (
                trampoline_active
                and abs(entity.x - trampoline.x) <= (
                    float(trampoline.scale_x) * .5 + ball_half_width + collision_margin
                )
            )
            if caught_trampoline:
                entity.y = -5.18
                extra_velocity.y = math.sqrt(2 * 15.5 * max(0.0, 5.1 - entity.y)) * .97
                extra_velocity.x *= .92
                play_overlap(trampoline_sound)
                continue
            if trampoline_active:
                trampoline_active = False
                throws_until_trampoline = random.randint(1, 3)
                trampoline.enabled = False
                trampoline_label.enabled = False
            if cat_pad_active:
                cat_pad_active = False
                throws_until_cat_pad = random.randint(1, 3)
                cat_pad.enabled = False
                cat_pad_label.enabled = False
            caught_pot = (
                pot_active
                and abs(entity.x - pot.x) <= (
                    float(state['pot_width']) * .5 + ball_half_width + collision_margin
                )
            )
            play_crash_interrupt(pacer_sound if caught_pot else None)
            if caught_pot:
                state['lives'] += 1
            else:
                state['lives'] -= 1
                pot_active = False
                shots_until_pot = random.randint(1, 5)
                pot.enabled = False
                pot_label.enabled = False
            remove_ball_order_label(entity)
            release_entity_audio(entity)
            destroy(entity)
            extra_balls.remove(extra)
            if state['lives'] <= 0:
                state['game_over'] = True
                state['loss_score'] = state['score']
                pending_game_over = True
        if ball is None and not extra_balls:
            if turn_active:
                complete_turn()
            return
        if ball is None:
            return
        if swing_holds(ball):
            update_ball_order_labels()
            return
        if state.get('sabotage') == 'slimy_ball' and slimy_stuck_remaining > 0.0:
            slimy_stuck_remaining -= time.dt
            slimy_stuck_angle += time.dt * slimy_stuck_direction * 2.4
            ball.x = slimy_stuck_x + math.cos(slimy_stuck_angle) * .49
            ball.y = slimy_stuck_y + math.sin(slimy_stuck_angle) * .49
            if slimy_stuck_remaining <= 0.0:
                if slimy_stuck_pop and slimy_stuck_peg in pegs:
                    pop_peg_at(slimy_stuck_x, slimy_stuck_y, allow_stick=False)
                velocity = Vec3(slimy_stuck_direction * .8, -.7, 0)
                slimy_stuck_peg = None
            update_ball_order_labels()
            return
        previous_x, previous_y = ball.x, ball.y
        gravity = 16.0 if state.get('sabotage') == 'slimy_ball' else 15.5
        velocity.y -= gravity * time.dt
        if state.get('sabotage') == 'slimy_ball':
            velocity.x *= .997
            velocity.y *= .999
        next_x = previous_x + velocity.x * time.dt
        next_y = previous_y + velocity.y * time.dt
        if abs(next_x) > 4.7:
            velocity.x *= -.92
            next_x = max(-4.7, min(4.7, next_x))
        dx_segment = next_x - previous_x
        dy_segment = next_y - previous_y
        segment_length_sq = dx_segment * dx_segment + dy_segment * dy_segment
        collided = False
        for peg in list(pegs):
            if segment_length_sq <= 1e-12:
                closest_x, closest_y = previous_x, previous_y
            else:
                projection = ((peg.x - previous_x) * dx_segment + (peg.y - previous_y) * dy_segment) / segment_length_sq
                projection = max(0.0, min(1.0, projection))
                closest_x = previous_x + projection * dx_segment
                closest_y = previous_y + projection * dy_segment
            offset_x, offset_y = closest_x - peg.x, closest_y - peg.y
            combined_radius = .48 if getattr(peg, 'gold', False) else .465
            if offset_x * offset_x + offset_y * offset_y <= combined_radius * combined_radius:
                if (
                    state.get('sabotage') == 'slimy_ball'
                    and slimy_stuck_remaining <= 0.0
                    and random.random() < .5
                ):
                    slimy_stuck_remaining = .25
                    if getattr(peg, 'slime_glob', False):
                        slimy_stuck_remaining = .35
                    slimy_stuck_x = peg.x
                    slimy_stuck_y = peg.y
                    slimy_stuck_direction = 1.0 if peg.x < 0 else -1.0
                    slimy_stuck_angle = math.atan2(closest_y - peg.y, closest_x - peg.x)
                    slimy_stuck_pop = random.random() < .5
                    slimy_stuck_peg = peg
                    peg.slime_glob = True
                    ball.x = peg.x
                    ball.y = peg.y
                    velocity = Vec3(0, 0, 0)
                    collided = True
                    save()
                    break
                board_was_full = len(pegs) == level_start_peg_count
                ball_hit_count += 1
                gold = getattr(peg, 'gold', False)
                peg_x, peg_y = peg.x, peg.y
                pending = [peg]
                queued = {id(peg)}
                gold_pops = 0
                while pending:
                    popped = pending.pop(0)
                    if popped not in pegs:
                        continue
                    popped_x, popped_y = popped.x, popped.y
                    popped_gold = bool(getattr(popped, 'gold', False))
                    destroy(popped)
                    pegs.remove(popped)
                    move_popped += 1
                    state['score'] += 15 if popped_gold else 5
                    state['pegcoins'] += 25 if popped_gold else 5
                    play_overlap(pop_sound)
                    if not popped_gold:
                        play_pong()
                        continue
                    gold_pops += 1
                    play_overlap(gold_peg_sound)
                    play_overlap(gold_sound)
                    for other in list(pegs):
                        if id(other) in queued:
                            continue
                        ray_x, ray_y = other.x - popped_x, other.y - popped_y
                        angle = math.atan2(ray_y, ray_x)
                        ray_angle = round(angle / (math.pi / 4)) * (math.pi / 4)
                        distance_from_ray = abs(
                            ray_x * math.sin(ray_angle) - ray_y * math.cos(ray_angle)
                        )
                        if distance_from_ray <= .34:
                            queued.add(id(other))
                            pending.append(other)
                if board_was_full and ball_hit_count == 1 and not pegs:
                    first_hit_clear_awarded = True
                    queue_announcement(first_hit_sound)
                elif board_full_at_shot and not pegs:
                    print('Poppin Heads: First turn clear qualified', flush=True)
                    queue_announcement(first_turn_sound)
                if not pegs and trampoline_active:
                    trampoline_active = False
                    throws_until_trampoline = random.randint(1, 3)
                    trampoline.enabled = False
                    trampoline_label.enabled = False
                if gold_pops > 1:
                    queue_announcement(chain_sound)
                normal_length = math.hypot(offset_x, offset_y)
                if normal_length < 1e-6:
                    normal_x, normal_y = -velocity.x, -velocity.y
                    normal_length = max(1e-6, math.hypot(normal_x, normal_y))
                else:
                    normal_x, normal_y = offset_x, offset_y
                normal_x /= normal_length
                normal_y /= normal_length
                dot_velocity = velocity.x * normal_x + velocity.y * normal_y
                collision_resistance = .94 if state.get('sabotage') == 'slimy_ball' else .985
                velocity.x = (velocity.x - 1.82 * dot_velocity * normal_x) * collision_resistance
                velocity.y = (velocity.y - 1.82 * dot_velocity * normal_y) * collision_resistance
                ball.x = closest_x + normal_x * (combined_radius + .015)
                ball.y = closest_y + normal_y * (combined_radius + .015)
                collided = True
                save()
                break
        if not collided:
            ball.x = next_x
            ball.y = next_y
        teleport_entity(ball, velocity)
        if attach_ball_to_rope(ball, velocity, previous_x, previous_y):
            update_ball_order_labels()
            return
        check_orb_collision(ball, velocity)
        if check_fiery_peg_collision(ball):
            if ball is None and not extra_balls:
                complete_turn()
            return
        resolve_ball_collisions()
        update_ball_order_labels()
        if ball is not None:
            ball_trail_positions.insert(0, (ball.x, ball.y))
            del ball_trail_positions[14:]
            for index, afterimage in enumerate(ball_afterimages):
                trail_index = min(len(ball_trail_positions) - 1, 2 + index * 2)
                afterimage.x, afterimage.y = ball_trail_positions[trail_index]
        if ball.y < -5.7:
            ball_half_width = .22
            collision_margin = .1
            caught_cat_pad = (
                cat_pad_active
                and abs(ball.x - cat_pad.x) <= float(cat_pad.scale_x) * .5 + ball_half_width + collision_margin
            )
            if caught_cat_pad:
                cats_forced_next_round = True
                cat_pad_consumed = True
                cat_pad_active = False
                throws_until_cat_pad = random.randint(1, 3)
                cat_pad.enabled = False
                cat_pad_label.enabled = False
                cat_pad_channel = disappointment_sound.play() if disappointment_sound is not None else None
                if not pegs:
                    cat_pad_waiting = True
                    remove_ball_order_label(ball)
                    release_entity_audio(ball)
                    destroy(ball)
                    ball = None
                    for remaining in extra_balls:
                        remove_ball_order_label(remaining['entity'])
                        release_entity_audio(remaining['entity'])
                        destroy(remaining['entity'])
                    extra_balls = []
                    clear_ball_afterimages()
                    return
            caught_trampoline = (
                trampoline_active
                and abs(ball.x - trampoline.x) <= (
                    float(trampoline.scale_x) * .5 + ball_half_width + collision_margin
                )
            )
            if caught_trampoline:
                ball.y = -5.18
                return_height = max(0.0, 5.1 - ball.y)
                velocity.y = math.sqrt(2 * 15.5 * return_height) * .97
                velocity.x *= .92
                play_overlap(trampoline_sound)
                return
            if trampoline_active:
                trampoline_active = False
                throws_until_trampoline = random.randint(1, 3)
                trampoline.enabled = False
                trampoline_label.enabled = False
            if cat_pad_active:
                cat_pad_active = False
                throws_until_cat_pad = random.randint(1, 3)
                cat_pad.enabled = False
                cat_pad_label.enabled = False
            if extra_ball_armed:
                state['pegcoins'] += extra_ball_cost
                extra_ball_armed = False
                extra_ball_cost = 0
            caught_pot = (
                pot_active
                and abs(ball.x - pot.x) <= (
                    float(state['pot_width']) * .5 + ball_half_width + collision_margin
                )
            )
            play_crash_interrupt(pacer_sound if caught_pot else None)
            if caught_pot:
                state['lives'] += 1
            else:
                state['lives'] -= 1
                pot_active = False
                shots_until_pot = random.randint(1, 5)
                pot.enabled = False
                pot_label.enabled = False
            remove_ball_order_label(ball)
            release_entity_audio(ball)
            destroy(ball)
            ball = None
            head_chasing = False
            clear_ball_afterimages()
            if extra_balls:
                save()
                return
            complete_turn()

    set_debug_mode(False)
    build_level()
    print(f'Poppin Heads scene ready: {len(pegs)} pegs, camera at {tuple(camera.position)}, rotation {tuple(camera.rotation)}', flush=True)
    import __main__
    __main__.input = input
    __main__.update = update
    app.run()


def run_ursina_from_cli():
    try:
        run_ursina_game(
        sys.argv[2] if len(sys.argv) > 2 else '',
        int(sys.argv[3]) if len(sys.argv) > 3 else 0,
        sys.argv[4] if len(sys.argv) > 4 else '',
        sys.argv[5] if len(sys.argv) > 5 else '',
        sys.argv[6] if len(sys.argv) > 6 else '',
        sys.argv[7] if len(sys.argv) > 7 else '',
        sys.argv[8] if len(sys.argv) > 8 else '',
        sys.argv[9] if len(sys.argv) > 9 else '',
        sys.argv[10] if len(sys.argv) > 10 else '',
        sys.argv[11] if len(sys.argv) > 11 else '',
        sys.argv[12] if len(sys.argv) > 12 else '',
        sys.argv[13] if len(sys.argv) > 13 else '',
        sys.argv[14] if len(sys.argv) > 14 else '',
        sys.argv[15] if len(sys.argv) > 15 else '',
        sys.argv[16] if len(sys.argv) > 16 else '',
        sys.argv[17] if len(sys.argv) > 17 else '',
        sys.argv[18] if len(sys.argv) > 18 else '',
        sys.argv[19] if len(sys.argv) > 19 else '',
        )
    except Exception:
        traceback.print_exc()
        play_exception_shutdown_sound(sys.argv[18] if len(sys.argv) > 18 else '')
        raise


if __name__ == '__main__' and len(sys.argv) >= 2 and sys.argv[1] == '--ursina':
    run_ursina_from_cli()
