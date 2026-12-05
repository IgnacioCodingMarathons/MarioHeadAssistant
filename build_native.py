import shutil
import subprocess
import sys
import os
from pathlib import Path


PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT / 'optilib'
BUILD_DIR = PROJECT / 'c-build'
SOURCE = ROOT / 'src' / 'c' / 'native_accel.c'
GO_SOURCE = ROOT / 'src' / 'go' / 'hypertext.go'
GO_PACKAGE = ROOT / 'src'
GO_EDITOR_SOURCE = ROOT / 'src' / 'go' / 'cmd' / 'mario_hypertext'
GO_EDITOR_TARGET = ROOT / 'mario_hypertext'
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
    go_compiler = shutil.which('go')
    if go_compiler is not None and GO_SOURCE.is_file():
        unified_output = BUILD_DIR / output.name
        try:
            subprocess.run([
                go_compiler, 'build', '-trimpath', '-buildmode=c-shared',
                '-ldflags=-s -w', '-o', str(unified_output), './go',
            ], check=True, cwd=str(GO_PACKAGE), env={
                **os.environ,
                'GOCACHE': str(BUILD_DIR / 'go-cache'),
            })
            if unified_output.is_file():
                shutil.copy2(unified_output, output)
                generated_header = unified_output.with_suffix('.h')
                if generated_header.is_file():
                    generated_header.unlink()
                print(f'{output} (C + Go unified library)')
                editor_build_dir = BUILD_DIR / 'mario_hypertext'
                editor_build_dir.mkdir(parents=True, exist_ok=True)
                editor_output = editor_build_dir / GO_EDITOR_TARGET.name
                try:
                    subprocess.run([
                        go_compiler, 'build', '-trimpath', '-ldflags=-s -w',
                        '-o', str(editor_output), './go/cmd/mario_hypertext',
                    ], check=True, cwd=str(GO_PACKAGE), env={
                        **os.environ,
                        'GOCACHE': str(BUILD_DIR / 'go-cache'),
                    })
                    if editor_output.is_file():
                        shutil.copy2(editor_output, GO_EDITOR_TARGET)
                        if os.name != 'nt':
                            GO_EDITOR_TARGET.chmod(0o755)
                        print(f'{GO_EDITOR_TARGET} (Go + MIQT Qt6 editor)')
                except (OSError, subprocess.CalledProcessError) as exc:
                    print(f'Go Qt6 editor unavailable: {exc}. Python editor fallback remains available.')
                return
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f'Go integration unavailable for {target}: {exc}. Using C library.')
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
