import json
import threading
import urllib.parse
import urllib.request


class MapsWindow:
    def __init__(self, QtCore, QtWidgets, ride_ready):
        self.QtCore = QtCore
        self.QtWidgets = QtWidgets
        self.ride_ready = ride_ready
        self.window = QtWidgets.QWidget()
        self.window.setWindowTitle("Mario's Maps")
        self.window.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
        self.window.resize(390, 210)
        self.window.setStyleSheet(
            'QWidget { background: #f4f1e8; color: #202020; font-family: "Segoe UI"; }'
            'QLineEdit { background: white; border: 1px solid #8b8b8b; padding: 4px; }'
            'QPushButton { background: #e7e2d2; border: 1px solid #777; padding: 5px 12px; }'
            'QPushButton:hover { background: #fff9dc; }'
            'QPushButton:pressed { border-style: inset; }'
        )
        layout = QtWidgets.QVBoxLayout(self.window)
        layout.addWidget(QtWidgets.QLabel('Where are you going?'))
        self.destination = QtWidgets.QLineEdit()
        self.destination.setPlaceholderText('Destination')
        layout.addWidget(self.destination)
        layout.addWidget(QtWidgets.QLabel('Starting point (optional)'))
        self.start = QtWidgets.QLineEdit()
        self.start.setPlaceholderText('Use current location if blank')
        layout.addWidget(self.start)
        self.status = QtWidgets.QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QtWidgets.QHBoxLayout()
        self.ride = QtWidgets.QPushButton("Let's ride!")
        close = QtWidgets.QPushButton('Cancel')
        buttons.addWidget(self.ride)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.ride.clicked.connect(self._ride_clicked)
        close.clicked.connect(self.window.close)

    def _ride_clicked(self):
        destination = self.destination.text().strip()
        start = self.start.text().strip()
        if not destination:
            self.status.setText('Enter a destination first.')
            return
        self.ride.setEnabled(False)
        self.status.setText('Finding the fastest route…')

        def work():
            try:
                route = calculate_route(destination, start)
                self.ride_ready(route)
                self.QtCore.QMetaObject.invokeMethod(
                    self.window, 'close', self.QtCore.Qt.ConnectionType.QueuedConnection
                )
            except Exception as exc:
                message = str(exc)
                self.QtCore.QMetaObject.invokeMethod(
                    self.status, 'setText', self.QtCore.Qt.ConnectionType.QueuedConnection,
                    self.QtCore.Q_ARG(str, f'Could not plan the ride: {message}')
                )
                self.QtCore.QMetaObject.invokeMethod(
                    self.ride, 'setEnabled', self.QtCore.Qt.ConnectionType.QueuedConnection,
                    self.QtCore.Q_ARG(bool, True)
                )

        threading.Thread(target=work, daemon=True).start()


def create_maps_window(QtCore, QtWidgets, ride_ready):
    controller = MapsWindow(QtCore, QtWidgets, ride_ready)
    controller.window._maps_controller = controller
    return controller.window


def _request_json(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'MarioAssistant/1.0'})
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode('utf-8'))


def _geocode(query):
    params = urllib.parse.urlencode({'q': query, 'format': 'jsonv2', 'limit': 1})
    results = _request_json(f'https://nominatim.openstreetmap.org/search?{params}')
    if not results:
        raise ValueError(f'Location not found: {query}')
    return float(results[0]['lon']), float(results[0]['lat'])


def calculate_route(destination, start=''):
    target = _geocode(destination)
    if start:
        origin = _geocode(start)
    else:
        location = _request_json('https://ipapi.co/json/')
        if not location.get('latitude') or not location.get('longitude'):
            raise ValueError('Current location could not be determined.')
        origin = (float(location['longitude']), float(location['latitude']))
    coordinates = f'{origin[0]},{origin[1]};{target[0]},{target[1]}'
    params = urllib.parse.urlencode({
        'overview': 'false', 'steps': 'true', 'annotations': 'false',
    })
    route_data = _request_json(
        f'https://router.project-osrm.org/route/v1/driving/{coordinates}?{params}'
    )
    routes = route_data.get('routes') or []
    if not routes:
        raise ValueError('No drivable route was found.')
    route = routes[0]
    instructions = []
    for leg in route.get('legs', []):
        for step in leg.get('steps', []):
            maneuver = step.get('maneuver', {})
            instruction = step.get('name') or 'the road ahead'
            action = maneuver.get('instruction') or maneuver.get('type', 'Continue').replace('_', ' ').title()
            instructions.append(f'{action} onto {instruction}.')
    return {
        'instructions': instructions or ['Continue to your destination.'],
        'distance_m': route.get('distance', 0),
        'duration_s': route.get('duration', 0),
    }
