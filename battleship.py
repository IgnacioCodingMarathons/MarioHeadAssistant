import pickle
import random
import zlib

from game_difficulty import add_difficulty_slider
from game_history import write_move_history


TITLE = 'Battleship'
START_LINE = r"\showas=Let's-a\let's \hidden\a go!"
YOUR_TURN_LINES = ('Your move!', 'Go!', 'Your turn!', 'Your turn!')
MY_TURN_LINE = 'My turn!'
MARIO_WIN_LINE = r'\showas=Woohoo!\oh \hidden\ho! I won!'
PLAYER_WIN_LINE = "You're great at this game! You win!"
DRAW_LINE = "It's a tie! Want to try again?"
SHIPS = (('Carrier', 5), ('Battleship', 4), ('Cruiser', 3), ('Submarine', 3), ('Destroyer', 2))
SIZE = 10
SAVE_MAGIC = b'MARIOBATTLESHIP1'


def _fleet():
    occupied = set()
    ships = []
    for name, length in SHIPS:
        while True:
            horizontal = random.choice((True, False))
            x = random.randrange(SIZE - length + 1 if horizontal else SIZE)
            y = random.randrange(SIZE if horizontal else SIZE - length + 1)
            cells = {(x + offset, y) if horizontal else (x, y + offset) for offset in range(length)}
            if len(cells) == length and cells.isdisjoint(occupied):
                occupied |= cells
                ships.append({'name': name, 'cells': cells, 'hits': set()})
                break
    return ships


def _copy_fleet(fleet):
    return [{'name': ship['name'], 'cells': set(ship['cells']), 'hits': set(ship['hits'])} for ship in fleet]


def _fleet_data(fleet):
    return [{'name': ship['name'], 'cells': list(ship['cells']), 'hits': list(ship['hits'])} for ship in fleet]


def _restore_fleet(data):
    fleet = [{'name': item['name'], 'cells': {tuple(cell) for cell in item['cells']}, 'hits': {tuple(cell) for cell in item['hits']}} for item in data]
    if not _valid_fleet(fleet):
        raise ValueError('Invalid Battleship fleet data')
    return fleet


def _valid_fleet(fleet):
    expected = dict(SHIPS)
    occupied = set()
    if len(fleet) != len(SHIPS):
        return False
    if {ship.get('name') for ship in fleet} != set(expected):
        return False
    for ship in fleet:
        name = ship.get('name')
        cells = set(ship.get('cells', ()))
        hits = set(ship.get('hits', ()))
        length = expected.get(name)
        if length is None or len(cells) != length or not hits.issubset(cells):
            return False
        if any(not isinstance(cell, tuple) or len(cell) != 2 or
               not (0 <= int(cell[0]) < SIZE and 0 <= int(cell[1]) < SIZE)
               for cell in cells):
            return False
        xs = {cell[0] for cell in cells}
        ys = {cell[1] for cell in cells}
        if len(xs) == 1:
            ordered = sorted(cell[1] for cell in cells)
        elif len(ys) == 1:
            ordered = sorted(cell[0] for cell in cells)
        else:
            return False
        if ordered != list(range(ordered[0], ordered[0] + length)):
            return False
        if occupied.intersection(cells):
            return False
        occupied.update(cells)
    return True


def _ship_at(fleet, cell):
    return next((ship for ship in fleet if cell in ship['cells']), None)


def _remaining(fleet):
    return sum(1 for ship in fleet if not ship['cells'].issubset(ship['hits']))


def _register_hit(fleet, cell):
    ship = _ship_at(fleet, cell)
    if ship is not None:
        ship['hits'].add(cell)
    return ship


def _svg(own, enemy, shots, enemy_shots):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="800" height="430" viewBox="0 0 800 430">', '<rect width="800" height="430" fill="#101522"/>']
    for board_x, fleet, fired, reveal in ((20, own, enemy_shots, True), (400, enemy, shots, False)):
        parts.append(f'<rect x="{board_x}" y="30" width="300" height="300" fill="#05070b" stroke="#73b9ff" stroke-width="2"/>')
        for x in range(SIZE):
            for y in range(SIZE):
                cell = (x, y)
                fill = '#111827'
                if reveal and _ship_at(fleet, cell):
                    fill = '#35658d'
                if cell in fired:
                    fill = '#c72d36' if _ship_at(fleet, cell) else '#243448'
                parts.append(f'<rect x="{board_x + x * 30}" y="{30 + y * 30}" width="29" height="29" fill="{fill}" stroke="#223047"/>')
    parts.append('</svg>')
    return ''.join(parts)


