#!/usr/bin/env bash
# Pepper 96.6 Password Bot — record the live stream, transcribe, log the password.
# Run by cron 5 minutes before each announcement (05:55, 07:55, ... 17:55).
set -u

BOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REC_DIR="$BOT_DIR/recordings"
# Git Bash on Windows: native ffmpeg/ffprobe need Windows-style paths
if command -v cygpath >/dev/null 2>&1; then
  WIN() { cygpath -w "$1"; }
else
  WIN() { printf '%s' "$1"; }
fi
STREAM_URL="${PEPPER_STREAM_URL:-https://pepper966.live24.gr/pepper9660}"
DURATION="${PEPPER_DURATION:-600}"          # seconds (default 10 min => +/-5 min around the hour)
CHUNK=60                                     # record in 60s chunks, reconnect between chunks
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"
export HF_HUB_DISABLE_XET="${HF_HUB_DISABLE_XET:-1}"

mkdir -p "$REC_DIR"

NOW="$(date +%Y%m%d_%H%M)"
HOUR="$(date +%H)"
# Slot label = the upcoming announcement hour (cron fires at HH:55)
SLOT_HOUR=$((10#$HOUR + 1)); [ "$SLOT_HOUR" -eq 24 ] && SLOT_HOUR=0
SLOT="$(printf '%02d:00' "$SLOT_HOUR")"

BASE="$REC_DIR/pepper_${NOW}_slot${SLOT_HOUR}"
OUT="${BASE}.mp3"
LOG="$BOT_DIR/bot.log"

echo "[$(date -Is)] Recording $DURATION s for slot $SLOT -> $OUT" | tee -a "$LOG"

# --- Chunked recording with reconnects -------------------------------------
recorded=0
i=0
rm -f "${BASE}"_chunk*.mp3
while [ "$recorded" -lt "$DURATION" ]; do
  i=$((i+1))
  remaining=$((DURATION - recorded))
  len=$(( remaining < CHUNK ? remaining : CHUNK ))
  chunk=$(printf '%s_chunk%03d.mp3' "$BASE" "$i")
  ffmpeg -hide_banner -loglevel error -y -t "$len" -i "$STREAM_URL" -c copy "$(WIN "$chunk")" </dev/null
  if [ -s "$chunk" ]; then
    dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$(WIN "$chunk")" 2>/dev/null | cut -d. -f1)
    dur=${dur:-0}
    recorded=$((recorded + dur))
  else
    rm -f "$chunk"; i=$((i-1))
    sleep 2   # stream hiccup — wait and reconnect
  fi
  # safety: never loop more than 3x the expected chunks
  [ "$i" -gt $(( (DURATION / CHUNK) * 3 + 5 )) ] && break
done

# Concat chunks
if [ "$i" -eq 1 ] && [ -f "${BASE}_chunk001.mp3" ]; then
  mv "${BASE}_chunk001.mp3" "$OUT"
else
  : > "${BASE}_list.txt"
  for c in "${BASE}"_chunk*.mp3; do [ -f "$c" ] && echo "file '$(WIN "$c" | sed "s/\\\\/\\//g")'" >> "${BASE}_list.txt"; done
  ffmpeg -hide_banner -loglevel error -y -f concat -safe 0 -i "$(WIN "${BASE}_list.txt")" -c copy "$(WIN "$OUT")" </dev/null
  rm -f "${BASE}"_chunk*.mp3 "${BASE}_list.txt"
fi

if [ ! -s "$OUT" ]; then
  echo "[$(date -Is)] ERROR: recording failed/empty" | tee -a "$LOG"
  exit 1
fi

echo "[$(date -Is)] Recorded ~${recorded}s. Transcribing..." | tee -a "$LOG"
python3 "$(WIN "$BOT_DIR/transcribe.py")" "$(WIN "$OUT")" "$SLOT" "$(WIN "$BOT_DIR")" 2>&1 | tee -a "$LOG"

# Keep only the last 30 days of recordings (comment out to keep everything)
find "$REC_DIR" -name 'pepper_*.mp3' -mtime +30 -delete 2>/dev/null

echo "[$(date -Is)] Done." | tee -a "$LOG"
