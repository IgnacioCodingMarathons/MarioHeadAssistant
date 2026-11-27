import sys
import subprocess
import tempfile
import base64
import hashlib
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from shop import save_item


def idle_frame_path():
    assets = Path(__file__).parent / 'assets'
    output = Path(tempfile.gettempdir()) / 'marioassistant' / 'accessory-idle.png'
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_file():
        return output
    source = assets / 'greeting.avi'
    if not source.is_file():
        source = assets / 'firsttimegreeting.mp4'
    if not source.is_file():
        return None
    try:
        subprocess.run(
            ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(source),
             '-frames:v', '1', '-vf', 'scale=400:260:force_original_aspect_ratio=decrease,\
pad=400:260:(ow-iw)/2:(oh-ih)/2', str(output)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return output if output.is_file() else None


def pixmap_png_bytes(pixmap):
    data = QtCore.QByteArray()
    buffer = QtCore.QBuffer(data)
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, 'PNG')
    buffer.close()
    return bytes(data)


class AnimationTimeline(QtWidgets.QWidget):
    timeChanged = QtCore.Signal(float)
    playingChanged = QtCore.Signal(bool)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(64)
        self.setMaximumHeight(86)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.duration = 10.0
        self.current_time = 0.0
        self.keyframes = []
        self.thumbnails = []
        self.playing = False
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.advance)

    def set_duration(self, duration):
        self.duration = max(0.1, float(duration))
        self.current_time = min(self.current_time, self.duration)
        self.update()

    def set_keyframes(self, keyframes):
        self.keyframes = sorted(round(float(item.get('time', 0)) * 15) / 15 for item in keyframes if isinstance(item, dict))
        self.update()

    def set_thumbnails(self, thumbnails):
        self.thumbnails = thumbnails
        self.update()

    def set_time(self, value):
        self.current_time = max(0.0, min(self.duration, float(value)))
        self.timeChanged.emit(self.current_time)
        self.update()

    def x_to_time(self, x):
        return (max(0, min(self.width(), x)) / max(1, self.width())) * self.duration

    def mousePressEvent(self, event):
        self.set_time(self.x_to_time(event.position().x()))
        self.setFocus()

    def mouseMoveEvent(self, event):
        if event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self.set_time(self.x_to_time(event.position().x()))

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Space:
            self.playing = not self.playing
            self.timer.start() if self.playing else self.timer.stop()
            self.playingChanged.emit(self.playing)
            event.accept()
            return
        super().keyPressEvent(event)

    def advance(self):
        value = self.current_time + self.timer.interval() / 1000.0
        if value >= self.duration:
            value = 0.0
        self.set_time(value)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor('#202124'))
        width = max(1, self.width())
        if self.thumbnails:
            thumb_width = max(1, width / len(self.thumbnails))
            for index, image in enumerate(self.thumbnails):
                painter.drawImage(QtCore.QRectF(index * thumb_width, 20, thumb_width + 1, 36), image)
        for frame in range(int(self.duration * 15) + 1):
            x = round(frame / max(0.1, self.duration) / 15 * width)
            height = 9 if frame % 15 else 16
            painter.setPen(QtGui.QColor('#8a8a8a'))
            painter.drawLine(x, self.height() - height, x, self.height() - 2)
        for timestamp in self.keyframes:
            x = round(timestamp / self.duration * width)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor('#111111'))
            painter.drawEllipse(QtCore.QPointF(x, self.height() / 2), 6, 6)
        playhead_x = round(self.current_time / self.duration * width)
        painter.setPen(QtGui.QPen(QtGui.QColor('#ffcc33'), 2))
        painter.drawLine(playhead_x, 0, playhead_x, self.height())
        painter.setPen(QtGui.QColor('#ffffff'))
        painter.drawText(6, 15, f'{self.current_time:.2f}s / {self.duration:.2f}s')


