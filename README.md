# MarioAssistant

MarioAssistant supports Windows 11, macOS, and Linux with Python 3.11 or newer.

## Install

From the project folder, run:

```text
python install.py
```

On Windows, double-click `windowssetup.cmd` or run:

```text
py -3 install.py
```

The installer creates `.venv`, installs the dependencies, and installs a Python-managed FFmpeg package. A system FFmpeg installation is not required. Start the application with the Python executable inside `.venv` shown by the installer.

The application assets stay beside the source code. User data, settings, logs, and caches are stored in the operating system's application directories.
