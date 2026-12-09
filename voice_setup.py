import sys


def main():
    try:
        from PySide6 import QtWidgets
    except ImportError:
        print('none')
        return 0
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(['MarioAssistant setup'])
    dialog = QtWidgets.QDialog()
    dialog.setWindowTitle('MarioAssistant voice setup')
    dialog.setFixedSize(430, 170)
    layout = QtWidgets.QVBoxLayout(dialog)
    message = QtWidgets.QLabel(
        'Choose whether to install voice-command dependencies.\n'
        'No voice commands avoids Vosk and SRT installation problems.'
    )
    message.setWordWrap(True)
    layout.addWidget(message)
    buttons = QtWidgets.QDialogButtonBox()
    install = buttons.addButton('Install voice commands', QtWidgets.QDialogButtonBox.AcceptRole)
    disable = buttons.addButton('No voice commands', QtWidgets.QDialogButtonBox.DestructiveRole)
    buttons.rejected.connect(dialog.reject)
    install.clicked.connect(dialog.accept)
    disable.clicked.connect(lambda: dialog.done(2))
    layout.addWidget(buttons)
    result = dialog.exec()
    print('vosk' if result == QtWidgets.QDialog.Accepted else 'none')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
