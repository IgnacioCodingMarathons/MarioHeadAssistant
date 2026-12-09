import os
import subprocess
import sys
import venv
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ENV = ROOT / '.venv'


def run(command):
    print('>', ' '.join(map(str, command)), flush=True)
    subprocess.check_call(command, cwd=ROOT)


def ensure_pip(python):
    if subprocess.run([str(python), '-m', 'pip', '--version'], cwd=ROOT).returncode:
        run([str(python), '-m', 'ensurepip', '--upgrade'])


def main():
    if sys.version_info < (3, 11):
        raise SystemExit('Python 3.11 or newer is required.')
    if os.name == 'nt':
        python = ENV / 'Scripts' / 'python.exe'
    else:
        python = ENV / 'bin' / 'python'
    if not python.exists():
        print(f'Creating {ENV}...', flush=True)
        venv.EnvBuilder(with_pip=True, clear=False).create(ENV)
    ensure_pip(python)
    run([str(python), '-m', 'pip', 'install', '--upgrade', 'pip'])
    run([str(python), '-m', 'pip', 'install', '-r', 'requirements.txt'])
    command = f'{python} main.py' if os.name == 'nt' else f'{python} main.py'
    print(f'\nReady. Start MarioAssistant with:\n  {command}')


if __name__ == '__main__':
    main()
