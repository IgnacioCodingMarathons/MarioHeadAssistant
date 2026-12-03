def create_reload_window(QtCore, QtWidgets, entries, reload_component):
    window = QtWidgets.QDialog()
    window.setWindowTitle('Reload MarioAssistant')
    window.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
    window.resize(470, 560)
    layout = QtWidgets.QVBoxLayout(window)
    intro = QtWidgets.QLabel('Choose what you want MarioAssistant to reload.')
    intro.setWordWrap(True)
    layout.addWidget(intro)
    tree = QtWidgets.QTreeWidget()
    tree.setHeaderHidden(True)
    groups = {}
    for category, label, key in entries:
        parent = groups.get(category)
        if parent is None:
            parent = QtWidgets.QTreeWidgetItem(tree, [category])
            parent.setFlags(
                parent.flags()
                | QtCore.Qt.ItemFlag.ItemIsUserCheckable
                | QtCore.Qt.ItemFlag.ItemIsAutoTristate
            )
            parent.setCheckState(0, QtCore.Qt.CheckState.Unchecked)
            parent.setExpanded(True)
            groups[category] = parent
        item = QtWidgets.QTreeWidgetItem(parent, [label])
        item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, QtCore.Qt.CheckState.Unchecked)
        item.setData(0, QtCore.Qt.ItemDataRole.UserRole, key)
    layout.addWidget(tree, 1)
    status = QtWidgets.QLabel('Ready.')
    status.setWordWrap(True)
    layout.addWidget(status)
    progress = QtWidgets.QProgressBar()
    progress.setRange(0, 1)
    progress.setValue(0)
    layout.addWidget(progress)
    buttons = QtWidgets.QDialogButtonBox()
    reload_button = buttons.addButton('Reload!', QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
    cancel_button = buttons.addButton('Cancel', QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
    layout.addWidget(buttons)

    def selected_items():
        selected = []
        for parent_index in range(tree.topLevelItemCount()):
            parent = tree.topLevelItem(parent_index)
            for child_index in range(parent.childCount()):
                item = parent.child(child_index)
                if item.checkState(0) == QtCore.Qt.CheckState.Checked:
                    selected.append((item.text(0), item.data(0, QtCore.Qt.ItemDataRole.UserRole)))
        selected.sort(key=lambda item: item[1] == 'marioassistant')
        return selected

    def run_reload():
        selected = selected_items()
        if not selected:
            status.setText('Select at least one component to reload.')
            return
        reload_button.setEnabled(False)
        cancel_button.setEnabled(False)
        tree.setEnabled(False)
        progress.setRange(0, len(selected))
        progress.setValue(0)
        failures = []
        for index, (label, key) in enumerate(selected, 1):
            status.setText(f'Reloading {label}…')
            QtWidgets.QApplication.processEvents()
            try:
                reload_component(key)
            except Exception as exc:
                failures.append(f'{label}: {type(exc).__name__}: {exc}')
            progress.setValue(index)
            QtWidgets.QApplication.processEvents()
        if failures:
            status.setText('Reload finished with errors:\n' + '\n'.join(failures))
            reload_button.setEnabled(True)
            cancel_button.setEnabled(True)
            tree.setEnabled(True)
        else:
            status.setText('Reload complete.')
            window.accept()

    reload_button.clicked.connect(run_reload)
    cancel_button.clicked.connect(window.reject)
    window._tree = tree
    window._status = status
    window._progress = progress
    return window
