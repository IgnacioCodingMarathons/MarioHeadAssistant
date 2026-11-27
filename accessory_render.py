import base64
import math
import sys
from pathlib import Path

import pygame
from PySide6 import QtCore, QtGui, QtSvg

from shop import load_items


def sticker_image(sticker, assets_dir):
    if sticker.get('data'):
        raw = base64.b64decode(sticker['data'], validate=True)
    else:
        raw = (assets_dir / str(sticker.get('path', ''))).read_bytes()
    data = QtCore.QByteArray(raw)
    image = QtGui.QImage.fromData(data)
    if not image.isNull():
        return image
    svg = QtSvg.QSvgRenderer(data)
    if svg.isValid() and not svg.defaultSize().isEmpty():
        return svg
    raise ValueError('Unsupported or invalid sticker image')


def build_accessory_overlay(assets_dir, inventory, size, video_name=None, video_time=0.0):
    owned = {str(item_id) for item_id, count in inventory.items() if int(count) > 0}
    if not owned:
        return None
    assets_dir = Path(assets_dir)
    overlay = QtGui.QImage(*size, QtGui.QImage.Format.Format_RGBA8888)
    overlay.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(overlay)
    painter.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing |
                           QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    painter.scale(size[0] / 400, size[1] / 260)
    drawn = False
    try:
        for item in load_items(assets_dir / 'shopitems'):
            if item['id'] not in owned or item['type'] != 'accessory':
                continue
            accessory = item['accessory']
            assets = accessory.get('assets', {}) if isinstance(accessory.get('assets', {}), dict) else {}
            animations = accessory.get('video_animations', {}) if isinstance(accessory.get('video_animations', {}), dict) else {}
            for sticker in accessory.get('stickers', []):
                try:
                    sticker = dict(sticker)
                    asset = assets.get(str(sticker.get('asset_ref', '')), {})
                    if asset.get('data'):
                        sticker['data'] = asset['data']
                    animation = animations.get(str(video_name), {}) if video_name else {}
                    if animation.get('enabled') and animation.get('keyframes'):
                        keyframes = [value for value in animation['keyframes']
                                     if not value.get('asset_ref') or value.get('asset_ref') == sticker.get('asset_ref')]
                        keyframes = sorted(keyframes, key=lambda value: float(value.get('time', 0)))
                    if animation.get('enabled') and animation.get('keyframes') and keyframes:
                        keyframe = min(keyframes, key=lambda value: abs(float(value.get('time', 0)) - float(video_time)))
                        for key in ('x', 'y', 'scale', 'rotation', 'mirror', 'stretch_x', 'stretch_y', 'anchor_x', 'anchor_y'):
                            if key in keyframe:
                                sticker[key] = keyframe[key]
                    x = float(sticker.get('x', 160))
                    y = float(sticker.get('y', 90))
                    scale = float(sticker.get('scale', 1))
                    stretch_x = float(sticker.get('stretch_x', 1))
                    stretch_y = float(sticker.get('stretch_y', 1))
                    anchor_x = float(sticker.get('anchor_x', 0))
                    anchor_y = float(sticker.get('anchor_y', 0))
                    rotation = float(sticker.get('rotation', 0))
                    if scale <= 0 or not all(map(math.isfinite, (x, y, scale, rotation))):
                        raise ValueError('Invalid sticker transform')
                    image = sticker_image(sticker, assets_dir)
                except (OSError, TypeError, ValueError, AttributeError) as exc:
                    print(f"MarioAssistant accessory {item['id']}: {exc}", file=sys.stderr)
                    continue
                painter.save()
                try:
                    painter.translate(x, y)
                    painter.rotate(rotation)
                    painter.translate(anchor_x, anchor_y)
                    painter.scale(stretch_x, stretch_y)
                    painter.translate(-anchor_x, -anchor_y)
                    painter.scale(scale, scale)
                    mirror = bool(sticker.get('mirror', False))
                    if isinstance(image, QtSvg.QSvgRenderer):
                        if mirror:
                            painter.translate(image.defaultSize().width(), 0)
                            painter.scale(-1, 1)
                        image.render(painter, QtCore.QRectF(
                            QtCore.QPointF(), QtCore.QSizeF(image.defaultSize())
                        ))
                    else:
                        if mirror:
                            image = image.mirrored(True, False)
                        painter.drawImage(0, 0, image)
                    drawn = True
                finally:
                    painter.restore()
    finally:
        painter.end()
    if drawn:
        return pygame.image.frombytes(bytes(overlay.constBits()), size, 'RGBA')
    return None
