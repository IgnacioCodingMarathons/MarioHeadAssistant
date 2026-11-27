import shutil
import subprocess
import sys
from pathlib import Path


PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT / 'optilib'
BUILD_DIR = PROJECT / 'c-build'
SOURCE = ROOT / 'src' / 'native_accel.c'
TARGETS = {
    'linux': (('cc', 'gcc', 'clang'), ROOT / 'libmario_native.so', ['-fPIC', '-shared']),
    'darwin': (('clang',), ROOT / 'libmario_native.dylib', ['-fPIC', '-dynamiclib']),
    'win32': (('x86_64-w64-mingw32-gcc', 'i686-w64-mingw32-gcc'), ROOT / 'mario_native.dll', ['-shared']),
}


def build(target):
    compiler_names, output, platform_flags = TARGETS[target]
    compiler = next((shutil.which(name) for name in compiler_names if shutil.which(name)), None)
    if compiler is None:
        raise RuntimeError(f'No C compiler found for {target}.')
    subprocess.run([
        compiler, '-O3', '-std=c11', *platform_flags,
        '-o', str(output), str(SOURCE),
    ], check=True, cwd=str(BUILD_DIR))
    print(output)


def main():
    requested = sys.argv[1:] or [sys.platform]
    for target in requested:
        if target == 'all':
            targets = list(TARGETS)
        else:
            targets = [target]
        for platform in targets:
            if platform not in TARGETS:
                raise SystemExit(f'Unsupported target: {platform}')
            try:
                build(platform)
            except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
                if requested == [sys.platform]:
                    print(f'Native build unavailable: {exc}. Python fallbacks remain available.')
                else:
                    print(f'Skipped {platform}: {exc}')


if __name__ == '__main__':
    main()
