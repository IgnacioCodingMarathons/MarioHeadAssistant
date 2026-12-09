import os
import json
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import sys
import venv
import zipfile
from pathlib import Path

from app_paths import data_dir


ROOT = Path(__file__).resolve().parent
ENV = ROOT / '.venv'
TOOLS = ROOT / 'tools'
STATE = ROOT / '.setup-state.json'


def run(command):
    print('>', ' '.join(map(str, command)), flush=True)
    subprocess.check_call(command, cwd=ROOT)


def ensure_pip(python):
    if subprocess.run([str(python), '-m', 'pip', '--version'], cwd=ROOT).returncode:
        run([str(python), '-m', 'ensurepip', '--upgrade'])


def go_executable():
    bundled = TOOLS / 'go' / 'bin' / ('go.exe' if os.name == 'nt' else 'go')
    return str(bundled) if bundled.is_file() else shutil.which('go')


def ensure_go():
    existing = go_executable()
    if existing:
        return existing
    system = {'win32': 'windows', 'darwin': 'darwin'}.get(sys.platform, 'linux')
    machine = platform.machine().lower()
    architecture = 'arm64' if machine in {'arm64', 'aarch64'} else 'amd64'
    with urllib.request.urlopen('https://go.dev/dl/?mode=json', timeout=20) as response:
        releases = json.load(response)
    asset = next(
        file for release in releases if release.get('stable')
        for file in release.get('files', [])
        if file.get('os') == system and file.get('arch') == architecture
        and file.get('kind') == 'archive'
    )
    archive = TOOLS / asset['filename']
    TOOLS.mkdir(parents=True, exist_ok=True)
    try:
        if not archive.exists():
            urllib.request.urlretrieve('https://go.dev/dl/' + asset['filename'], archive)
        staging = Path(tempfile.mkdtemp(prefix='go-install-', dir=TOOLS))
        if archive.suffix == '.zip':
            with zipfile.ZipFile(archive) as source:
                source.extractall(staging)
        else:
            with tarfile.open(archive) as source:
                try:
                    source.extractall(staging, filter='data')
                except TypeError:
                    source.extractall(staging)
        installed = TOOLS / 'go'
        if installed.exists():
            shutil.rmtree(installed)
        shutil.move(str(staging / 'go'), installed)
        archive.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    except Exception:
        archive.unlink(missing_ok=True)
        raise
    return go_executable()


def write_state(stage):
    STATE.write_text(json.dumps({'completed': stage}), encoding='utf-8')


def configure_voice(python):
    try:
        result = subprocess.run(
            [str(python), 'voice_setup.py'], cwd=ROOT,
            capture_output=True, text=True, check=True,
        )
        choice = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else 'none'
    except (OSError, subprocess.CalledProcessError):
        choice = 'none'
    settings_path = data_dir() / 'itsame.json'
    try:
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings = json.loads(settings_path.read_text(encoding='utf-8')) if settings_path.exists() else {}
    except (OSError, ValueError, TypeError):
        settings = {}
    if choice == 'vosk':
        run([str(python), '-m', 'pip', 'install', '--only-binary=:all:', '-r', 'requirements-voice.txt'])
        settings['voice_commands_enabled'] = True
    else:
        settings['voice_commands_enabled'] = False
    settings_path.write_text(json.dumps(settings, indent=2) + '\n', encoding='utf-8')
    write_state('voice')


def main():
    if sys.version_info < (3, 11):
        raise SystemExit('Python 3.11 or newer is required.')
    if STATE.exists():
        try:
            previous = json.loads(STATE.read_text(encoding='utf-8')).get('completed')
            if previous:
                print(f'Resuming setup after: {previous}', flush=True)
        except (OSError, ValueError, TypeError):
            STATE.unlink(missing_ok=True)
    if os.name == 'nt':
        python = ENV / 'Scripts' / 'python.exe'
    else:
        python = ENV / 'bin' / 'python'
    if not python.exists():
        print(f'Creating {ENV}...', flush=True)
        venv.EnvBuilder(with_pip=True, clear=False).create(ENV)
    write_state('environment')
    ensure_pip(python)
    run([str(python), '-m', 'pip', 'install', '--upgrade', 'pip'])
    write_state('pip')
    run([str(python), '-m', 'pip', 'install', '--only-binary=:all:', '-r', 'requirements.txt'])
    write_state('dependencies')
    try:
        configure_voice(python)
    except subprocess.CalledProcessError as exc:
        print(f'Voice dependencies were not installed: {exc}', flush=True)
        settings_path = data_dir() / 'itsame.json'
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps({'voice_commands_enabled': False}, indent=2) + '\n', encoding='utf-8')
    try:
        go = ensure_go()
        print(f'Go toolchain ready: {go}', flush=True)
        write_state('go')
    except Exception as exc:
        print(f'Go toolchain download skipped: {exc}', flush=True)
    command = f'{python} main.py' if os.name == 'nt' else f'{python} main.py'
    print(f'\nReady. Start MarioAssistant with:\n  {command}')


if __name__ == '__main__':
    main()
