import random


TITLE = "Save the Pizza Pie!"
ACTION = "save_pizza_pie"


def create_save_pizza_pie_window(QtCore, QtGui, QtWidgets, on_close, play_pizza_sound):
    class PizzaDefense(QtWidgets.QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle(TITLE)
            self.resize(760, 540)
            self.setMinimumSize(600, 420)
            self.health = 100
            self.score = 0
            self.wave = 1
            self.running = False
            self.enemies = []
            self.towers = []
            self.last_spawn = 0
            self.last_attack = 0
            self.spawn_interval = 1500
            self.pizza_pixmap = QtGui.QPixmap()
            self.mario_pixmap = QtGui.QPixmap("assets/mariomenu/move.png")
            if not self.mario_pixmap.isNull():
                self.mario_pixmap = self.mario_pixmap.transformed(
                    QtGui.QTransform().scale(-1, 1),
                    QtCore.Qt.TransformationMode.FastTransformation,
                )
            self.timer = QtCore.QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.controls = QtWidgets.QHBoxLayout()
            self.cheese_button = QtWidgets.QPushButton("Cheese Tower")
            self.pepper_button = QtWidgets.QPushButton("Pepperoni Tower")
            self.start_button = QtWidgets.QPushButton("Start Wave")
            self.controls.addWidget(self.cheese_button)
            self.controls.addWidget(self.pepper_button)
            self.controls.addStretch(1)
            self.controls.addWidget(self.start_button)
            self.info = QtWidgets.QLabel()
            self.info.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            layout = QtWidgets.QVBoxLayout(self)
            layout.addWidget(self.info)
            layout.addWidget(self._board())
            layout.addLayout(self.controls)
            self.cheese_button.clicked.connect(lambda: self.add_tower("cheese"))
            self.pepper_button.clicked.connect(lambda: self.add_tower("pepperoni"))
            self.start_button.clicked.connect(self.start_wave)
            self.update_info()

        def _board(self):
            class Board(QtWidgets.QWidget):
                def paintEvent(board_self, event):
                    painter = QtGui.QPainter(board_self)
                    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
                    painter.fillRect(board_self.rect(), QtGui.QColor("#202531"))
                    pizza_center = QtCore.QPoint(board_self.width() - 110, board_self.height() // 2)
                    painter.setBrush(QtGui.QColor("#d99b45"))
                    painter.setPen(QtGui.QPen(QtGui.QColor("#8c5427"), 6))
                    painter.drawEllipse(pizza_center, 75, 75)
                    painter.setBrush(QtGui.QColor("#e7c05c"))
                    painter.setPen(QtCore.Qt.PenStyle.NoPen)
                    for x, y in ((-22, -20), (20, -10), (-5, 24), (35, 28), (-38, 18)):
                        painter.drawEllipse(pizza_center + QtCore.QPoint(x, y), 7, 7)
                    for x, y in self.towers:
                        painter.setBrush(QtGui.QColor("#57b4d8"))
                        painter.drawRect(x - 12, y - 12, 24, 24)
                    for enemy in self.enemies:
                        px = int(enemy[0])
                        py = int(enemy[1])
                        if self.mario_pixmap.isNull():
                            painter.setBrush(QtGui.QColor("#d94d4d"))
                            painter.drawEllipse(QtCore.QPoint(px, py), 18, 18)
                        else:
                            painter.drawPixmap(px - 22, py - 22, 44, 44, self.mario_pixmap)
                    painter.end()

            self.board = Board(self)
            self.board.setMinimumHeight(330)
            return self.board

        def update_info(self):
            self.info.setText(f"Pizza health: {max(0, self.health)}%    Wave: {self.wave}    Score: {self.score}")

        def start_wave(self):
            if self.running:
                return
            self.running = True
            self.last_spawn = 0
            self.start_button.setEnabled(False)
            self.timer.start(50)

        def add_tower(self, kind):
            if not self.running:
                return
            x = 100 + len(self.towers) * 58
            y = self.board.height() - 70 - (len(self.towers) % 2) * 55
            self.towers.append((x, y))
            self.board.update()

        def spawn_enemy(self):
            self.enemies.append([30.0, random.randint(45, max(46, self.board.height() - 45)), 0.0])
            try:
                if play_pizza_sound is not None:
                    play_pizza_sound()
            except Exception:
                pass

        def tick(self):
            self.last_spawn += 50
            self.last_attack += 50
            if self.last_spawn >= self.spawn_interval:
                self.last_spawn = 0
                self.spawn_enemy()
            pizza_x = self.board.width() - 110
            kept = []
            for enemy in self.enemies:
                enemy[0] += 1.8
                if enemy[0] >= pizza_x - 35:
                    self.health -= 8
                else:
                    kept.append(enemy)
            self.enemies = kept
            if self.last_attack >= 300 and self.towers and self.enemies:
                self.last_attack = 0
                target = self.enemies[0]
                target[2] += len(self.towers) * 7
                if target[2] >= 100:
                    self.enemies.pop(0)
                    self.score += 10
            if self.health <= 0:
                self.running = False
                self.timer.stop()
                self.start_button.setEnabled(True)
                self.info.setText("The pizza was eaten! Press Start Wave to try again.")
            self.update_info()
            self.board.update()

        def reset_game(self):
            self.timer.stop()
            self.health = 100
            self.score = 0
            self.wave = 1
            self.running = False
            self.enemies.clear()
            self.towers.clear()
            self.start_button.setEnabled(True)
            self.update_info()
            self.board.update()

        def presence_stats(self):
            return f"Pizza: {max(0, self.health)}% - Wave: {self.wave} - Score: {self.score}"

        def closeEvent(self, event):
            self.timer.stop()
            on_close()
            super().closeEvent(event)

    return PizzaDefense()
