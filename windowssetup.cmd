@echo off
echo installing ffmpeg...
winget install Gyan.FFmpeg --version 6.1.1 --accept-package-agreements --accept-source-agreements
echo installing python dependencies...
pip install uv
REM dont worry the thing will autodownload
python -m uv venv --python 3.13t
python -m uv python pin 3.13t
python -m uv pip install -r requirements.txt
echo all done!