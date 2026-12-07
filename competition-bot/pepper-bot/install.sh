#!/usr/bin/env bash
# Install dependencies for the Pepper Password Bot (Debian/Ubuntu, macOS with brew)
set -e

if command -v apt-get >/dev/null; then
  sudo apt-get update -y
  sudo apt-get install -y ffmpeg python3 python3-pip
elif command -v brew >/dev/null; then
  brew install ffmpeg python@3.12
fi

pip3 install --user faster-whisper

# Pre-download the Whisper model (via mirror; remove HF_ENDPOINT if huggingface.co works for you)
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"
export HF_HUB_DISABLE_XET=1
python3 -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8'); print('model ready')"

echo "Install complete. Now run:  crontab -e   and paste the lines from crontab.txt"