def create_battleship_window(QtCore, QtWidgets, on_close, say, speech_busy, autosave_path=None, player_specs=None, notify=None):
    from PySide6 import QtGui

    window = QtWidgets.QWidget()
    window.setWindowTitle(TITLE)
    window.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
    window.resize(980, 700)
    outer = QtWidgets.QVBoxLayout(window)
    status = QtWidgets.QLabel()
    status.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    outer.addWidget(status)
    difficulty = add_difficulty_slider(QtCore, QtWidgets, outer)
    boards = QtWidgets.QHBoxLayout()
    outer.addLayout(boards, 1)
    own_box = QtWidgets.QGroupBox('Your board')
    enemy_box = QtWidgets.QGroupBox("Mario's board")
    own_grid = QtWidgets.QGridLayout(own_box)
    enemy_grid = QtWidgets.QGridLayout(enemy_box)
    boards.addWidget(own_box)
    boards.addWidget(enemy_box)
    own_buttons = {}
    enemy_buttons = {}
    for y in range(SIZE):
        for x in range(SIZE):
            own = QtWidgets.QPushButton()
            enemy = QtWidgets.QPushButton()
            for button in (own, enemy):
                button.setFixedSize(31, 31)
                button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            own_grid.addWidget(own, y, x)
            enemy_grid.addWidget(enemy, y, x)
            own_buttons[(x, y)] = own
            enemy_buttons[(x, y)] = enemy
    side = QtWidgets.QVBoxLayout()
    outer.addLayout(side)
    counts = QtWidgets.QLabel()
    counts.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    side.addWidget(counts)
    history = QtWidgets.QListWidget()
    history.setMinimumHeight(110)
    side.addWidget(history)
    controls = QtWidgets.QHBoxLayout()
    side.addLayout(controls)
    undo = QtWidgets.QPushButton('Undo')
    redo = QtWidgets.QPushButton('Redo')
    save = QtWidgets.QPushButton('Save history…')
    for button in (undo, redo, save):
        controls.addWidget(button)

    player_fleet = []
    mario_fleet = []
    shots = set()
    mario_shots = set()
    moves = []
    snapshots = []
    cursor = 0
    active = False
    watch = False
    watch_turn = 0
    player_turn = True
    restored = False
    cpu_timer = QtCore.QTimer(window)
    cpu_timer.setSingleShot(True)

    def snapshot():
        return {'player': _fleet_data(player_fleet), 'mario': _fleet_data(mario_fleet), 'shots': list(shots), 'mario_shots': list(mario_shots), 'moves': list(moves), 'cursor': cursor, 'watch': watch, 'player_turn': player_turn}

    def persist():
        if autosave_path is None:
            return
        try:
            autosave_path.parent.mkdir(parents=True, exist_ok=True)
            autosave_path.write_bytes(SAVE_MAGIC + zlib.compress(pickle.dumps(snapshot(), protocol=5), 9))
        except (OSError, pickle.PickleError):
            pass

    def clear_autosave():
        if autosave_path is not None:
            autosave_path.unlink(missing_ok=True)

    def restore():
        nonlocal player_fleet, mario_fleet, shots, mario_shots, moves, cursor, watch, player_turn
        data = autosave_path.read_bytes()
        if not data.startswith(SAVE_MAGIC):
            raise ValueError('Invalid Battleship autosave')
        payload = pickle.loads(zlib.decompress(data[len(SAVE_MAGIC):]))
        player_fleet = _restore_fleet(payload['player'])
        mario_fleet = _restore_fleet(payload['mario'])
        shots = {tuple(cell) for cell in payload['shots']}
        mario_shots = {tuple(cell) for cell in payload['mario_shots']}
        moves = list(payload.get('moves', ()))
        cursor = int(payload.get('cursor', len(moves)))
        watch = bool(payload.get('watch', False))
        player_turn = bool(payload.get('player_turn', not watch))

    def update_board():
        for cell, button in own_buttons.items():
            ship = _ship_at(player_fleet, cell)
            hit = cell in mario_shots
            color = '#35658d' if ship and not hit else '#c72d36' if hit and ship else '#263445' if hit else '#0b1220'
            button.setStyleSheet(f'background:{color}; border:1px solid #263b57;')
            button.setText('✕' if hit else '')
        for cell, button in enemy_buttons.items():
            hit = cell in shots
            color = '#c72d36' if hit and _ship_at(mario_fleet, cell) else '#263445' if hit else '#05070b'
            if watch and not hit and _ship_at(mario_fleet, cell):
                color = '#35658d'
            button.setStyleSheet(f'background:{color}; border:1px solid #111827;')
            button.setText('✕' if hit else '')
            button.setEnabled(active and not watch and player_turn and cell not in shots)
        your_remaining = _remaining(player_fleet)
        mario_remaining = _remaining(mario_fleet)
        your_word = 'ship' if your_remaining == 1 else 'ships'
        mario_word = 'ship' if mario_remaining == 1 else 'ships'
        counts.setText(
            f'Your remaining {your_word}: {your_remaining}    '
            f"Mario's remaining {mario_word}: {mario_remaining}"
        )
        history.clear()
        history.addItems(moves)
        undo.setEnabled(cursor > 0)
        redo.setEnabled(cursor < len(moves))

    def speak_turn():
        if watch:
            return
        say(random.choice(YOUR_TURN_LINES))

    def finish(winner):
        nonlocal active
        active = False
        cpu_timer.stop()
        clear_autosave()
        if winner == 'player':
            say(PLAYER_WIN_LINE)
        elif winner == 'luigi':
            say('Luigi wins!')
        elif winner == 'mario':
            say(MARIO_WIN_LINE)
        else:
            say(DRAW_LINE)
        update_board()

    def cpu_move():
        nonlocal watch_turn, player_turn
        if not active:
            return
        if watch:
            attacker_name = 'Mario' if watch_turn == 0 else 'Luigi'
            attacker_shots = shots if watch_turn == 0 else mario_shots
            defender_fleet = mario_fleet if watch_turn == 0 else player_fleet
            remaining = [(x, y) for x in range(SIZE) for y in range(SIZE) if (x, y) not in attacker_shots]
        else:
            attacker_name = 'Mario'
            attacker_shots = mario_shots
            defender_fleet = player_fleet
            remaining = [(x, y) for x in range(SIZE) for y in range(SIZE) if (x, y) not in attacker_shots]
        if not remaining:
            finish('draw')
            return
        if difficulty.value() <= 2:
            cell = random.choice(remaining)
        else:
            target_cells = []
            for hit in attacker_shots:
                if _ship_at(defender_fleet, hit) is not None:
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        candidate = (hit[0] + dx, hit[1] + dy)
                        if candidate in remaining:
                            target_cells.append(candidate)
            cell = random.choice(target_cells or remaining)
        attacker_shots.add(cell)
        _register_hit(defender_fleet, cell)
        moves.append(f'{attacker_name} fired at {cell[0] + 1},{cell[1] + 1}')
        if _remaining(defender_fleet) == 0:
            finish('mario' if watch_turn == 0 else 'luigi')
            return
        if watch:
            watch_turn = 1 - watch_turn
            cpu_timer.start(500)
        else:
            player_turn = True
        if cursor < len(snapshots):
            del snapshots[cursor:]
        snapshots.append(snapshot())
        persist()
        update_board()
        if not watch:
            speak_turn()

    def fire(cell):
        nonlocal cursor
        nonlocal player_turn
        hint_given = False
        if not active or watch or not player_turn or cell in shots:
            return
        shots.add(cell)
        player_turn = False
        ship = _register_hit(mario_fleet, cell)
        moves.append(f'You fired at {cell[0] + 1},{cell[1] + 1} — {"hit" if ship else "miss"}')
        cursor += 1
        if difficulty.value() == 1 and len(shots) % 5 == 0:
            hint_cells = [candidate for candidate in ((x, y) for x in range(SIZE) for y in range(SIZE))
                           if candidate not in shots and _ship_at(mario_fleet, candidate) is not None]
            if hint_cells:
                hint = random.choice(hint_cells)
                hint_given = True
                hint_text = f'Hint: there is a ship at row {hint[1] + 1}, column {hint[0] + 1}.'
                status.setText(hint_text)
                if notify is not None:
                    notify('Hey!', hint_text)
                QtCore.QTimer.singleShot(0, lambda text=hint_text: say(text))
        if _remaining(mario_fleet) == 0:
            finish('player')
            return
        if cursor < len(snapshots):
            del snapshots[cursor:]
        persist()
        update_board()
        if hint_given:
            QtCore.QTimer.singleShot(1700, lambda: say(MY_TURN_LINE))
            cpu_timer.start(1900)
        else:
            say(MY_TURN_LINE)
            cpu_timer.start(max(250, 800 - difficulty.value() * 25))

    def reset_game(watch_mode=None):
        nonlocal player_fleet, mario_fleet, shots, mario_shots, moves, snapshots, cursor, active, watch, restored, watch_turn, player_turn
        cpu_timer.stop()
        watch = bool(watch_mode) if watch_mode is not None else False
        watch_turn = 0
        player_turn = not watch
        if not restored and autosave_path is not None and autosave_path.exists() and not watch:
            try:
                restore()
                restored = True
                active = True
                update_board()
                status.setText('Autosave available')
                say('You have an autosave available! Do you want to continue?')
                def ask_resume():
                    buttons = QtWidgets.QMessageBox.StandardButton
                    answer = QtWidgets.QMessageBox.question(window, 'Hey!', 'You have an autosave available! Do you want to continue?', buttons.Yes | buttons.No, buttons.Yes)
                    if answer == buttons.No:
                        clear_autosave()
                        reset_game(watch)
                    else:
                        speak_turn()
                QtCore.QTimer.singleShot(900, ask_resume)
                return
            except (OSError, ValueError, KeyError, TypeError, pickle.PickleError, zlib.error):
                clear_autosave()
        player_fleet = _fleet()
        mario_fleet = _fleet()
        shots = set()
        mario_shots = set()
        moves = []
        snapshots = []
        cursor = 0
        active = True
        snapshots = [snapshot()]
        clear_autosave()
        restored = True
        if watch:
            own_box.setTitle("Mario's board")
            enemy_box.setTitle("Luigi's board")
            status.setText("Mario vs. Luigi")
        else:
            own_box.setTitle('Your board')
            enemy_box.setTitle("Mario's board")
            status.setText('Your turn — click Mario\'s board to fire')
        say(START_LINE)
        update_board()
        if watch:
            cpu_timer.start(500)
        else:
            QtCore.QTimer.singleShot(700, speak_turn)

    def undo_move():
        nonlocal cursor, active, player_fleet, mario_fleet, shots, mario_shots, moves, player_turn
        if cursor <= 0 or cursor - 1 >= len(snapshots):
            return
        cursor -= 1
        data = snapshots[cursor]
        player_fleet = _restore_fleet(data['player'])
        mario_fleet = _restore_fleet(data['mario'])
        shots = {tuple(cell) for cell in data['shots']}
        mario_shots = {tuple(cell) for cell in data['mario_shots']}
        moves = list(data['moves'])
        player_turn = bool(data.get('player_turn', True))
        active = True
        update_board()

    def redo_move():
        nonlocal cursor, active, player_fleet, mario_fleet, shots, mario_shots, moves, player_turn
        if cursor + 1 >= len(snapshots):
            return
        cursor += 1
        data = snapshots[cursor]
        player_fleet = _restore_fleet(data['player'])
        mario_fleet = _restore_fleet(data['mario'])
        shots = {tuple(cell) for cell in data['shots']}
        mario_shots = {tuple(cell) for cell in data['mario_shots']}
        moves = list(data['moves'])
        player_turn = bool(data.get('player_turn', True))
        active = True
        update_board()

    def export_history():
        path, _ = QtWidgets.QFileDialog.getSaveFileName(window, 'Save Battleship history', 'battleship-history.mhtml', 'MHTML files (*.mhtml *.mht)')
        if path:
            write_move_history(path, TITLE, 'Game in progress' if active else 'Completed', [('move-0', _svg(player_fleet, mario_fleet, shots, mario_shots), 'Battleship board')])

    for cell, button in enemy_buttons.items():
        button.clicked.connect(lambda checked=False, selected=cell: fire(selected))
    for button in own_buttons.values():
        button.setToolTip('Your fleet')
    cpu_timer.timeout.connect(cpu_move)
    undo.clicked.connect(undo_move)
    redo.clicked.connect(redo_move)
    save.clicked.connect(export_history)
    window.reset_game = reset_game
    window.presence_stats = lambda: f'Your ships: {_remaining(player_fleet)} - Mario ships: {_remaining(mario_fleet)}'
    window.closeEvent = lambda event: (persist() if active else None, on_close(), event.accept())
    return window
