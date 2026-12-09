import math
import importlib.util
import random
import threading
import tempfile
import urllib.request
from pathlib import Path

from news_service import discover_network_capability

DEFAULT_SETTINGS = {
    'chattiness': 5,
    'playfulness': 5,
    'random_minigames': ['eye'],
    'away_mode': False,
    'proactivity': 0,
    'wandering': 5,
    'use_entropy_for_position': False,
    'zen_mode': False,
    'super_zen_mode': False,
    'oh_sorry': True,
    'caring_difficulty': 5,
    'autofeed': False,
    'speech_use_one_method_only': False,
    'speech_method_order': ['vosk_quick', 'google', 'vosk_smart'],
    'speech_preferred_method': 'google',
    'speech_enable_vosk': True,
    'speech_enable_smart_vosk': False,
    'speech_enable_google': True,
    'speech_enable_wake_word': True,
    'voice_commands_enabled': True,
    'wake_word_sensitivity': 5,
    'finish_sensitivity': 5,
    'tts_live_sentence_mixing': False,
    'tts_subtitles': True,
    'discord_rich_presence': False,
    'song_extra_folders': [],
    'weather_city': '',
    'weather_country_code': '',
    'preferred_news_networks': [],
    'move_accessories_with_mario': False,
    'use_gamemode': False,
    'disable_coin_popups': False,
    'vocoder_melody': 'somber',
}


def random_delay(level, minimum, maximum):
    if level <= 0:
        return math.inf
    factor = 2 ** ((5 - level) / 2.5)
    return random.uniform(minimum, maximum) * factor



def idle_delay(level):
    return random_delay(level, 45, 90) * (1 - level / 20)


def proactivity_delay(level):
    return random_delay(level, 240, 480)


