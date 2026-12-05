import os
import subprocess
from pathlib import Path


_root = Path(__file__).resolve().parent
if sys.platform == 'win32':
    _path = _root / 'mario_native.dll'
elif sys.platform == 'darwin':
    _path = _root / 'libmario_native.dylib'
else:
    _path = _root / 'libmario_native.so'

def normalize_html(value):
    text = str(value)
    stripped = text.strip()
    return stripped if not stripped or stripped.lower().startswith('<!doctype') else '<!doctype html>\n' + stripped


def launch_editor(existing=None):
    if existing is not None and hasattr(existing, 'poll') and existing.poll() is None:
        return existing
    candidates = (
        _root / 'mario_hypertext',
        _root / 'mario_hypertext.exe',
    )
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return subprocess.Popen([os.fspath(candidate)], cwd=os.fspath(_root.parent))
    raise RuntimeError(
        'MarioHypertext Go/MIQT editor is not built. Run python3 build_native.py '
        'after installing MIQT and Qt6 development libraries.'
    )
