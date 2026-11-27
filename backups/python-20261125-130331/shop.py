import json
import zlib
import base64
import hashlib
from pathlib import Path


MAGIC = b'MARIO_SHOP_ITEM_1\0'
CREDITS_MAGIC = b'\nMARIO_SHOP_CREDITS\0'


def run_item_code(item, api):
    source = str(item.get('code') or '').strip()
    if not source:
        return True
    allowed = {
        '__builtins__': {
            'abs': abs, 'min': min, 'max': max, 'round': round,
            'len': len, 'int': int, 'float': float, 'str': str,
            'bool': bool, 'list': list, 'dict': dict,
        },
        'api': api,
    }
    allowed.update(api)
    try:
        exec(compile(source, f"<shop:{item.get('id', 'item')}>", 'exec'), allowed, allowed)
    except Exception as exc:
        print(f"MarioAssistant shop item {item.get('id', 'item')}: {type(exc).__name__}: {exc}")
        return False
    return True


def load_item(path):
    data = Path(path).read_bytes()
    if not data.startswith(MAGIC):
        raise ValueError('Invalid shop item file')
    payload = data[len(MAGIC):]
    credits = ''
    if CREDITS_MAGIC in payload:
        payload, raw_credits = payload.split(CREDITS_MAGIC, 1)
        credits = raw_credits.decode('utf-8', errors='replace')
    value = json.loads(zlib.decompress(payload).decode('utf-8'))
    if not isinstance(value, dict):
        raise ValueError('Shop item must be an object')
    value.setdefault('id', Path(path).stem)
    value.setdefault('name', value['id'])
    value.setdefault('description', '')
    value.setdefault('price', 0)
    value.setdefault('icon', '')
    value.setdefault('icon_data', '')
    value.setdefault('icon_filename', value.get('icon', ''))
    value.setdefault('code', '')
    value.setdefault('type', 'misc')
    value.setdefault('max_quantity', 0)
    value.setdefault('unique', False)
    value.setdefault('accessory', {})
    value['credits'] = credits
    value['price'] = max(0, int(value['price']))
    value['type'] = str(value.get('type') or 'misc')
    value['max_quantity'] = max(0, int(value.get('max_quantity', 0) or 0))
    value['unique'] = bool(value.get('unique', False))
    if not isinstance(value.get('accessory'), dict):
        value['accessory'] = {}
    value['_path'] = str(path)
    return value


