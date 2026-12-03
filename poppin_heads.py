import math
import random
import json
import io
import os
import subprocess
import sys
import threading
from pathlib import Path


ACTION = 'poppin_heads'
TITLE = "Mario's Poppin' Some Heads!"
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
                payload = json.loads(self.autosave_path.read_text(encoding='utf-8'))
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
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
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
                temporary = self.autosave_path.with_suffix('.tmp')
                temporary.write_text(json.dumps(payload), encoding='utf-8')
                temporary.replace(self.autosave_path)
            except OSError:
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
                 prepared_sounds=None):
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
                payload = json.loads(Path(self.autosave_path).read_text(encoding='utf-8'))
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
                    Path(self.autosave_path).write_text(json.dumps(payload), encoding='utf-8')
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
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
            payload = json.loads(Path(self.autosave_path).read_text(encoding='utf-8'))
            return (
                f"Score: {int(payload.get('score', 0))} - "
                f"Stage: {int(payload.get('level', 1))} - "
                f"Turn: {int(payload.get('shot_number', 0))}"
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return 'Score: 0 - Stage: 1 - Turn: 0'


def create_poppin_heads_window(QtCore, QtWidgets, on_close, add_coins=None,
                               get_coins=None, autosave_path=None, on_loss=None,
                               pong_sound=None, gold_sound=None, chain_sound=None,
                               clear_sound=None, crash_sound=None, kaching_sound=None,
                               first_hit_sound=None, first_turn_sound=None,
                               get_vocoder_midi=None, prepared_sounds=None):
    return UrsinaPoppinWindow(
        QtCore, autosave_path, on_close, add_coins, get_coins, on_loss,
        pong_sound, gold_sound, chain_sound, clear_sound, crash_sound, kaching_sound,
        first_hit_sound, first_turn_sound, get_vocoder_midi, prepared_sounds,
    )


def run_ursina_game(autosave_path, initial_pegcoins=0, pong_sound_path='',
                    pong_variants_path='', gold_sound_path='', chain_sound_path='', clear_sound_path='',
                    crash_sound_path='', kaching_sound_path='', first_hit_sound_path='',
                    first_turn_sound_path='', plane_sound_path='', pacer_sound_path='', vocoder_midi_path=''):
    from panda3d.core import loadPrcFileData, SamplerState, AntialiasAttrib
    from ursina.texture import Texture
    loadPrcFileData('', 'audio-library-name null')
    from ursina import Ursina, Entity, Text, Button, color, mouse, held_keys, time, Vec3, camera, window, destroy, distance, application, scene, load_texture
    from ursina.shaders import unlit_shader
    try:
        from ursina import DirectionalLight, AmbientLight
    except ImportError:
        DirectionalLight = AmbientLight = None

    app = Ursina(borderless=False, fullscreen=False, size=(960, 720), vsync=True,
                 show_ursina_splash=False, editor_ui_enabled=False)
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
    pop_sound = None
    gold_peg_sound = None
    trampoline_sound = None
    pong_sounds = []
    pong_variant_index = 0
    effect_channels = []
    announcement_queue = []
    announcement_channel = None
    sabotage_channel = None
    sabotage_target = Vec3(0, 0, 0)
    try:
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
        pygame.mixer.set_num_channels(max(64, pygame.mixer.get_num_channels()))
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
        pop_path = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'pop.ogg'
        gold_peg_path = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'gold.ogg'
        pop_sound = load_effect_sound(pop_path, gain_db=7.5)
        gold_peg_sound = load_effect_sound(gold_peg_path)
        trampoline_path = Path(__file__).resolve().parent / 'assets' / 'poppin' / 'BOING.wav'
        trampoline_sound = load_effect_sound(trampoline_path)
        print(
            'Poppin Heads sounds: '
            f'pong={pong_sound is not None} gold={gold_sound is not None} '
            f'chain={chain_sound is not None} clear={clear_sound is not None} '
            f'crash={crash_sound is not None} first-hit={first_hit_sound is not None} '
            f'first-turn={first_turn_sound is not None} plane={plane_sound is not None} '
            f'pacer={pacer_sound is not None} pop={pop_sound is not None} '
            f'gold-pop={gold_peg_sound is not None} '
            f'boing={trampoline_sound is not None} '
            f'kaching={kaching_sound is not None}',
            flush=True,
        )
    except Exception as exc:
        print(f'Poppin Heads sound initialization failed: {type(exc).__name__}: {exc}', flush=True)

    bgm_paths = [
        Path(__file__).resolve().parent / 'assets' / 'poppin' / f'bgm{index}.ogg'
        for index in range(1, 4)
    ]
    bgm_enabled = False
    bgm_index = 0
    music_chord_armed = False

    def set_bgm_enabled(enabled):
        nonlocal bgm_enabled
        bgm_enabled = bool(enabled)
        if not bgm_enabled:
            pygame.mixer.music.stop()
            return
        path = bgm_paths[bgm_index]
        if path.is_file():
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.play(loops=-1)

    def select_bgm(index):
        nonlocal bgm_index
        bgm_index = index % len(bgm_paths)
        if bgm_enabled:
            set_bgm_enabled(True)

    def play_overlap(sound):
        if sound is not None:
            channel = sound.play()
            if channel is not None:
                effect_channels.append(channel)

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

    def skip_shot():
        if ball is not None and not shop_open and pending_level_transition is None:
            ball.y = -6.25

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
    window.fps_counter.enabled = False
    camera.orthographic = True
    camera.fov = 14.2
    camera.position = (0, 0, -20)
    camera.clip_plane_near = .1
    camera.clip_plane_far = 1000
    camera.rotation = (0, 0, 0)
    sprite_dir = Path(__file__).resolve().parent / 'assets' / 'poppin'
    sprite_textures = {}
    for sprite_name in ('mariopeg', 'marioball', 'mariofly'):
        sprite_path = sprite_dir / f'{sprite_name}.png'
        texture = Texture(sprite_path, filtering='nearest')
        if texture._texture is None:
            raise RuntimeError(f'Could not load Poppin Heads sprite: {sprite_path}')
        sprite_textures[sprite_name] = texture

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
        return sprite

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
        'move_history': [], 'sabotage': None, 'shot_number': 0,
    }
    if state_path and state_path.is_file():
        try:
            loaded = json.loads(state_path.read_text(encoding='utf-8'))
            if int(loaded.get('version', 0)) < 2:
                loaded['lives'] = 26
            if int(loaded.get('version', 0)) < 4:
                loaded['pot_width'] = max(2.4, float(loaded.get('pot_width', 1.35)))
            if not isinstance(loaded.get('move_history'), list):
                loaded['move_history'] = []
            loaded['version'] = 5
            state.update({key: loaded.get(key, value) for key, value in state.items()})
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
    state['pegcoins'] = max(0, int(initial_pegcoins))
    board = Entity(parent=scene, model='quad', scale=(10, 13), color=color.rgb32(195, 225, 247), z=.35,
                   shader=unlit_shader)
    board_top = Entity(parent=scene, model='quad', scale=(9.96, 3.3), y=4.85,
                       color=color.rgb32(218, 237, 250), z=.34, shader=unlit_shader)
    header = Text(text='', origin=(0, 0), y=.47, scale=1.05, color=color.rgb32(35, 55, 80), z=-2)
    history_text = Text(text='', origin=(-.5, .5), x=-4.82, y=-.18, scale=.42,
                        color=color.rgb32(35, 55, 80), z=-2)
    hint = Text(text='Click anywhere on the board to throw', origin=(0, 0), y=-.47, scale=.72,
                color=color.rgb32(70, 95, 120), z=-2)
    skip_button = Button(parent=camera.ui, text='SKIP!', scale=(.18, .075), y=-.43, z=1,
                         color=color.rgb32(220, 85, 75), text_color=color.white,
                         highlight_color=color.rgb32(240, 110, 95), pressed_color=color.rgb32(190, 55, 50),
                         on_click=skip_shot)
    skip_button.enabled = False
    aim = Entity(parent=scene, model='cube', scale=(.08, .52, .08), color=color.rgb32(45, 125, 215), z=0,
                 shader=unlit_shader)
    launcher = Entity(parent=scene, model='sphere', scale=.38, color=color.rgb32(75, 130, 205),
                      x=0, y=5.12, z=0, shader=unlit_shader)
    trajectory_dots = [Entity(parent=scene, model='sphere', scale=.075, color=color.rgb32(65, 125, 205),
                              z=0, shader=unlit_shader) for _ in range(22)]
    pot = Entity(parent=scene, model='cube', scale=(float(state['pot_width']), .22, .2), color=color.rgb32(65, 185, 110), y=-5.7,
                 z=0, shader=unlit_shader)
    pot_label = Text(parent=scene, text='EXTRA LIFE!', origin=(0, 0), x=0, y=-5.7,
                     scale=6.5, color=color.black, z=-.3, always_on_top=True)
    trampoline = Entity(parent=scene, model='cube', scale=(2.8, .24, .2),
                        color=color.rgb32(127, 255, 212), y=-5.42, z=0,
                        shader=unlit_shader)
    trampoline_label = Text(parent=scene, text='TRAMPOLINE!', origin=(0, 0), x=0, y=-5.42,
                            scale=4.3, color=color.black, z=-.3, always_on_top=True)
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

    def save():
        if state_path:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(state), encoding='utf-8')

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
        nonlocal level_start_peg_count, board_full_at_shot, first_hit_clear_awarded
        nonlocal sabotage_entity, sabotage_sprite, sabotage_velocity, sabotage_target, sabotage_active, sabotage_sound_suppressed, head_chasing, trampoline_active, throws_until_trampoline
        for peg in pegs:
            destroy(peg)
        clear_ball_afterimages()
        if sabotage_entity is not None:
            destroy(sabotage_entity)
            sabotage_entity = None
            sabotage_sprite = None
        if sabotage_channel is not None:
            sabotage_channel.stop()
        sabotage_active = True
        sabotage_sound_suppressed = False
        head_chasing = False
        trampoline.enabled = False
        trampoline_label.enabled = False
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
                attach_sprite(peg, 'mariopeg', color.rgb32(246, 190, 70) if is_gold else color.white, scale=3.0)
                hide_hitbox_render(peg)
                peg.roam_velocity = Vec3(random.uniform(-1.8, 1.8), random.uniform(-1.8, 1.8), 0)
                peg.roam_target = Vec3(random.uniform(-4.25, 4.25), random.uniform(-4.0, 4.0), 0)
                peg.fleeing = False
                pegs.append(peg)
        level_start_peg_count = len(pegs)
        state['sabotage'] = random.choice(('moving_pegs', 'rushing_head')) if state['level'] % 3 == 0 else None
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

    def add_sabotage_peg():
        is_gold = random.random() < max(.05, min(.45, float(state['gold_chance'])))
        peg = Entity(parent=scene, model='sphere', scale=.31 if is_gold else .28,
                     x=random.uniform(-3.8, 3.8), y=random.uniform(-3.5, 3.2), z=0,
                     color=color.rgba32(0, 0, 0, 0),
                     shader=unlit_shader)
        peg.gold = is_gold
        attach_sprite(peg, 'mariopeg', color.rgb32(246, 190, 70) if is_gold else color.white, scale=3.0)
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
                 lambda: state.__setitem__('lives', state['lives'] + 3), lambda: True, .18)
        add_item('Wide EXTRA LIFE pot', 'Makes the moving pot 20% wider.', 75,
                 lambda: state.__setitem__('pot_width', min(4.0, float(state['pot_width']) * 1.2)),
                 lambda: float(state['pot_width']) < 4.0, .045)
        add_item('Lucky gold heads', 'Raises gold-head odds by 5%.', 100,
                 lambda: state.__setitem__('gold_chance', min(.45, float(state['gold_chance']) + .05)),
                 lambda: float(state['gold_chance']) < .45, -.09)
        add_item('Score boost', 'Adds 250 points to this run.', 100,
                 lambda: state.__setitem__('score', state['score'] + 250), lambda: True, -.225)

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

        continue_button = Button(parent=camera.ui, text='Continue', scale=(.25, .075), y=-.36, z=1,
                                 color=color.rgb32(64, 148, 209), text_color=color.white,
                                 highlight_color=color.rgb32(88, 169, 224), on_click=close_shop)
        shop_entities.append(continue_button)
        refresh()
        save()

    def aim_x_from_mouse():
        visible_width = camera.fov * camera.aspect_ratio
        return max(-4.45, min(4.45, mouse.x * visible_width))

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
            dot.enabled = ball is None and dot.y > -5.45 and abs(dot.x) < 4.7

    def shoot():
        nonlocal ball, velocity, shots_until_pot, pot_active, shot_number, ball_hit_count, shot_elapsed, trampoline_active, throws_until_trampoline
        nonlocal board_full_at_shot, first_hit_clear_awarded, move_popped, sabotage_sound_suppressed, head_chasing, trampoline_direction, trampoline_behavior, trampoline_behavior_timer
        if ball is not None or shop_open or pending_level_transition is not None:
            return
        sabotage_sound_suppressed = False
        shot_elapsed = 0.0
        if state.get('sabotage') == 'moving_pegs':
            for peg in pegs:
                peg.fleeing = random.random() < .5
        elif state.get('sabotage') == 'rushing_head':
            head_chasing = random.random() < .5
        x = aim_x_from_mouse()
        ball = Entity(parent=scene, model='sphere', scale=.36, color=color.rgba32(0, 0, 0, 0),
                      shader=unlit_shader, z=0, x=x, y=5.1)
        attach_sprite(ball, 'marioball', scale=2.5)
        hide_hitbox_render(ball)
        clear_ball_afterimages()
        ball_afterimages.extend(
            Entity(parent=scene, model='sphere', scale=.32 - index * .018,
                   color=color.rgba32(22, 31, 43, max(25, 105 - index * 16)),
                   shader=unlit_shader, z=.02, x=x, y=5.1)
            for index in range(5)
        )
        ball_trail_positions.extend([(x, 5.1)] * 14)
        velocity = Vec3((x / 5) * 4.2, -1.4, 0)
        ball_hit_count = 0
        board_full_at_shot = len(pegs) == level_start_peg_count
        first_hit_clear_awarded = False
        move_popped = 0
        for dot in trajectory_dots:
            dot.enabled = False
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
        save()

    def input(key):
        nonlocal music_chord_armed
        if key == 'm' and held_keys['control']:
            music_chord_armed = True
            return
        if music_chord_armed:
            if key in (',', 'comma'):
                set_bgm_enabled(not bgm_enabled)
                music_chord_armed = False
                return
            if key in ('left arrow', 'left'):
                select_bgm(bgm_index - 1)
                music_chord_armed = False
                return
            if key in ('right arrow', 'right'):
                select_bgm(bgm_index + 1)
                music_chord_armed = False
                return
            if key.lower() == 'r':
                select_bgm(0)
                music_chord_armed = False
                return
        if key == 'left mouse down':
            shoot()

    def advance_level():
        nonlocal ball, pending_level_transition
        cleared = not pegs
        if ball is not None:
            destroy(ball)
            ball = None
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

    def finish_game_over():
        reward = max(0, math.floor(int(state['score']) / 1.75))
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
        if shop_open:
            return
        round_elapsed += time.dt
        if ball is not None:
            shot_elapsed += time.dt
        else:
            shot_elapsed = 0.0
        header.text = f"Level {state['level']}    Lives {state['lives']}    Score {state['score']}    PegCoins {state['pegcoins']}"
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
        update_aim_preview()
        sequence_active = update_audio_sequence()
        if shop_open:
            return
        if pending_game_over:
            if not sequence_active and not effect_channels:
                pending_game_over = False
                finish_game_over()
            return
        skip_button.enabled = bool(ball is not None and shot_elapsed >= 10.0 and not shop_open)
        if ball is None:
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
                sabotage_entity.x += to_target.x / distance_to_target * speed * time.dt
                sabotage_entity.y += to_target.y / distance_to_target * speed * time.dt
                if sabotage_sprite is not None:
                    sabotage_sprite.rotation_z = math.degrees(math.atan2(to_target.y, to_target.x))
            if (sabotage_channel is not None and plane_sound is not None
                    and not sabotage_sound_suppressed and not sabotage_channel.get_busy()):
                sabotage_channel.play(plane_sound, loops=-1)
            if ball is not None and ((sabotage_entity.x - ball.x) ** 2 + (sabotage_entity.y - ball.y) ** 2 < .75 ** 2):
                destroy(ball)
                ball = None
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
        if ball is None:
            return
        previous_x, previous_y = ball.x, ball.y
        velocity.y -= 15.5 * time.dt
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
                velocity.x = (velocity.x - 1.82 * dot_velocity * normal_x) * .985
                velocity.y = (velocity.y - 1.82 * dot_velocity * normal_y) * .985
                ball.x = closest_x + normal_x * (combined_radius + .015)
                ball.y = closest_y + normal_y * (combined_radius + .015)
                collided = True
                save()
                break
        if not collided:
            ball.x = next_x
            ball.y = next_y
        if ball is not None:
            ball_trail_positions.insert(0, (ball.x, ball.y))
            del ball_trail_positions[14:]
            for index, afterimage in enumerate(ball_afterimages):
                trail_index = min(len(ball_trail_positions) - 1, 2 + index * 2)
                afterimage.x, afterimage.y = ball_trail_positions[trail_index]
        if ball.y < -5.7:
            caught_trampoline = trampoline_active and abs(ball.x - trampoline.x) < max(.5, float(trampoline.scale_x) * .55)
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
            caught_pot = pot_active and abs(ball.x - pot.x) < max(.4, float(state['pot_width']) * .6)
            play_crash_interrupt(pacer_sound if caught_pot else None)
            if caught_pot:
                state['lives'] += 1
            else:
                state['lives'] -= 1
                pot_active = False
                shots_until_pot = random.randint(1, 5)
                pot.enabled = False
                pot_label.enabled = False
            destroy(ball)
            ball = None
            head_chasing = False
            clear_ball_afterimages()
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
            save()

    build_level()
    print(f'Poppin Heads scene ready: {len(pegs)} pegs, camera at {tuple(camera.position)}, rotation {tuple(camera.rotation)}', flush=True)
    import __main__
    __main__.input = input
    __main__.update = update
    app.run()


if __name__ == '__main__' and len(sys.argv) >= 2 and sys.argv[1] == '--ursina':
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
    )