class AccessoryCanvas(QtWidgets.QGraphicsView):
    changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.scene = QtWidgets.QGraphicsScene(self)
        self.setScene(self.scene)
        self.setMinimumSize(420, 300)
        self.setSceneRect(0, 0, 400, 260)
        self.background = None
        self.stickers = []
        self.assets = {}
        self._drag_item = None
        self._drag_offset = QtCore.QPointF()

    def set_background(self, path):
        self.scene.clear()
        self.background = None
        self.stickers = []
        pix = QtGui.QPixmap(str(path)) if path and Path(path).is_file() else QtGui.QPixmap()
        if not pix.isNull():
            pix = pix.scaled(400, 260, QtCore.Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            QtCore.Qt.TransformationMode.SmoothTransformation)
            self.background = self.scene.addPixmap(pix)
            self.background.setZValue(-10)
        self.changed.emit()

    def set_preview_image(self, image):
        if image is None or image.isNull():
            return
        pix = QtGui.QPixmap.fromImage(image).scaled(
            400, 260, QtCore.Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        if self.background is None:
            self.background = self.scene.addPixmap(pix)
            self.background.setZValue(-10)
        else:
            self.background.setPixmap(pix)

    def add_sticker(self, path, data=None):
        pix = QtGui.QPixmap(str(path))
        if pix.isNull():
            return
        data = data or {}
        raw = Path(path).read_bytes()
        asset_id = str(data.get('asset_ref') or hashlib.sha256(raw).hexdigest()[:16])
        self.assets.setdefault(asset_id, {'filename': str(data.get('filename') or Path(path).name),
                                          'data': base64.b64encode(raw).decode('ascii')})
        if bool(data.get('mirror', False)):
            pix = pix.transformed(QtGui.QTransform(-1, 0, 0, 1, 0, 0))
        item = self.scene.addPixmap(pix)
        item.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        item.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        item.setData(0, str(path))
        item.setData(1, base64.b64encode(raw).decode('ascii'))
        item.setData(2, bool(data.get('mirror', False)))
        item.setData(3, str(data.get('filename') or Path(path).name))
        item.setData(4, asset_id)
        item.setData(5, float(data.get('stretch_x', 1.0)))
        item.setData(6, float(data.get('stretch_y', 1.0)))
        item.setData(7, float(data.get('anchor_x', 0.0)))
        item.setData(8, float(data.get('anchor_y', 0.0)))
        item.setTransform(QtGui.QTransform.fromScale(item.data(5), item.data(6)))
        item.setPos(float(data.get('x', 160)), float(data.get('y', 90)))
        item.setScale(float(data.get('scale', 1.0)))
        item.setRotation(float(data.get('rotation', 0)))
        self.stickers.append(item)
        self.scene.clearSelection()
        item.setSelected(True)
        self.changed.emit()

    def serialize(self):
        return {'stickers': [
            {'path': '', 'data': '', 'asset_ref': str(item.data(4) or ''),
             'filename': str(item.data(3) or 'sticker'),
             'x': item.pos().x(), 'y': item.pos().y(), 'scale': item.scale(),
             'rotation': item.rotation(), 'mirror': bool(item.data(2)),
             'stretch_x': float(item.data(5) or 1), 'stretch_y': float(item.data(6) or 1),
             'anchor_x': float(item.data(7) or 0), 'anchor_y': float(item.data(8) or 0)}
            for item in self.stickers
        ], 'assets': dict(self.assets)}

    def load_data(self, data):
        self.stickers = []
        self.assets = dict(data.get('assets', {})) if isinstance(data, dict) else {}
        for item in data.get('stickers', []) if isinstance(data, dict) else []:
            path = Path(str(item.get('path', '')))
            asset_ref = str(item.get('asset_ref') or '')
            asset = self.assets.get(asset_ref, {})
            if asset.get('data'):
                cache = Path(tempfile.gettempdir()) / 'marioassistant' / 'accessory-stickers'
                cache.mkdir(parents=True, exist_ok=True)
                path = cache / f'{hashlib.sha256(str(asset_ref).encode()).hexdigest()}.bin'
                if not path.is_file():
                    try:
                        path.write_bytes(base64.b64decode(asset['data']))
                    except (ValueError, OSError):
                        continue
                item = dict(item)
                item['filename'] = asset.get('filename', item.get('filename', path.name))
            if not path.is_absolute():
                path = Path(__file__).parent / 'assets' / path
            if not path.is_file() and item.get('data'):
                cache = Path(tempfile.gettempdir()) / 'marioassistant' / 'accessory-stickers'
                cache.mkdir(parents=True, exist_ok=True)
                path = cache / f"{hashlib.sha256(str(item['data']).encode()).hexdigest()}.png"
                if not path.is_file():
                    try:
                        path.write_bytes(base64.b64decode(item['data']))
                    except (ValueError, OSError):
                        continue
            self.add_sticker(path, item)

    def duplicate_selected(self):
        selected = self.scene.selectedItems()
        if not selected:
            return
        source = selected[0]
        data = {'asset_ref': source.data(4), 'filename': source.data(3),
                'mirror': bool(source.data(2)), 'x': source.pos().x() + 12,
                'y': source.pos().y() + 12, 'scale': source.scale(),
                'rotation': source.rotation(), 'stretch_x': source.data(5),
                'stretch_y': source.data(6), 'anchor_x': source.data(7),
                'anchor_y': source.data(8)}
        path = source.data(0)
        self.add_sticker(path, data)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self.changed.emit()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self.changed.emit()

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Delete:
            for item in list(self.scene.selectedItems()):
                self.scene.removeItem(item)
                if item in self.stickers:
                    self.stickers.remove(item)
            self.changed.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Editor(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Mario Shop Item Editor")
        self.resize(760, 460)
        self.path = None
        self.audio_player = None
        self.audio_process = None
        self.folder = Path(__file__).parent / 'assets' / 'shopitems'
        self.items = []
        self._accessory_data = {}
        file_menu = self.menuBar().addMenu('&File')
        new_action = file_menu.addAction('&New')
        open_action = file_menu.addAction('&Open…')
        save_action = file_menu.addAction('&Save')
        save_as_action = file_menu.addAction('Save &As…')
        file_menu.addSeparator()
        file_menu.addAction('&Close', self.close, QtGui.QKeySequence('Ctrl+W'))
        edit_menu = self.menuBar().addMenu('&Edit')
        edit_menu.addAction('&Delete item', self.delete_item, QtGui.QKeySequence('Delete'))
        new_action.setShortcut(QtGui.QKeySequence('Ctrl+N'))
        open_action.setShortcut(QtGui.QKeySequence('Ctrl+O'))
        save_action.setShortcut(QtGui.QKeySequence('Ctrl+S'))
        save_as_action.setShortcut(QtGui.QKeySequence('Ctrl+Shift+S'))
        new_action.triggered.connect(self.new_item)
        open_action.triggered.connect(self.open_item)
        save_action.triggered.connect(self.save)
        save_as_action.triggered.connect(self.save_as)
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QHBoxLayout(central)
        left = QtWidgets.QVBoxLayout()
        layout.addLayout(left, 1)
        left.addWidget(QtWidgets.QLabel('Shop items'))
        self.item_list = QtWidgets.QListWidget()
        left.addWidget(self.item_list, 1)
        new_button = QtWidgets.QPushButton('New item')
        delete_button = QtWidgets.QPushButton('Delete item')
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(new_button)
        buttons.addWidget(delete_button)
        left.addLayout(buttons)
        panel = QtWidgets.QTabWidget()
        form_page = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(form_page)
        panel.addTab(form_page, 'Main Editor')
        accessory_page = QtWidgets.QWidget()
        accessory_layout = QtWidgets.QVBoxLayout(accessory_page)
        self.accessory_canvas = AccessoryCanvas()
        accessory_layout.addWidget(self.accessory_canvas, 1)
        accessory_controls = QtWidgets.QHBoxLayout()
        add_sticker = QtWidgets.QPushButton('Add sticker…')
        remove_sticker = QtWidgets.QPushButton('Remove selected')
        duplicate_sticker = QtWidgets.QPushButton('Duplicate')
        change_reference = QtWidgets.QPushButton('Change reference…')
        preview_accessory = QtWidgets.QPushButton('Preview')
        self.sticker_scale = QtWidgets.QDoubleSpinBox()
        self.sticker_scale.setRange(0.05, 8.0)
        self.sticker_scale.setSingleStep(0.05)
        self.sticker_scale.setValue(1.0)
        self.sticker_rotation = QtWidgets.QDoubleSpinBox()
        self.sticker_rotation.setRange(-360, 360)
        self.sticker_rotation.setSuffix('°')
        self.sticker_mirror = QtWidgets.QCheckBox('Mirror horizontally')
        self.anchor_x = QtWidgets.QDoubleSpinBox()
        self.anchor_x.setRange(-10000, 10000)
        self.anchor_y = QtWidgets.QDoubleSpinBox()
        self.anchor_y.setRange(-10000, 10000)
        self.effect = QtWidgets.QComboBox()
        self.effect.addItems(['none', 'glow', 'shadow', 'monochrome'])
        self.animation = QtWidgets.QComboBox()
        self.animation.addItems(['static', 'bob', 'pulse', 'spin'])
        accessory_controls.addWidget(add_sticker)
        accessory_controls.addWidget(remove_sticker)
        accessory_controls.addWidget(duplicate_sticker)
        accessory_controls.addWidget(change_reference)
        accessory_controls.addWidget(QtWidgets.QLabel('Size'))
        accessory_controls.addWidget(self.sticker_scale)
        accessory_controls.addWidget(QtWidgets.QLabel('Rotation'))
        accessory_controls.addWidget(self.sticker_rotation)
        accessory_controls.addWidget(self.sticker_mirror)
        accessory_controls.addWidget(QtWidgets.QLabel('Anchor'))
        accessory_controls.addWidget(self.anchor_x)
        accessory_controls.addWidget(self.anchor_y)
        accessory_controls.addWidget(QtWidgets.QLabel('Effect'))
        accessory_controls.addWidget(self.effect)
        accessory_controls.addWidget(QtWidgets.QLabel('Animation'))
        accessory_controls.addWidget(self.animation)
        accessory_controls.addWidget(preview_accessory)
        accessory_controls.addStretch(1)
        accessory_layout.addLayout(accessory_controls)
        video_animation_label = QtWidgets.QLabel('Video clip animations')
        accessory_layout.addWidget(video_animation_label)
        self.video_animation_list = QtWidgets.QListWidget()
        self.video_animation_list.setMaximumHeight(88)
        for clip in sorted((Path(__file__).parent / 'assets').glob('*')):
            if clip.suffix.lower() not in ('.avi', '.mp4', '.webm', '.mov'):
                continue
            row = QtWidgets.QListWidgetItem(clip.name)
            row.setFlags(row.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(QtCore.Qt.CheckState.Checked if clip.name == 'greeting.avi' else QtCore.Qt.CheckState.Unchecked)
            self.video_animation_list.addItem(row)
        accessory_layout.addWidget(self.video_animation_list)
        self.timeline = AnimationTimeline()
        accessory_layout.addWidget(self.timeline)
        keyframe_row = QtWidgets.QHBoxLayout()
        keyframe_row.addWidget(QtWidgets.QLabel('Keyframe time (s)'))
        self.keyframe_time = QtWidgets.QDoubleSpinBox()
        self.keyframe_time.setRange(0, 86400)
        self.keyframe_time.setDecimals(3)
        self.keyframe_time.setMaximumWidth(90)
        add_keyframe = QtWidgets.QPushButton('Add keyframe from selected')
        keyframe_row.addWidget(self.keyframe_time)
        keyframe_row.addWidget(add_keyframe)
        accessory_layout.addLayout(keyframe_row)
        move_hint = QtWidgets.QLabel('Drag stickers to move them. Use the item editor to set rotation and size.')
        accessory_layout.addWidget(move_hint)
        panel.addTab(accessory_page, 'Accessory Canvas')
        panel_scroll = QtWidgets.QScrollArea()
        panel_scroll.setWidgetResizable(True)
        panel_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        panel_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        panel_scroll.setWidget(panel)
        layout.addWidget(panel_scroll, 2)
        self.item_id = QtWidgets.QLineEdit()
        self.name = QtWidgets.QLineEdit()
        self.description = QtWidgets.QTextEdit()
        self.credits = QtWidgets.QTextEdit()
        self.credits.setPlaceholderText('Attribution and asset credits stored uncompressed in the .dat file')
        self.credits.setMinimumHeight(80)
        self.price = QtWidgets.QSpinBox()
        self.price.setRange(0, 2_147_483_647)
        self.icon = QtWidgets.QLineEdit()
        self.icon_data = ''
        self.code = QtWidgets.QTextEdit()
        self.code.setPlaceholderText(
            'Item API: add_coins(n), set_coins(n), notify(title, message), '
            'speak(text), set_hunger(value), set_thirst(value), grant_item(id, count)'
        )
        self.code.setMinimumHeight(120)
        self.item_type = QtWidgets.QComboBox()
        self.item_type.addItems(['misc', 'accessory'])
        self.max_quantity = QtWidgets.QSpinBox()
        self.max_quantity.setRange(0, 2_147_483_647)
        self.max_quantity.setSpecialValueText('Unlimited')
        self.unique = QtWidgets.QCheckBox('Only buy once')
        form.addRow('Code', self.code)
        form.addRow('Type', self.item_type)
        form.addRow('Maximum held', self.max_quantity)
        form.addRow('', self.unique)
        form.addRow('ID', self.item_id)
        form.addRow('Name', self.name)
        form.addRow('Description', self.description)
        form.addRow('Credits', self.credits)
        form.addRow('Price (MC$)', self.price)
        self.preview = QtWidgets.QFrame()
        self.preview.setMinimumSize(220, 250)
        self.preview.setMaximumWidth(240)
        self.preview.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        preview_layout = QtWidgets.QVBoxLayout(self.preview)
        self.preview_icon = QtWidgets.QLabel()
        self.preview_icon.setFixedSize(96, 72)
        self.preview_icon.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview_name = QtWidgets.QLabel()
        self.preview_name.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview_name.setWordWrap(True)
        self.preview_description = QtWidgets.QLabel()
        self.preview_description.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview_description.setWordWrap(True)
        self.preview_price = QtWidgets.QLabel()
        self.preview_price.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview_buy = QtWidgets.QPushButton('Buy')
        self.preview_buy.setEnabled(False)
        self.preview_buy.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        preview_layout.addWidget(self.preview_icon, 0, QtCore.Qt.AlignmentFlag.AlignCenter)
        preview_layout.addWidget(self.preview_name)
        preview_layout.addWidget(self.preview_description)
        preview_layout.addWidget(self.preview_price)
        preview_layout.addWidget(self.preview_buy)
        form.addRow('Preview', self.preview)
        icon_row = QtWidgets.QHBoxLayout()
        icon_row.addWidget(self.icon)
        browse = QtWidgets.QPushButton('Browse…')
        icon_row.addWidget(browse)
        form.addRow('Icon', icon_row)
        self.embedded_assets = QtWidgets.QListWidget()
        self.embedded_assets.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        remove_asset = QtWidgets.QPushButton('Remove embedded asset')
        remove_asset.clicked.connect(self.remove_embedded_asset)
        asset_row = QtWidgets.QVBoxLayout()
        asset_row.addWidget(self.embedded_assets)
        asset_row.addWidget(remove_asset)
        form.addRow('Embedded assets', asset_row)
        save_button = QtWidgets.QPushButton('Save item')
        form.addRow(save_button)
        browse.clicked.connect(self.choose_icon)
        add_sticker.clicked.connect(self.add_sticker)
        remove_sticker.clicked.connect(self.remove_sticker)
        duplicate_sticker.clicked.connect(self.duplicate_sticker)
        change_reference.clicked.connect(self.change_reference)
        preview_accessory.clicked.connect(self.preview_accessory)
        self.sticker_scale.valueChanged.connect(self.update_selected_transform)
        self.sticker_rotation.valueChanged.connect(self.update_selected_transform)
        self.sticker_mirror.toggled.connect(self.update_selected_transform)
        self.anchor_x.valueChanged.connect(self.update_selected_transform)
        self.anchor_y.valueChanged.connect(self.update_selected_transform)
        save_button.clicked.connect(self.save)
        new_button.clicked.connect(self.new_item)
        delete_button.clicked.connect(self.delete_item)
        self.item_list.currentRowChanged.connect(self.select_item)
        self.icon.textChanged.connect(self.update_preview)
        self.name.textChanged.connect(self.update_preview)
        self.description.textChanged.connect(self.update_preview)
        self.price.valueChanged.connect(self.update_preview)
        self.accessory_canvas.changed.connect(self.mark_dirty)
        self.accessory_canvas.scene.selectionChanged.connect(self.sync_selected_transform)
        add_keyframe.clicked.connect(self.add_keyframe)
        self.video_animation_list.itemChanged.connect(self.video_animation_changed)
        self.video_animation_list.itemDoubleClicked.connect(self.select_animation_clip)
        self.timeline.timeChanged.connect(self.keyframe_time.setValue)
        self.timeline.timeChanged.connect(self.timeline_scrub)
        self.timeline.playingChanged.connect(self.timeline_playing)
        self.refresh_items()

    def current_animation_clip(self):
        item = self.video_animation_list.currentItem()
        return item.text() if item is not None else None

    def select_animation_clip(self, item):
        if item.checkState() != QtCore.Qt.CheckState.Checked:
            return
        clip = item.text()
        animations = self._accessory_data.get('video_animations', {})
        entry = animations.get(clip, {}) if isinstance(animations, dict) else {}
        keyframes = entry.get('keyframes', []) if isinstance(entry, dict) else []
        self.timeline.set_keyframes(keyframes)
        self.timeline.set_time(0)
        try:
            result = subprocess.run(
                ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                 '-of', 'default=noprint_wrappers=1:nokey=1', str(Path(__file__).parent / 'assets' / clip)],
                capture_output=True, text=True, timeout=3, check=True,
            )
            self.timeline.set_duration(float(result.stdout.strip()))
        except (OSError, ValueError, subprocess.SubprocessError):
            self.timeline.set_duration(10.0)
        self.load_clip_media(clip)

    def load_clip_media(self, clip):
        path = Path(__file__).parent / 'assets' / clip
        self.timeline.set_thumbnails([])
        try:
            result = subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-i', str(path),
                 '-vf', 'fps=15,scale=96:54:force_original_aspect_ratio=decrease,pad=96:54:(ow-iw)/2:(oh-ih)/2',
                 '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'],
                capture_output=True, timeout=30, check=True,
            )
            frame_bytes = 96 * 54 * 3
            frames = []
            for offset in range(0, len(result.stdout) - frame_bytes + 1, frame_bytes):
                frames.append(QtGui.QImage(result.stdout[offset:offset + frame_bytes], 96, 54,
                                            QtGui.QImage.Format.Format_RGB888).copy())
            self.timeline.set_thumbnails(frames)
        except (OSError, subprocess.SubprocessError):
            self.timeline.set_thumbnails([])
        self.timeline_scrub(self.timeline.current_time)

    def timeline_playing(self, playing):
        if self.audio_player is not None and not playing:
            self.audio_player.stop()
        if self.audio_process is not None:
            self.audio_process.terminate()
            self.audio_process = None
        clip = self.current_animation_clip()
        if not playing or not clip:
            return
        path = Path(__file__).parent / 'assets' / clip
        try:
            self.audio_process = subprocess.Popen(
                ['ffplay', '-hide_banner', '-loglevel', 'error', '-nodisp',
                 '-autoexit', '-vn', '-ss', f'{self.timeline.current_time:.3f}',
                 '-i', str(path)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError:
            self.audio_process = None

    def timeline_scrub(self, value):
        snapped = round(value * 15) / 15
        self.keyframe_time.setValue(snapped)
        if self.timeline.thumbnails:
            index = min(len(self.timeline.thumbnails) - 1, round(snapped * 15))
            self.accessory_canvas.set_preview_image(self.timeline.thumbnails[index])
        if self.timeline.playing:
            self.timeline_playing(True)

    def closeEvent(self, event):
        if self.audio_process is not None:
            self.audio_process.terminate()
            self.audio_process = None
        super().closeEvent(event)

    def video_animation_changed(self, item):
        animations = self._accessory_data.setdefault('video_animations', {})
        entry = animations.setdefault(item.text(), {'keyframes': []})
        entry['enabled'] = item.checkState() == QtCore.Qt.CheckState.Checked
        if item.text() == 'greeting.avi' and not entry['enabled']:
            item.setCheckState(QtCore.Qt.CheckState.Checked)
            entry['enabled'] = True
        self.mark_dirty()

    def add_keyframe(self):
        clip = self.current_animation_clip()
        selected = self.accessory_canvas.scene.selectedItems()
        if not clip or not selected:
            return
        item = selected[0]
        animations = self._accessory_data.setdefault('video_animations', {})
        entry = animations.setdefault(clip, {'enabled': clip == 'greeting.avi', 'keyframes': []})
        entry['enabled'] = self.video_animation_list.currentItem().checkState() == QtCore.Qt.CheckState.Checked
        entry.setdefault('keyframes', []).append({
            'time': round(self.keyframe_time.value() * 15) / 15, 'x': item.pos().x(), 'y': item.pos().y(),
            'scale': item.scale(), 'rotation': item.rotation(), 'mirror': bool(item.data(2)),
            'stretch_x': float(item.data(5) or 1), 'stretch_y': float(item.data(6) or 1),
            'anchor_x': float(item.data(7) or 0), 'anchor_y': float(item.data(8) or 0),
            'asset_ref': str(item.data(4) or ''),
        })
        self.timeline.set_keyframes(entry['keyframes'])
        self.mark_dirty()

    def refresh_items(self):
        from shop import load_items
        self.items = load_items(self.folder)
        self.item_list.blockSignals(True)
        self.item_list.clear()
        self.item_list.addItems([item['name'] for item in self.items])
        self.item_list.blockSignals(False)
        if self.items:
            self.item_list.setCurrentRow(0)
        else:
            self.new_item()

    def select_item(self, row):
        if not 0 <= row < len(self.items):
            return
        item = self.items[row]
        self.path = Path(item['_path'])
        self.item_id.setText(item['id'])
        self.name.setText(item['name'])
        self.description.setPlainText(item['description'])
        self.credits.setPlainText(item.get('credits', ''))
        self.price.setValue(item['price'])
        self.icon.setText(Path(item.get('icon_filename') or item.get('icon', '')).name)
        self.icon_data = str(item.get('icon_data', '') or '')
        self.code.setPlainText(item.get('code', ''))
        self.item_type.setCurrentText(item.get('type', 'misc'))
        self.max_quantity.setValue(int(item.get('max_quantity', 0) or 0))
        self.unique.setChecked(bool(item.get('unique', False)))
        self._accessory_data = item.get('accessory', {}) if isinstance(item.get('accessory', {}), dict) else {}
        self.effect.setCurrentText(str(self._accessory_data.get('effect', 'none')))
        self.animation.setCurrentText(str(self._accessory_data.get('animation', 'static')))
        background = idle_frame_path()
        self.accessory_canvas.set_background(background if background.is_file() else None)
        self.accessory_canvas.load_data(self._accessory_data)
        self.load_video_animation_settings()
        self.update_preview()
        self.refresh_embedded_assets()

    def new_item(self):
        self.path = None
        self.item_list.clearSelection()
        self.item_id.clear()
        self.name.clear()
        self.description.clear()
        self.credits.clear()
        self.price.setValue(0)
        self.icon.clear()
        self.icon_data = ''
        self.code.clear()
        self.item_type.setCurrentText('misc')
        self.max_quantity.setValue(0)
        self.unique.setChecked(False)
        self._accessory_data = {}
        self.effect.setCurrentText('none')
        self.animation.setCurrentText('static')
        self.accessory_canvas.set_background(None)
        self.update_preview()
        self.refresh_embedded_assets()

    def mark_dirty(self):
        self.setWindowTitle('Mario Shop Item Editor*')
        self.refresh_embedded_assets()

    def load_video_animation_settings(self):
        animations = self._accessory_data.get('video_animations', {}) if isinstance(self._accessory_data, dict) else {}
        for index in range(self.video_animation_list.count()):
            row = self.video_animation_list.item(index)
            enabled = bool(animations.get(row.text(), {}).get('enabled', row.text() == 'greeting.avi'))
            row.setCheckState(QtCore.Qt.CheckState.Checked if enabled else QtCore.Qt.CheckState.Unchecked)

    def refresh_embedded_assets(self):
        if not hasattr(self, 'embedded_assets'):
            return
        self.embedded_assets.clear()
        if self.icon_data:
            icon_item = QtWidgets.QListWidgetItem(
                f'Icon: {self.icon.text().strip() or "embedded asset"}'
            )
            icon_item.setData(QtCore.Qt.ItemDataRole.UserRole, ('icon', None))
            self.embedded_assets.addItem(icon_item)
        for index, sticker in enumerate(self.accessory_canvas.serialize().get('stickers', [])):
            if sticker.get('asset_ref') or sticker.get('data'):
                item = QtWidgets.QListWidgetItem(
                    f'Sticker {index + 1}: {sticker.get("filename") or Path(str(sticker.get("path", ""))).name or "embedded asset"}'
                )
                item.setData(QtCore.Qt.ItemDataRole.UserRole, ('sticker', index))
                self.embedded_assets.addItem(item)

    def remove_embedded_asset(self):
        selected = self.embedded_assets.currentItem()
        if selected is None:
            return
        kind, index = selected.data(QtCore.Qt.ItemDataRole.UserRole)
        if kind == 'icon':
            self.icon_data = ''
            self.icon.clear()
            self.update_preview()
        elif kind == 'sticker':
            stickers = self.accessory_canvas.stickers
            if 0 <= int(index) < len(stickers):
                target = stickers[int(index)]
                asset_ref = target.data(4)
                for sticker in list(stickers):
                    if sticker.data(4) == asset_ref:
                        self.accessory_canvas.scene.removeItem(sticker)
                        stickers.remove(sticker)
                self.accessory_canvas.assets.pop(str(asset_ref), None)
                self.accessory_canvas.changed.emit()
        self.refresh_embedded_assets()

    def add_sticker(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Choose sticker', str(Path(__file__).parent / 'assets'),
            'Images (*.png *.jpg *.jpeg *.webp *.bmp *.svg *.svgz *.gif *.apng)'
        )
        if path:
            self.accessory_canvas.add_sticker(path)

    def remove_sticker(self):
        for item in list(self.accessory_canvas.scene.selectedItems()):
            self.accessory_canvas.scene.removeItem(item)
            if item in self.accessory_canvas.stickers:
                self.accessory_canvas.stickers.remove(item)
        self.accessory_canvas.changed.emit()

    def duplicate_sticker(self):
        self.accessory_canvas.duplicate_selected()

    def change_reference(self):
        selected = self.accessory_canvas.scene.selectedItems()
        if not selected or not self.accessory_canvas.assets:
            return
        ids = list(self.accessory_canvas.assets)
        labels = [f"{asset_id}: {self.accessory_canvas.assets[asset_id].get('filename', 'asset')}" for asset_id in ids]
        choice, ok = QtWidgets.QInputDialog.getItem(self, 'Change sticker reference', 'Embedded asset:', labels, 0, False)
        if not ok:
            return
        asset_id = ids[labels.index(choice)]
        asset = self.accessory_canvas.assets[asset_id]
        cache = Path(tempfile.gettempdir()) / 'marioassistant' / 'accessory-stickers'
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / f'{hashlib.sha256(asset_id.encode()).hexdigest()}.bin'
        try:
            path.write_bytes(base64.b64decode(asset['data']))
        except (ValueError, OSError):
            return
        item = selected[0]
        item.setData(0, str(path))
        item.setData(1, str(asset['data']))
        item.setData(3, str(asset.get('filename', 'asset')))
        item.setData(4, asset_id)
        pix = QtGui.QPixmap(str(path))
        if bool(item.data(2)):
            pix = pix.transformed(QtGui.QTransform(-1, 0, 0, 1, 0, 0))
        item.setPixmap(pix)
        self.accessory_canvas.changed.emit()

    def update_selected_transform(self):
        selected = self.accessory_canvas.scene.selectedItems()
        if not selected:
            return
        selected[0].setScale(self.sticker_scale.value())
        selected[0].setRotation(self.sticker_rotation.value())
        selected[0].setData(2, self.sticker_mirror.isChecked())
        selected[0].setData(7, self.anchor_x.value())
        selected[0].setData(8, self.anchor_y.value())
        path = selected[0].data(0)
        if path:
            pix = QtGui.QPixmap(str(path))
            if self.sticker_mirror.isChecked():
                pix = pix.transformed(QtGui.QTransform(-1, 0, 0, 1, 0, 0))
            selected[0].setPixmap(pix)
        self.accessory_canvas.changed.emit()

    def sync_selected_transform(self):
        selected = self.accessory_canvas.scene.selectedItems()
        if not selected:
            return
        self.sticker_scale.blockSignals(True)
        self.sticker_rotation.blockSignals(True)
        self.sticker_scale.setValue(selected[0].scale())
        self.sticker_rotation.setValue(selected[0].rotation())
        self.sticker_mirror.setChecked(bool(selected[0].data(2)))
        self.anchor_x.blockSignals(True)
        self.anchor_y.blockSignals(True)
        self.anchor_x.setValue(float(selected[0].data(7) or 0))
        self.anchor_y.setValue(float(selected[0].data(8) or 0))
        self.anchor_x.blockSignals(False)
        self.anchor_y.blockSignals(False)
        self.sticker_scale.blockSignals(False)
        self.sticker_rotation.blockSignals(False)

    def preview_accessory(self):
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle('Accessory Preview')
        dialog.setModal(False)
        layout = QtWidgets.QVBoxLayout(dialog)
        view = QtWidgets.QGraphicsView(dialog)
        scene = QtWidgets.QGraphicsScene(view)
        for item in self.accessory_canvas.scene.items():
            if item.zValue() < 0:
                continue
            path = item.data(0)
            if path:
                pix = QtGui.QPixmap(str(path))
                copy = scene.addPixmap(pix)
                copy.setPos(item.pos())
                copy.setScale(item.scale())
                copy.setRotation(item.rotation())
        view.setScene(scene)
        view.setSceneRect(0, 0, 400, 260)
        layout.addWidget(view)
        dialog.resize(440, 320)
        dialog.show()
        self._preview_dialog = dialog

    def delete_item(self):
        row = self.item_list.currentRow()
        if not 0 <= row < len(self.items):
            return
        path = Path(self.items[row]['_path'])
        answer = QtWidgets.QMessageBox.question(self, 'Delete item', f'Delete {self.items[row]["name"]}?')
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            path.unlink(missing_ok=True)
            self.refresh_items()

    def save_as(self):
        self.path = None
        self.save()

    def choose_icon(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Choose icon', '', 'Images (*.png *.jpg *.jpeg *.webp *.bmp *.svg *.svgz *.gif *.apng)')
        if path:
            try:
                raw = Path(path).read_bytes()
            except OSError:
                return
            suffix = Path(path).suffix.casefold()
            if suffix in {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.apng'}:
                reader = QtGui.QImageReader(path)
                if reader.imageCount() <= 1:
                    image = reader.read()
                    if not image.isNull() and (image.width() > 96 or image.height() > 72):
                        resized = image.scaled(
                            96, 72, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                            QtCore.Qt.TransformationMode.FastTransformation,
                        )
                        buffer = QtCore.QBuffer()
                        buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
                        image_format = bytes(reader.format()).decode('ascii', errors='ignore') or suffix[1:]
                        if resized.save(buffer, image_format):
                            raw = bytes(buffer.data())
                        buffer.close()
            self.icon_data = base64.b64encode(raw).decode('ascii')
            self.icon.setText(Path(path).name)
            self.update_preview()
            self.refresh_embedded_assets()

    def update_preview(self):
        self.preview_name.setText(self.name.text().strip() or 'Item name')
        self.preview_description.setText(self.description.toPlainText().strip() or 'Description')
        self.preview_price.setText(f'{self.price.value()} MC$')
        self.preview_buy.setText('Buy')
        if self.icon_data:
            try:
                pixmap = QtGui.QPixmap()
                pixmap.loadFromData(base64.b64decode(self.icon_data))
                self.preview_icon.setPixmap(pixmap.scaled(
                    self.preview_icon.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                    QtCore.Qt.TransformationMode.SmoothTransformation,
                ))
                return
            except (ValueError, TypeError):
                pass
        path = Path(self.icon.text().strip())
        if not path.is_absolute():
            path = Path(__file__).parent / 'assets' / path
        if path.is_file():
            self.preview_icon.setPixmap(QtGui.QPixmap(str(path)).scaled(
                self.preview_icon.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            ))
        else:
            self.preview_icon.clear()

    def open_item(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Open shop item', str(Path(__file__).parent / 'assets' / 'shopitems'), 'Shop items (*.dat)')
        if not path:
            return
        try:
            from shop import load_item
            item = load_item(path)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, 'Open shop item', str(exc))
            return
        self.path = Path(path)
        self.item_id.setText(item['id'])
        self.name.setText(item['name'])
        self.description.setPlainText(item['description'])
        self.credits.setPlainText(item.get('credits', ''))
        self.price.setValue(item['price'])
        self.icon.setText(Path(item.get('icon_filename') or item.get('icon', '')).name)
        self.icon_data = str(item.get('icon_data', '') or '')
        self.code.setPlainText(item.get('code', ''))
        self.item_type.setCurrentText(item.get('type', 'misc'))
        self.max_quantity.setValue(int(item.get('max_quantity', 0) or 0))
        self.unique.setChecked(bool(item.get('unique', False)))
        self._accessory_data = item.get('accessory', {}) if isinstance(item.get('accessory', {}), dict) else {}
        self.effect.setCurrentText(str(self._accessory_data.get('effect', 'none')))
        self.animation.setCurrentText(str(self._accessory_data.get('animation', 'static')))
        self.accessory_canvas.set_background(idle_frame_path())
        self.accessory_canvas.load_data(self._accessory_data)
        self.load_video_animation_settings()
        self.update_preview()
        self.refresh_embedded_assets()

    def save(self):
        path = self.path
        if path is None:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save shop item', str(self.folder), 'Shop items (*.dat)')
            if not path:
                return
            path = Path(path)
            if path.suffix.lower() != '.dat':
                path = path.with_suffix('.dat')
        item = {
            'id': self.item_id.text().strip() or path.stem,
            'name': self.name.text().strip() or path.stem,
            'description': self.description.toPlainText().strip(),
            'credits': self.credits.toPlainText(),
            'price': self.price.value(),
            'icon': self.icon.text().strip(),
            'icon_filename': self.icon.text().strip(),
            'icon_data': self.icon_data,
            'code': self.code.toPlainText(),
            'type': self.item_type.currentText(),
            'max_quantity': self.max_quantity.value(),
            'unique': self.unique.isChecked(),
            'accessory': {
                **self.accessory_canvas.serialize(),
                'effect': self.effect.currentText(),
                'animation': self.animation.currentText(),
                'video_animations': self._accessory_data.get('video_animations', {}),
            },
        }
        try:
            save_item(path, item)
            self.path = path
            self.setWindowTitle('Mario Shop Item Editor')
            self.refresh_items()
            self.item_list.setCurrentRow(next((index for index, value in enumerate(self.items) if value['id'] == item['id']), 0))
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, 'Save shop item', str(exc))


if __name__ == '__main__':
    app = QtWidgets.QApplication(sys.argv)
    editor = Editor()
    editor.show()
    sys.exit(app.exec())