def create_settings_window(
        QtCore, QtWidgets, values, changed, assets_dir=None,
        song_extensions=None, streamable_song_extensions=None, clear_cache=None,
        reload_sentence_mixer=None, sentence_mixer_loaded=None,
        gamemode_available=False, vocoder_melodies=None,
        reload_vocoder_melodies=None, check_news_now=None):
    from PySide6 import QtGui

    window = QtWidgets.QWidget()
    window.setWindowTitle("Tweak Mario's Settings")
    window.resize(500, 560)
    layout = QtWidgets.QVBoxLayout(window)
    tabs = QtWidgets.QTabWidget()
    layout.addWidget(tabs)
    controls = {}
    discord_presence_available = False
    if assets_dir is not None:
        try:
            discord_presence_available = bool(
                (Path(assets_dir) / 'discord.richpresence').read_text(encoding='utf-8').strip()
            )
        except OSError:
            discord_presence_available = False
    discord_presence_available = discord_presence_available and importlib.util.find_spec('pypresence') is not None

    def add_scroll_tab(page, title):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setWidget(page)
        tabs.addTab(scroll, title)

    for title, sliders, checks in (
        ('Conversation', [('Chattiness', 'chattiness'), ('Playfulness', 'playfulness'),
                          ('Proactivity', 'proactivity')],
         [('Zen Mode', 'zen_mode'), ('Super Zen Mode', 'super_zen_mode'),
          ('"Oh, sorry!"', 'oh_sorry'), ('Away mode', 'away_mode'),
          ('Discord Rich Presence', 'discord_rich_presence')]),
        ('Movement', [('Wandering', 'wandering')],
         [('Use entropy for position', 'use_entropy_for_position')]),
        ('Pet Care', [('Caring Difficulty', 'caring_difficulty')], [('Autofeed', 'autofeed')]),
    ):
        page = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(page)
        for label, name in sliders:
            row = QtWidgets.QWidget()
            row_layout = QtWidgets.QHBoxLayout(row)
            slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
            slider.setObjectName(name)
            slider.setRange(0, 10)
            slider.setValue(values[name])
            number = QtWidgets.QLabel(str(values[name]))
            slider.valueChanged.connect(lambda value, field=name: changed(field, value))
            slider.valueChanged.connect(lambda value, text=number: text.setText(str(value)))
            row_layout.addWidget(slider)
            row_layout.addWidget(number)
            controls[name] = slider
            form.addRow(label, row)
        for label, name in checks:
            check = QtWidgets.QCheckBox(label)
            check.setObjectName(name)
            if name == 'discord_rich_presence' and not discord_presence_available:
                check.setChecked(False)
                check.setEnabled(False)
            else:
                check.setChecked(values[name])
            check.toggled.connect(lambda value, field=name: changed(field, value))
            controls[name] = check
            form.addRow(check)
        if title == 'Conversation':
            form.addRow(QtWidgets.QLabel('Randomly scheduled minigames'))
            random_minigames = QtWidgets.QListWidget()
            random_minigames.setObjectName('random_minigames')
            minigame_labels = {
                'eye': 'Hey, I Got Something In My Eye!',
                'tunnel': "Mario's Tunnel of Doom",
                'moving_on_ground': 'Moving on the Ground',
            }
            selected = values.get('random_minigames', ['eye'])
            if not isinstance(selected, (list, tuple)):
                selected = ['eye']
            selected = list(dict.fromkeys(
                game for game in selected if game in minigame_labels
            ))
            for game in selected:
                item = QtWidgets.QListWidgetItem(minigame_labels[game])
                item.setData(QtCore.Qt.ItemDataRole.UserRole, game)
                random_minigames.addItem(item)
            form.addRow(random_minigames)
            minigame_buttons = QtWidgets.QHBoxLayout()
            add_minigame = QtWidgets.QPushButton('Add minigame…')
            remove_minigame = QtWidgets.QPushButton('Remove selected')
            minigame_buttons.addWidget(add_minigame)
            minigame_buttons.addWidget(remove_minigame)
            minigame_buttons_widget = QtWidgets.QWidget()
            minigame_buttons_widget.setLayout(minigame_buttons)
            form.addRow(minigame_buttons_widget)

            def save_random_minigames():
                changed('random_minigames', [
                    random_minigames.item(row).data(QtCore.Qt.ItemDataRole.UserRole)
                    for row in range(random_minigames.count())
                ])

            def add_random_minigame():
                present = {
                    random_minigames.item(row).data(QtCore.Qt.ItemDataRole.UserRole)
                    for row in range(random_minigames.count())
                }
                available = [game for game in minigame_labels if game not in present]
                if not available:
                    return
                labels = [minigame_labels[game] for game in available]
                label, accepted = QtWidgets.QInputDialog.getItem(
                    window, 'Add randomly scheduled minigame',
                    'Minigame:', labels, 0, False,
                )
                if accepted:
                    game = available[labels.index(label)]
                    item = QtWidgets.QListWidgetItem(minigame_labels[game])
                    item.setData(QtCore.Qt.ItemDataRole.UserRole, game)
                    random_minigames.addItem(item)
                    save_random_minigames()

            def remove_random_minigame():
                row = random_minigames.currentRow()
                if row >= 0:
                    random_minigames.takeItem(row)
                    save_random_minigames()

            add_minigame.clicked.connect(add_random_minigame)
            remove_minigame.clicked.connect(remove_random_minigame)
            controls['random_minigames'] = random_minigames
        add_scroll_tab(page, title)

    assets_dir = Path(assets_dir) if assets_dir is not None else Path(__file__).resolve().parent / 'assets'
    method_options = (
        ('vosk_quick', 'Vosk (quick)'),
        ('google', 'Google'),
        ('vosk_smart', 'Vosk (smart)'),
    )
    speech_page = QtWidgets.QWidget()
    speech_layout = QtWidgets.QVBoxLayout(speech_page)
    speech_layout.addWidget(QtWidgets.QLabel(
        'Both Vosk options work offline. Google needs an internet connection. '
        'It is recommended to use smart Vosk only if you have a mid-range to '
        'powerful computer so that it takes less time to process.'
    ))
    enable_wake_word = QtWidgets.QCheckBox('Enable wake word ("Hey Mario Head")')
    enable_wake_word.setChecked(values.get('speech_enable_wake_word', True))
    speech_layout.addWidget(enable_wake_word)
    speech_layout.addWidget(QtWidgets.QLabel('Wake word sensitivity'))
    wake_sensitivity_row = QtWidgets.QWidget()
    wake_sensitivity_layout = QtWidgets.QHBoxLayout(wake_sensitivity_row)
    wake_sensitivity = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
    wake_sensitivity.setObjectName('wake_word_sensitivity')
    wake_sensitivity.setRange(0, 10)
    wake_sensitivity.setValue(int(values.get('wake_word_sensitivity', 5)))
    wake_sensitivity_value = QtWidgets.QLabel(str(wake_sensitivity.value()))
    enable_wake_word.setEnabled(wake_sensitivity.value() > 0)
    wake_sensitivity_layout.addWidget(wake_sensitivity)
    wake_sensitivity_layout.addWidget(wake_sensitivity_value)
    speech_layout.addWidget(wake_sensitivity_row)
    speech_layout.addWidget(QtWidgets.QLabel('Finish Sensitivity'))
    finish_sensitivity_row = QtWidgets.QWidget()
    finish_sensitivity_layout = QtWidgets.QHBoxLayout(finish_sensitivity_row)
    finish_sensitivity = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
    finish_sensitivity.setObjectName('finish_sensitivity')
    finish_sensitivity.setRange(0, 10)
    finish_sensitivity.setValue(int(values.get('finish_sensitivity', 5)))
    finish_sensitivity_value = QtWidgets.QLabel(str(finish_sensitivity.value()))
    finish_sensitivity_layout.addWidget(finish_sensitivity)
    finish_sensitivity_layout.addWidget(finish_sensitivity_value)
    speech_layout.addWidget(finish_sensitivity_row)
    use_one_method = QtWidgets.QCheckBox('Use one method only')
    use_one_method.setChecked(values['speech_use_one_method_only'])
    speech_layout.addWidget(use_one_method)
    speech_layout.addWidget(QtWidgets.QLabel('Method order'))
    method_order = QtWidgets.QListWidget()
    method_order.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
    method_order.setDefaultDropAction(QtCore.Qt.DropAction.MoveAction)
    order = values.get('speech_method_order', [])
    order = [name for name in order if name in dict(method_options)]
    order = list(dict.fromkeys(order))
    order.extend(name for name, _ in method_options if name not in order)
    order_items = {}
    for method in order:
        label = dict(method_options)[method]
        item = QtWidgets.QListWidgetItem(label)
        item.setData(QtCore.Qt.ItemDataRole.UserRole, method)
        method_order.addItem(item)
        order_items[method] = item
    speech_layout.addWidget(method_order)
    speech_layout.addWidget(QtWidgets.QLabel('Preferred method'))
    preferred_method = QtWidgets.QComboBox()
    preferred_model = QtGui.QStandardItemModel(preferred_method)
    for method, label in method_options:
        item = QtGui.QStandardItem(label)
        item.setData(method, QtCore.Qt.ItemDataRole.UserRole)
        preferred_model.appendRow(item)
    preferred_method.setModel(preferred_model)
    preferred_index = preferred_method.findData(
        values.get('speech_preferred_method', 'google'),
        QtCore.Qt.ItemDataRole.UserRole,
    )
    preferred_method.setCurrentIndex(max(0, preferred_index))
    speech_layout.addWidget(preferred_method)
    enable_vosk = QtWidgets.QCheckBox('Enable Vosk')
    enable_vosk.setChecked(values['speech_enable_vosk'])
    speech_layout.addWidget(enable_vosk)
    enable_smart_vosk = QtWidgets.QCheckBox('Enable smart Vosk')
    enable_smart_vosk.setChecked(values['speech_enable_smart_vosk'])
    speech_layout.addWidget(enable_smart_vosk)
    enable_google = QtWidgets.QCheckBox('Enable Google')
    enable_google.setChecked(values['speech_enable_google'])
    speech_layout.addWidget(enable_google)
    online_status = QtWidgets.QLabel('Checking Google availability…')
    speech_layout.addWidget(online_status)
    add_scroll_tab(speech_page, 'Speech Recognition')

    tts_page = QtWidgets.QWidget()
    tts_layout = QtWidgets.QVBoxLayout(tts_page)
    live_sentence_mixing = QtWidgets.QCheckBox(
        'Enable Live Sentence Mixing (experimental)'
    )
    live_sentence_mixing.setChecked(
        values.get('tts_live_sentence_mixing', False)
    )
    live_sentence_mixing.toggled.connect(
        lambda value: changed('tts_live_sentence_mixing', value)
    )
    controls['tts_live_sentence_mixing'] = live_sentence_mixing
    tts_layout.addWidget(live_sentence_mixing)
    subtitles = QtWidgets.QCheckBox('Subtitles')
    subtitles.setChecked(values.get('tts_subtitles', True))
    subtitles.toggled.connect(lambda value: changed('tts_subtitles', value))
    controls['tts_subtitles'] = subtitles
    tts_layout.addWidget(subtitles)
    for index in range(tts_layout.count() - 1, -1, -1):
        existing = tts_layout.itemAt(index).widget()
        if existing is not None and existing.objectName() == 'reload_sentence_mixer':
            tts_layout.takeAt(index)
            existing.deleteLater()
    reload_mixer = QtWidgets.QPushButton('Reload sentence mixer data')
    reload_mixer.setObjectName('reload_sentence_mixer')
    reload_mixer.setMaximumWidth(240)
    reload_mixer.setEnabled(bool(sentence_mixer_loaded and sentence_mixer_loaded()))
    if reload_sentence_mixer is not None:
        reload_mixer.clicked.connect(reload_sentence_mixer)
    controls['reload_sentence_mixer'] = reload_mixer
    tts_layout.addWidget(reload_mixer)
    add_scroll_tab(tts_page, 'TTS')

    vocoder_page = QtWidgets.QWidget()
    vocoder_layout = QtWidgets.QFormLayout(vocoder_page)
    vocoder_layout.addRow(QtWidgets.QLabel(
        'Choose the MIDI melody used by Vocoder Mario. The list is scanned from assets/vocoder.'
    ))
    vocoder_melody = QtWidgets.QComboBox()
    vocoder_melody.setObjectName('vocoder_melody')
    melody_items = list(vocoder_melodies or [])
    for melody in melody_items:
        if isinstance(melody, (tuple, list)) and len(melody) >= 2:
            label, value = str(melody[0]), str(melody[1])
        else:
            value = str(melody)
            label = Path(value).stem.replace('_', ' ').replace('-', ' ').title()
        vocoder_melody.addItem(label, value)
    selected_melody = str(values.get('vocoder_melody', 'somber') or 'somber')
    selected_index = vocoder_melody.findData(selected_melody)
    vocoder_melody.setCurrentIndex(max(0, selected_index))
    vocoder_melody.setEnabled(bool(melody_items))
    vocoder_melody.currentIndexChanged.connect(
        lambda index: changed('vocoder_melody', vocoder_melody.itemData(index))
        if index >= 0 else None
    )
    vocoder_layout.addRow('Melody', vocoder_melody)
    reload_vocoder = QtWidgets.QPushButton('Reload melodies')
    reload_vocoder.setObjectName('reload_vocoder_melodies')
    vocoder_layout.addRow(reload_vocoder)
    if not melody_items:
        vocoder_layout.addRow(QtWidgets.QLabel('No MIDI files were found.'))
    controls['vocoder_melody'] = vocoder_melody

    def reload_vocoder_clicked():
        if reload_vocoder_melodies is None:
            return
        refreshed = reload_vocoder_melodies()
        blocker = QtCore.QSignalBlocker(vocoder_melody)
        vocoder_melody.clear()
        for melody in refreshed or ():
            if isinstance(melody, (tuple, list)) and len(melody) >= 2:
                label, value = str(melody[0]), str(melody[1])
            else:
                value = str(melody)
                label = Path(value).stem.replace('_', ' ').replace('-', ' ').title()
            vocoder_melody.addItem(label, value)
        selected = str(values.get('vocoder_melody', 'somber') or 'somber')
        selected_index = vocoder_melody.findData(selected)
        vocoder_melody.setCurrentIndex(max(0, selected_index))
        vocoder_melody.setEnabled(vocoder_melody.count() > 0)
        del blocker

    reload_vocoder.clicked.connect(reload_vocoder_clicked)
    add_scroll_tab(vocoder_page, 'Vocoder')

    songs_page = QtWidgets.QWidget()
    songs_layout = QtWidgets.QVBoxLayout(songs_page)
    supported = sorted(song_extensions or ())
    streamed = sorted(streamable_song_extensions or ())
    loaded = sorted(set(supported) - set(streamed))
    formats_label = QtWidgets.QLabel(
        'Supported formats: ' + (', '.join(supported) or 'Unavailable') + '\n\n'
        'Loaded into memory before playback: ' + (', '.join(loaded) or 'None') + '\n\n'
        'Streamed from the drive: ' + (', '.join(streamed) or 'None')
    )
    formats_label.setWordWrap(True)
    songs_layout.addWidget(formats_label)
    songs_layout.addWidget(QtWidgets.QLabel('Extra Song Folders'))
    song_folders = QtWidgets.QListWidget()
    song_folders.setObjectName('song_extra_folders')
    folders = values.get('song_extra_folders', [])
    if isinstance(folders, (tuple, list)):
        for folder in folders:
            if str(folder).strip():
                song_folders.addItem(str(folder))
    songs_layout.addWidget(song_folders, 1)
    song_folder_buttons = QtWidgets.QHBoxLayout()
    add_song_folder = QtWidgets.QPushButton('Add Folder…')
    remove_song_folder = QtWidgets.QPushButton('Remove Selected')
    song_folder_buttons.addWidget(add_song_folder)
    song_folder_buttons.addWidget(remove_song_folder)
    songs_layout.addLayout(song_folder_buttons)

    def update_song_folders():
        changed('song_extra_folders', [
            song_folders.item(row).text()
            for row in range(song_folders.count())
        ])

    def add_song_directory():
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            window, 'Add Extra Song Folder'
        )
        if not folder:
            return
        selected = Path(folder).expanduser()
        selected_key = str(selected.resolve())
        existing = {
            str(Path(song_folders.item(row).text()).expanduser().resolve())
            for row in range(song_folders.count())
        }
        if selected_key in existing:
            return
        song_folders.addItem(str(selected))
        update_song_folders()

    def remove_song_directory():
        row = song_folders.currentRow()
        if row < 0:
            return
        song_folders.takeItem(row)
        update_song_folders()

    add_song_folder.clicked.connect(add_song_directory)
    remove_song_folder.clicked.connect(remove_song_directory)
    controls['song_extra_folders'] = song_folders
    add_scroll_tab(songs_page, 'Songs')

    advanced_page = QtWidgets.QWidget()
    advanced_layout = QtWidgets.QVBoxLayout(advanced_page)
    cache_root = Path(tempfile.gettempdir()) / 'marioassistant'
    cache_label = QtWidgets.QLabel(
        f'Cached sentence mixes and other Mario cache files are stored in {cache_root}. '
        'They stay there until you clear the cache.'
    )
    cache_label.setWordWrap(True)
    advanced_layout.addWidget(cache_label)
    clear_cache_button = QtWidgets.QPushButton('Clear cache')

    def clear_cache_clicked():
        if clear_cache is None:
            return
        try:
            clear_cache()
        except OSError as exc:
            QtWidgets.QMessageBox.critical(
                window, 'Clear cache', f'Could not clear Mario’s cache.\n{exc}'
            )
        else:
            QtWidgets.QMessageBox.information(
                window, 'Clear cache', 'Mario’s cache has been cleared.'
            )

    clear_cache_button.clicked.connect(clear_cache_clicked)
    advanced_layout.addWidget(clear_cache_button)
    move_accessories = QtWidgets.QCheckBox('Move accessories with Mario')
    move_accessories.setChecked(bool(values.get('move_accessories_with_mario', False)))
    move_accessories.stateChanged.connect(lambda state: changed('move_accessories_with_mario', bool(state)))
    controls['move_accessories_with_mario'] = move_accessories
    advanced_layout.addWidget(move_accessories)
    use_gamemode = QtWidgets.QCheckBox('Use GameMode')
    use_gamemode.setChecked(bool(values.get('use_gamemode', False)))
    use_gamemode.setEnabled(bool(gamemode_available))
    use_gamemode.stateChanged.connect(lambda state: changed('use_gamemode', bool(state)))
    controls['use_gamemode'] = use_gamemode
    advanced_layout.addWidget(use_gamemode)
    disable_coin_popups = QtWidgets.QCheckBox('Disable MarioCoin popups')
    disable_coin_popups.setChecked(bool(values.get('disable_coin_popups', False)))
    disable_coin_popups.stateChanged.connect(lambda state: changed('disable_coin_popups', bool(state)))
    controls['disable_coin_popups'] = disable_coin_popups
    advanced_layout.addWidget(disable_coin_popups)
    advanced_layout.addStretch(1)
    add_scroll_tab(advanced_page, 'Advanced')

    weather_page = QtWidgets.QWidget()
    weather_form = QtWidgets.QFormLayout(weather_page)
    location_help = QtWidgets.QLabel('Choose a city and country for weather and local news. Leave them blank to use your approximate network location.')
    location_help.setWordWrap(True)
    weather_form.addRow(location_help)
    for label, name in (('City', 'weather_city'), ('Country code (for example, AR)', 'weather_country_code')):
        field = QtWidgets.QLineEdit(str(values.get(name, '') or ''))
        field.setObjectName(name)
        field.editingFinished.connect(lambda field=field, name=name: changed(name, field.text().strip()))
        controls[name] = field
        weather_form.addRow(label, field)
    add_scroll_tab(weather_page, 'Weather')

    news_page = QtWidgets.QWidget()
    news_form = QtWidgets.QFormLayout(news_page)
    news_help = QtWidgets.QLabel('Mario can watch preferred news networks and notify you when a newer article or broadcast is available.')
    news_help.setWordWrap(True)
    news_form.addRow(news_help)
    news_networks = QtWidgets.QListWidget()
    news_networks.setObjectName('preferred_news_networks')
    configured_news = values.get('preferred_news_networks', [])
    if not isinstance(configured_news, (list, tuple)):
        configured_news = []
    seen_news = set()
    for item in configured_news:
        network = str(item).strip()
        key = network.casefold()
        if network and key not in seen_news:
            seen_news.add(key)
            news_networks.addItem(network)
    capability_colors = {
        'websub': '#00a000',
        'webhook': '#00cfc0',
        'push': '#9b59ff',
        'poll': '#ff8c00',
        'missing': '#ff4040',
    }

    class CapabilityBridge(QtCore.QObject):
        updated = QtCore.Signal(object, str)

    capability_bridge = CapabilityBridge()

    def mark_network_capability(item, capability):
        color = capability_colors.get(capability)
        if color:
            item.setForeground(QtGui.QColor(color))
        item.setToolTip({
            'websub': 'WebSub hub discovered (push requires a reachable callback).',
            'webhook': 'Webhook endpoint discovered (push requires a reachable callback).',
            'push': 'Push-style feed discovered.',
            'missing': 'No usable RSS/feed endpoint was found.',
            'poll': 'No push transport advertised; Mario will use conditional polling.',
        }.get(capability, 'Checking news update transport…'))

    capability_bridge.updated.connect(mark_network_capability)

    def probe_network(item):
        network = item.text()
        def worker():
            try:
                capability = discover_network_capability(network)
            except Exception as exc:
                print(
                    f'MarioAssistant news capability probe failed for {network!r}: '
                    f'{type(exc).__name__}: {exc}',
                    flush=True,
                )
                capability = 'missing'
            capability_bridge.updated.emit(item, capability)
        threading.Thread(target=worker, daemon=True).start()

    for row in range(news_networks.count()):
        item = news_networks.item(row)
        mark_network_capability(item, 'poll')
        probe_network(item)
    news_form.addRow('Preferred news networks', news_networks)
    news_buttons = QtWidgets.QWidget()
    news_button_layout = QtWidgets.QHBoxLayout(news_buttons)
    news_button_layout.setContentsMargins(0, 0, 0, 0)
    add_news = QtWidgets.QPushButton('Add network…')
    remove_news = QtWidgets.QPushButton('Remove selected')
    check_news = QtWidgets.QPushButton('Check now')
    news_button_layout.addWidget(add_news)
    news_button_layout.addWidget(remove_news)
    news_button_layout.addWidget(check_news)
    news_form.addRow(news_buttons)

    def check_news_now_clicked():
        if check_news_now is None:
            return
        check_news.setEnabled(False)
        check_news.setText('Checking…')
        try:
            check_news_now()
        finally:
            check_news.setEnabled(True)
            check_news.setText('Check now')

    check_news.clicked.connect(check_news_now_clicked)

    def save_news_networks():
        changed('preferred_news_networks', [
            news_networks.item(row).text().strip()
            for row in range(news_networks.count())
            if news_networks.item(row).text().strip()
        ])

    def add_news_network():
        value, accepted = QtWidgets.QInputDialog.getText(window, 'Add preferred news network', 'News network:')
        value = value.strip()
        if accepted and value and not any(news_networks.item(row).text().casefold() == value.casefold() for row in range(news_networks.count())):
            news_networks.addItem(value)
            item = news_networks.item(news_networks.count() - 1)
            mark_network_capability(item, 'poll')
            probe_network(item)
            save_news_networks()

    def remove_news_network():
        row = news_networks.currentRow()
        if row >= 0:
            news_networks.takeItem(row)
            save_news_networks()

    add_news.clicked.connect(add_news_network)
    remove_news.clicked.connect(remove_news_network)
    add_scroll_tab(news_page, 'News')

    controls.update({
        'speech_use_one_method_only': use_one_method,
        'speech_preferred_method': preferred_method,
        'speech_enable_vosk': enable_vosk,
        'speech_enable_smart_vosk': enable_smart_vosk,
        'speech_enable_google': enable_google,
        'speech_enable_wake_word': enable_wake_word,
        'wake_word_sensitivity': wake_sensitivity,
        'finish_sensitivity': finish_sensitivity,
    })
    google_online = [False]

    def current_order():
        return [
            method_order.item(row).data(QtCore.Qt.ItemDataRole.UserRole)
            for row in range(method_order.count())
        ]

    def method_availability():
        vosk_enabled = enable_vosk.isChecked()
        quick_available = vosk_enabled and (assets_dir / 'vosk').is_dir()
        smart_available = (
            vosk_enabled and enable_smart_vosk.isChecked()
            and (assets_dir / 'vosksmart').is_dir()
        )
        google_available = enable_google.isChecked() and google_online[0]
        return {
            'vosk_quick': quick_available,
            'google': google_available,
            'vosk_smart': smart_available,
        }

    def update_method_controls():
        available = method_availability()
        for method, item in order_items.items():
            flags = item.flags()
            if available[method]:
                flags |= (
                    QtCore.Qt.ItemFlag.ItemIsEnabled
                    | QtCore.Qt.ItemFlag.ItemIsSelectable
                    | QtCore.Qt.ItemFlag.ItemIsDragEnabled
                )
            else:
                flags &= ~(
                    QtCore.Qt.ItemFlag.ItemIsEnabled
                    | QtCore.Qt.ItemFlag.ItemIsSelectable
                    | QtCore.Qt.ItemFlag.ItemIsDragEnabled
                )
            item.setFlags(flags)
        for index, (method, _) in enumerate(method_options):
            item = preferred_model.item(index)
            flags = item.flags()
            if available[method]:
                flags |= QtCore.Qt.ItemFlag.ItemIsEnabled
            else:
                flags &= ~QtCore.Qt.ItemFlag.ItemIsEnabled
            item.setFlags(flags)
        one_only = use_one_method.isChecked()
        method_order.setEnabled(not one_only)
        preferred_method.setEnabled(one_only)
        enable_smart_vosk.setEnabled(
            enable_vosk.isChecked() and (assets_dir / 'vosksmart').is_dir()
        )
        if google_online[0]:
            online_status.setText('Google is online')
        else:
            online_status.setText('Google is offline or unavailable')

    def primary_method_changed(name, value):
        other_name = 'speech_enable_google' if name == 'speech_enable_vosk' else 'speech_enable_vosk'
        if not value and not controls[other_name].isChecked():
            control = controls[name]
            blocker = QtCore.QSignalBlocker(control)
            control.setChecked(True)
            del blocker
            QtWidgets.QMessageBox.information(
                window,
                'Speech Recognition',
                'At least one recognition provider must remain enabled.',
            )
            return
        changed(name, value)
        update_method_controls()

    use_one_method.toggled.connect(
        lambda value: (changed('speech_use_one_method_only', value), update_method_controls())
    )
    enable_vosk.toggled.connect(
        lambda value: primary_method_changed('speech_enable_vosk', value)
    )
    enable_smart_vosk.toggled.connect(
        lambda value: (changed('speech_enable_smart_vosk', value), update_method_controls())
    )
    enable_google.toggled.connect(
        lambda value: primary_method_changed('speech_enable_google', value)
    )
    enable_wake_word.toggled.connect(
        lambda value: changed('speech_enable_wake_word', value)
    )

    def update_wake_sensitivity(value):
        wake_sensitivity_value.setText(str(value))
        if value == 0 and enable_wake_word.isChecked():
            enable_wake_word.setChecked(False)
        enable_wake_word.setEnabled(value > 0)
        if not wake_sensitivity.isSliderDown():
            changed('wake_word_sensitivity', value)

    wake_sensitivity.valueChanged.connect(update_wake_sensitivity)
    wake_sensitivity.sliderReleased.connect(
        lambda: changed('wake_word_sensitivity', wake_sensitivity.value())
    )

    def update_finish_sensitivity(value):
        finish_sensitivity_value.setText(str(value))
        if not finish_sensitivity.isSliderDown():
            changed('finish_sensitivity', value)

    finish_sensitivity.valueChanged.connect(update_finish_sensitivity)
    finish_sensitivity.sliderReleased.connect(
        lambda: changed('finish_sensitivity', finish_sensitivity.value())
    )
    preferred_method.currentIndexChanged.connect(
        lambda index: changed(
            'speech_preferred_method',
            preferred_method.itemData(index, QtCore.Qt.ItemDataRole.UserRole),
        ) if index >= 0 else None
    )
    method_order.model().rowsMoved.connect(
        lambda *args: changed('speech_method_order', current_order())
    )
    update_method_controls()

    class OnlineCheck(QtCore.QObject):
        result = QtCore.Signal(bool)

        @QtCore.Slot(bool)
        def apply(self, value):
            google_online[0] = value
            update_method_controls()

    online_check = OnlineCheck(window)
    online_check.result.connect(online_check.apply)

    def check_online():
        available = False
        try:
            request = urllib.request.Request(
                'https://www.google.com/generate_204',
                method='GET',
                headers={'User-Agent': 'MarioAssistant'},
            )
            with urllib.request.urlopen(request, timeout=1.5) as response:
                available = response.status in (200, 204)
        except Exception:
            pass
        try:
            online_check.result.emit(available)
        except RuntimeError:
            pass

    threading.Thread(target=check_online, daemon=True).start()

    def sync(name, value):
        if name == 'sentence_mixer_loaded':
            controls['reload_sentence_mixer'].setEnabled(bool(value))
            return
        control = controls[name]
        blocker = QtCore.QSignalBlocker(control)
        if isinstance(control, QtWidgets.QCheckBox):
            control.setChecked(value)
        elif isinstance(control, QtWidgets.QComboBox):
            control.setCurrentIndex(control.findData(value, QtCore.Qt.ItemDataRole.UserRole))
        elif isinstance(control, QtWidgets.QLineEdit):
            control.setText(str(value or ''))
        else:
            control.setValue(value)
        del blocker
        if name == 'speech_use_one_method_only':
            update_method_controls()

    return window, sync
