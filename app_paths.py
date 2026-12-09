import os
import shutil
import sys
import tempfile
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = PROJECT_DIR / 'assets'
APP_NAME = 'MarioAssistant'


def _root_from_environment(variable, fallback):
    return Path(os.environ.get(variable, fallback)).expanduser()


def data_dir():
    if sys.platform == 'win32':
        root = _root_from_environment('APPDATA', Path.home() / 'AppData' / 'Roaming')
    elif sys.platform == 'darwin':
        root = Path.home() / 'Library' / 'Application Support'
    else:
        root = _root_from_environment('XDG_DATA_HOME', Path.home() / '.local' / 'share')
    return root / APP_NAME


def cache_dir():
    if sys.platform == 'win32':
        root = _root_from_environment('LOCALAPPDATA', data_dir().parent / 'Local')
    elif sys.platform == 'darwin':
        root = Path.home() / 'Library' / 'Caches'
    else:
        root = _root_from_environment('XDG_CACHE_HOME', Path.home() / '.cache')
    return root / APP_NAME


def runtime_dir(name):
    return Path(tempfile.gettempdir()) / APP_NAME / name


def logs_dir():
    return data_dir() / 'logs'


def find_executable(name):
    bundled = PROJECT_DIR / 'tools' / name
    if sys.platform == 'win32' and bundled.suffix.casefold() != '.exe':
        bundled = bundled.with_suffix('.exe')
    if bundled.is_file():
        return str(bundled)
    found = shutil.which(name)
    if found:
        return found
    if name == 'ffmpeg':
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, OSError):
            return None
    return None