def save_item(path, item):
    icon_data = str(item.get('icon_data') or '')
    if not icon_data and item.get('icon'):
        icon_path = Path(str(item['icon']))
        if not icon_path.is_absolute():
            icon_path = Path(path).parent.parent / icon_path
        try:
            icon_data = base64.b64encode(icon_path.read_bytes()).decode('ascii')
        except OSError:
            icon_data = ''
    accessory = item.get('accessory') if isinstance(item.get('accessory'), dict) else {}
    accessory = dict(accessory)
    assets = accessory.get('assets') if isinstance(accessory.get('assets'), dict) else {}
    accessory['assets'] = assets
    stickers = []
    for sticker in accessory.get('stickers', []):
        if not isinstance(sticker, dict):
            continue
        embedded = dict(sticker)
        if embedded.get('data'):
            embedded['path'] = ''
            embedded['filename'] = str(embedded.get('filename') or 'sticker')
            asset_ref = str(embedded.get('asset_ref') or hashlib.sha256(embedded['data'].encode('ascii')).hexdigest()[:16])
            embedded['asset_ref'] = asset_ref
            if asset_ref:
                assets.setdefault(asset_ref, {
                    'filename': embedded['filename'],
                    'data': embedded['data'],
                })
            embedded['data'] = ''
        stickers.append(embedded)
    accessory['stickers'] = stickers
    value = {
        'id': str(item.get('id') or Path(path).stem),
        'name': str(item.get('name') or item.get('id') or Path(path).stem),
        'description': str(item.get('description') or ''),
        'price': max(0, int(item.get('price', 0))),
        'icon': '' if icon_data else str(item.get('icon') or ''),
        'icon_filename': Path(str(item.get('icon_filename') or item.get('icon') or '')).name,
        'icon_data': icon_data,
        'code': str(item.get('code') or ''),
        'type': str(item.get('type') or 'misc'),
        'max_quantity': max(0, int(item.get('max_quantity', 0) or 0)),
        'unique': bool(item.get('unique', False)),
        'accessory': accessory,
    }
    payload = MAGIC + zlib.compress(
        json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8'), 9
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    credits = str(item.get('credits') or '')
    Path(path).write_bytes(payload + (CREDITS_MAGIC + credits.encode('utf-8') if credits else b''))


def load_items(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    for path in sorted(folder.glob('*.dat')):
        try:
            items.append(load_item(path))
        except (OSError, ValueError, TypeError, json.JSONDecodeError, zlib.error) as exc:
            print(f'MarioAssistant shop: skipped {path.name}: {exc}')
    return items


def create_shop_window(QtCore, QtWidgets, assets_dir, get_coins, get_inventory, purchase):
    from PySide6 import QtGui

    window = QtWidgets.QWidget()
    window.setWindowTitle("Mario's Shop")
    window.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
    window.resize(700, 520)
    layout = QtWidgets.QVBoxLayout(window)
    balance = QtWidgets.QLabel()
    layout.addWidget(balance)
    tabs = QtWidgets.QTabWidget()
    layout.addWidget(tabs, 1)
    shop_page = QtWidgets.QWidget()
    shop_grid = QtWidgets.QGridLayout(shop_page)
    shop_grid.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
    shop_scroll = QtWidgets.QScrollArea()
    shop_scroll.setWidgetResizable(True)
    shop_scroll.setWidget(shop_page)
    inventory_page = QtWidgets.QWidget()
    inventory_layout = QtWidgets.QVBoxLayout(inventory_page)
    inventory_list = QtWidgets.QListWidget()
    inventory_layout.addWidget(inventory_list)
    tabs.addTab(shop_scroll, 'Shop')
    tabs.addTab(inventory_page, 'Inventory')

    def icon_for(item):
        encoded = str(item.get('icon_data') or '')
        if encoded:
            try:
                pixmap = QtGui.QPixmap()
                pixmap.loadFromData(base64.b64decode(encoded))
                return pixmap.scaled(
                    96, 72, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                    QtCore.Qt.TransformationMode.SmoothTransformation,
                )
            except (ValueError, TypeError):
                pass
        icon = str(item.get('icon') or '')
        path = Path(icon)
        if not path.is_absolute():
            path = Path(assets_dir) / icon
        if path.is_file():
            return QtGui.QPixmap(str(path)).scaled(
                96, 72, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
        return QtGui.QPixmap()

    def refresh():
        while shop_grid.count():
            item = shop_grid.takeAt(0)
            if item.widget() is not None:
                old_widget = item.widget()
                old_widget.setVisible(False)
                old_widget.setParent(None)
                old_widget.deleteLater()
        coins = int(get_coins())
        inventory = get_inventory()
        items = load_items(Path(assets_dir) / 'shopitems')
        names = {str(item['id']): str(item['name']) for item in items}
        balance.setText(f'MarioCoins: {coins} MC$')
        inventory_list.clear()
        for item_id, count in sorted(inventory.items()):
            if int(count) > 0:
                inventory_list.addItem(f'{names.get(str(item_id), item_id)} × {count}')
        for index, item in enumerate(items):
            owned = int(inventory.get(item['id'], 0) or 0)
            limit = int(item.get('max_quantity', 0) or 0)
            unavailable = coins < item['price'] or bool(item.get('unique')) and owned >= 1 or limit > 0 and owned >= limit
            card = QtWidgets.QFrame()
            card.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
            card.setMaximumWidth(210)
            card_layout = QtWidgets.QVBoxLayout(card)
            image = QtWidgets.QLabel()
            image.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            image.setPixmap(icon_for(item))
            name = QtWidgets.QLabel(item['name'])
            name.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            name.setWordWrap(True)
            description = QtWidgets.QLabel(item['description'])
            description.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            description.setWordWrap(True)
            price = QtWidgets.QLabel(f"{item['price']} MC$")
            price.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(image)
            card_layout.addWidget(name)
            card_layout.addWidget(description)
            card_layout.addWidget(price)
            buy = QtWidgets.QPushButton('Owned' if item.get('unique') and owned else 'Buy')
            buy.setEnabled(not unavailable)
            buy.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            buy.clicked.connect(lambda checked=False, selected=item: purchase(selected))
            card_layout.addWidget(buy)
            shop_grid.addWidget(card, index // 3, index % 3)

    window.refresh_shop = refresh
    refresh()
    return window
