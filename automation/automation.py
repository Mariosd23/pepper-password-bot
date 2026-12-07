"""Pepper 96.6 Password Bot — scheduled recording + transcription.

Records the Pepper 96.6 live stream in 60s ffmpeg chunks (auto-reconnect),
concatenates to one mp3, transcribes Greek audio with faster-whisper, extracts
the competition password (reusing the bot's transcribe.py logic), and appends
to pepper_passwords.md / pepper_passwords.jsonl in the pepper-bot folder.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys

# --- Configuration -----------------------------------------------------------
BOT_DIR = os.path.abspath(os.environ.get(
    "PEPPER_BOT_DIR",
    os.path.join(os.path.dirname(__file__), "..", "competition-bot", "pepper-bot"),
))
REC_DIR = os.path.join(BOT_DIR, "recordings")
FFMPEG = os.environ.get("FFMPEG_BIN", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE_BIN", "ffprobe")
STREAM_URL = os.environ.get("PEPPER_STREAM_URL", "https://pepper966.live24.gr/pepper9660")
CHUNK = 60

os.environ["HF_ENDPOINT"] = "https://huggingface.co"
os.environ["HF_HUB_DISABLE_XET"] = "1"
# Whisper small kept missing the fast top-of-the-hour announcement over music;
# medium handles Greek radio speech far better (still offline, CPU int8).
os.environ["WHISPER_MODEL"] = os.environ.get("WHISPER_MODEL", "medium")


def log(msg):
    line = f"[{datetime.datetime.now().astimezone().isoformat(timespec='seconds')}] {msg}"
    print(line, file=sys.stderr)
    with open(os.path.join(BOT_DIR, "bot.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def record(base, duration):
    """Record in 60s chunks with reconnects. Returns total recorded seconds."""
    os.makedirs(REC_DIR, exist_ok=True)
    recorded = 0
    i = 0
    max_chunks = (duration // CHUNK) * 3 + 5
    while recorded < duration and i <= max_chunks:
        i += 1
        remaining = duration - recorded
        length = min(remaining, CHUNK)
        chunk = f"{base}_chunk{i:03d}.mp3"
        subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
             "-t", str(length), "-i", STREAM_URL, "-c", "copy", chunk],
            stdin=subprocess.DEVNULL, timeout=length + 60,
        )
        if os.path.exists(chunk) and os.path.getsize(chunk) > 0:
            try:
                out = subprocess.run(
                    [FFPROBE, "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", chunk],
                    capture_output=True, text=True, timeout=30,
                )
                dur = int(float(out.stdout.strip() or 0))
            except Exception:
                dur = 0
            recorded += dur
        else:
            if os.path.exists(chunk):
                os.remove(chunk)
            i -= 1
            import time
            time.sleep(2)
    return recorded, i


def concat(base, n_chunks, out_path):
    chunks = [f"{base}_chunk{k:03d}.mp3" for k in range(1, n_chunks + 1)
              if os.path.exists(f"{base}_chunk{k:03d}.mp3")]
    if not chunks:
        return False
    if len(chunks) == 1:
        shutil.move(chunks[0], out_path)
        return True
    list_file = f"{base}_list.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(f"file '{c.replace(os.sep, '/')}'\n")
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", out_path],
        stdin=subprocess.DEVNULL, timeout=120,
    )
    for c in chunks:
        os.remove(c)
    os.remove(list_file)
    return os.path.exists(out_path) and os.path.getsize(out_path) > 0


def run(ctx):
    """Blueprint code-runner entrypoint."""
    run_input = (ctx or {}).get("input") or {}
    # Scheduled runs carry no input payload, so this fallback IS the effective
    # duration: 900s = record :55→:10 past (widened 2026-07-26 after an
    # announcement aired outside the old 600s window; the input-contract
    # default never reaches scheduled runs).
    duration = int(run_input.get("durationSeconds", 900))
    # Short runs are smoke tests: record/transcribe but don't pollute the logs
    # or the Google Form.
    test_mode = duration < 300

    now = datetime.datetime.now().astimezone()
    slot_hour = (now.hour + 1) % 24
    slot = f"{slot_hour:02d}:00"
    stamp = now.strftime("%Y%m%d_%H%M")
    base = os.path.join(REC_DIR, f"pepper_{stamp}_slot{slot_hour}")
    out_mp3 = base + ".mp3"

    log(f"Recording {duration}s for slot {slot} -> {out_mp3}")
    recorded, n_chunks = record(base, duration)

    if not concat(base, n_chunks, out_mp3):
        log("ERROR: recording failed/empty")
        return {
            "artifact": {
                "slot": slot, "status": "ERROR", "password": "",
                "recording": "", "recordedSeconds": recorded,
                "transcriptExcerpt": "recording failed/empty",
            }
        }

    log(f"Recorded ~{recorded}s. Transcribing...")

    # Reuse the bot's transcription/extraction logic (windowed so VAD can't drop
    # the fast top-of-the-hour announcement; strict-pattern-first extraction).
    sys.path.insert(0, BOT_DIR)
    import transcribe as tb

    try:
        text, nsegs = tb.transcribe_windows(out_mp3, tb.get_model())
    except Exception as e:
        text, nsegs = "", 0
        log(f"TRANSCRIBE_ERROR: {e}")
    word, status = tb.extract_password(text)

    # --- Suspicion fallback ---------------------------------------------------
    # If nothing was found, or the extraction patterns disagree about the word
    # (observed 2026-07-25 14:00: garbled first mention beat the clean formal
    # sentence), re-transcribe the whole recording with the bigger model and
    # re-extract. Only the bigger model's *confident* reading replaces the word
    # outright; unresolved conflicts are submitted but flagged needsReview.
    needs_review = False
    fallback_used = False
    candidates = tb.pattern_candidates(text)
    if not test_mode and tb.is_suspicious(text, word, status):
        fallback_used = True
        log(f"SUSPICIOUS initial read (status={status}, word={word!r}, candidates={candidates}) "
            f"— re-checking with {tb.FALLBACK_MODEL}")
        try:
            fb_text, fb_segs = tb.transcribe_windows(out_mp3, tb.get_fallback_model())
        except Exception as e:
            fb_text, fb_segs = "", 0
            log(f"FALLBACK_TRANSCRIBE_ERROR: {e}")
        fb_word, fb_status = tb.extract_password(fb_text)
        fb_candidates = tb.pattern_candidates(fb_text)
        log(f"FALLBACK read: status={fb_status}, word={fb_word!r}, candidates={fb_candidates}")

        if fb_status == "FOUND" and not tb.is_suspicious(fb_text, fb_word, fb_status):
            text, word, status, nsegs = fb_text, fb_word, fb_status, fb_segs
            log(f"FALLBACK accepted confidently: {word!r}")
        elif fb_status == "FOUND" and status != "FOUND":
            text, word, status, nsegs = fb_text, fb_word, fb_status, fb_segs
            needs_review = True
            log(f"FALLBACK found {word!r} where fast pass found nothing — accepting, needs review")
        elif fb_status == "FOUND" and fb_word.lower() != word.lower():
            # Conflict persists: trust the bigger model, but flag for review.
            text, word, status, nsegs = fb_text, fb_word, fb_status, fb_segs
            needs_review = True
            log(f"FALLBACK conflict — bigger model says {word!r}, needs review")
        else:
            needs_review = True
            log("FALLBACK could not resolve — keeping fast-pass result, needs review")

    # Append to the same logs the bash bot writes (skipped for smoke-test runs)
    rec = {
        "datetime": now.isoformat(timespec="seconds"),
        "slot": slot,
        "recording": os.path.basename(out_mp3),
        "status": status,
        "password": word,
        "transcript": text,
        "candidates": candidates,
        "fallbackUsed": fallback_used,
        "needsReview": needs_review,
    }
    if not test_mode:
        with open(os.path.join(BOT_DIR, "pepper_passwords.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

        md = os.path.join(BOT_DIR, "pepper_passwords.md")
        new = not os.path.exists(md)
        with open(md, "a", encoding="utf-8") as f:
            if new:
                f.write("# Pepper 96.6 — Pepper Password Log\n\n")
                f.write("| Date | Slot | Password | Status | Recording | Transcript |\n")
                f.write("|---|---|---|---|---|---|\n")
            short_t = (text[:180] + "…") if len(text) > 180 else text
            f.write(f"| {now.strftime('%Y-%m-%d')} | {slot} | **{word or '—'}** | {status} | "
                    f"{os.path.basename(out_mp3)} | {short_t.replace('|', '/')} |\n")

    log(f"STATUS={status} PASSWORD={word or '-'} SEGMENTS={nsegs} "
        f"FALLBACK={'yes' if fallback_used else 'no'} REVIEW={'yes' if needs_review else 'no'}")

    # Auto-submit the competition entry when a password was found.
    # submit.py dedupes: the same password is only sent once per day.
    submission = ""
    if not test_mode and status == "FOUND" and word:
        try:
            import submit as form_submit
            result = form_submit.submit(word)
            submission = ("skipped (already sent today)" if result.get("skipped")
                          else f"submitted (HTTP {result.get('http_status')})"
                          if result.get("ok") else "SUBMIT FAILED — check submissions.jsonl")
            log(f"FORM_SUBMIT: {submission}")
        except Exception as e:
            submission = f"SUBMIT ERROR: {e}"
            log(submission)

    # --- Today's aggregated state for the dashboard widget -------------------
    today_str = now.strftime("%Y-%m-%d")
    entries = []
    jsonl_path = os.path.join(BOT_DIR, "pepper_passwords.jsonl")
    if os.path.exists(jsonl_path):
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (r.get("datetime") or "").startswith(today_str):
                    entries.append({
                        "slot": r.get("slot", ""),
                        "status": r.get("status", ""),
                        "password": r.get("password", ""),
                        "time": (r.get("datetime") or "")[11:16],
                    })
    submissions_today = []
    sub_path = os.path.join(BOT_DIR, "submissions.jsonl")
    if os.path.exists(sub_path):
        with open(sub_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("date") == today_str and r.get("ok"):
                    submissions_today.append({
                        "password": r.get("password", ""),
                        "time": (r.get("datetime") or "")[11:16],
                        "entrant": r.get("entrant", "primary"),
                        "evidence": r.get("evidence", ""),
                    })
    found_today = sorted({e["password"] for e in entries
                          if e["status"] == "FOUND" and e["password"]})

    # The mp3 stays in the bot's recordings folder (see artifact.recording).
    return {
        "artifact": {
            "slot": slot,
            "status": status,
            "password": word,
            "recording": os.path.basename(out_mp3),
            "recordedSeconds": recorded,
            "transcriptExcerpt": text[:500],
            "submission": submission,
            "fallbackUsed": fallback_used,
            "needsReview": needs_review,
            "candidates": candidates,
            "today": {
                "date": today_str,
                "passwords": found_today,
                "submissions": submissions_today,
                "entries": entries,
            },
        }
    }
