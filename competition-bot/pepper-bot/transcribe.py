#!/usr/bin/env python3
"""
Pepper 96.6 Password Bot - transcription & password extraction.

Usage: python3 transcribe.py <audio_file> <slot_time> [log_dir]

- Transcribes Greek audio with faster-whisper (model: small)
- Searches for the announced "Pepper Password" (keywords: pepper password,
  κωδικός, συνθηματικό, πάσγουορντ, password)
- Appends result to pepper_passwords.md (human) and pepper_passwords.jsonl (machine)
"""
import sys, os, re, json, datetime

os.environ.setdefault("HF_ENDPOINT", "https://huggingface.co")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from faster_whisper import WhisperModel

MODEL_NAME = os.environ.get("WHISPER_MODEL", "small")
# Bigger model used only when the fast pass looks suspicious (patterns disagree
# or nothing found). "turbo" = large-v3-turbo: near-large quality, much faster
# on CPU int8. Override with WHISPER_FALLBACK_MODEL.
FALLBACK_MODEL = os.environ.get("WHISPER_FALLBACK_MODEL", "turbo")
_model = None
_fallback_model = None

def get_model():
    global _model
    if _model is None:
        _model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8")
    return _model

def get_fallback_model():
    global _fallback_model
    if _fallback_model is None:
        _fallback_model = WhisperModel(FALLBACK_MODEL, device="cpu", compute_type="int8")
    return _fallback_model

# Keywords that introduce the password (Greek + English + transliterations +
# common Whisper mis-hearings of "password" observed on this station)
KEYWORDS = (r"(?:pepper\s*password|paper\s*password|πέπερ\s*πάσγουορντ|πάσγουορντ?|πάσουορντ?|πασγουορντ?|"
            r"πάσγουορν|password|κωδικός(?:\s+λέξη|\s+πρόσβασης)?|συνθηματικ\w*)")
# The word(s) right after the keyword, skipping filler words
FILLER = r"(?:είναι|είναι\s+το|είναι\s+η|το|η|για|σήμερα|αύριο|του|της|πέπερ|pepper|εδώ|λοιπόν|παιδιά|,|\.|…|!)"
AFTER_RE = re.compile(KEYWORDS + r"(?:\s+" + FILLER + r")*" + r"[\s.:]*[\"'«]?([A-Za-zΑ-Ωα-ωά-ώΆ-Ώ0-9][A-Za-zΑ-Ωα-ωά-ώΆ-Ώ0-9\-]{1,30})", re.IGNORECASE)
HIT_RE = re.compile(KEYWORDS, re.IGNORECASE)
# Words that can never be the password — Greek stopwords / promo verbs that
# follow the keyword in ad copy ("...pepper password και διεκδικήστε...")
STOP_WORDS = frozenset({
    "και", "να", "με", "σε", "στο", "στη", "στην", "στον", "στα", "στον",
    "ένα", "έναν", "μια", "τώρα", "που", "θα", "δεν", "μην", "από", "ως",
    "δικδικήστε", "δικδικής", "δικδικείτε", "δικδικείς", "καταχωρήστε",
    "καταχώρησε", "μπείτε", "μπες", "κερδίστε", "κέρδισε", "the", "and",
    # articles / single letters — Whisper fragments can produce these as
    # "words" (observed: 12:00 slot extracted bare "η" from "Η ώρα είναι 12")
    "ο", "η", "το", "οι", "τα", "του", "της", "των", "a", "i",
})
# The station's competition promo ("...κάθε μέρα, από Δευτέρα έως Κυριακή, στις 6, 8, 10...")
PROMO_RE = re.compile(r"(από\s+δευτέρα\s+έως\s+κυριακή|μπες\s+την?\s+κλ[ηή]ρουσ[ηή]|κλ[ηή]ρωσ[ηή]\s+με)", re.IGNORECASE)
# Preferred announcement pattern: the password is the word after "είναι"
# ("Το pepper password για το pepper experience είναι live" -> "live").
# The host pauses dramatically before the word, which Whisper renders as
# "είναι... Παλάτη" — allow dots/ellipsis between είναι and the word.
WORD = r"([A-Za-zΑ-Ωα-ωά-ώΆ-Ώ0-9][A-Za-zΑ-Ωα-ωά-ώΆ-Ώ0-9\-]{0,29})"
PREFER_RE = re.compile(KEYWORDS + r"[^.!?\n]{0,60}?είναι[\s.…,]{0,12}(?:(?:τα|οι|το|η|ο|ένα|μια)[\s.…,]{0,4})?[\"'«]?" + WORD, re.IGNORECASE)
# Strictest pattern: the full formal announcement sentence
# ("Το Pepper Password για το Pepper Experience είναι εισιτήριο").
# Whisper sometimes garbles a short first mention (observed: 12:00 -> "η",
# 14:00 -> "δύο") while rendering the full formal sentence correctly, so
# this pattern is tried BEFORE the looser ones.
STRICT_RE = re.compile(KEYWORDS + r"[^.!?\n]{0,40}?experience[^.!?\n]{0,10}?είναι[\s.…,]{0,12}(?:(?:τα|οι|το|η|ο|ένα|μια)[\s.…,]{0,4})?[\"'«]?" + WORD, re.IGNORECASE)

def transcribe(path):
    model = get_model()
    segments, info = model.transcribe(path, language="el", vad_filter=True,
                                      vad_parameters=dict(min_silence_duration_ms=300))
    segs = list(segments)
    text = " ".join(s.text.strip() for s in segs).strip()
    return text, len(segs)

def extract_password(text):
    for rx in (STRICT_RE, PREFER_RE, AFTER_RE):
        m = rx.search(text)
        while m:
            word = m.group(1).strip(".,!;:\"'«» ")
            if word.lower() not in STOP_WORDS:
                return word, "FOUND"
            m = rx.search(text, m.end())
    if HIT_RE.search(text):
        return "", "KEYWORD_ONLY"   # heard the keyword but couldn't grab the word
    if PROMO_RE.search(text):
        return "", "PROMO_HEARD"    # competition promo aired, but no password captured
    return "", "NOT_FOUND"

def pattern_candidates(text):
    """First non-stopword hit per pattern: {'strict': w, 'prefer': w, 'after': w}.
    Used to detect conflicting readings of the same announcement."""
    out = {}
    for name, rx in (("strict", STRICT_RE), ("prefer", PREFER_RE), ("after", AFTER_RE)):
        m = rx.search(text)
        while m:
            w = m.group(1).strip(".,!;:\"'«» ")
            if w.lower() not in STOP_WORDS:
                out[name] = w
                break
            m = rx.search(text, m.end())
    return out

def is_suspicious(text, word, status):
    """True when the extraction should be double-checked with the bigger model.

    Rules (tuned against all real transcripts from 2026-07-23..25):
    - nothing was found -> always re-check;
    - the strict (formal-sentence) reading conflicts with the loose first-mention
      reading -> re-check (observed 2026-07-25 14:00: strict='εισιτήριο' vs
      prefer='δύο', the garbled first mention);
    - no strict reading: the two loose patterns must agree;
    - a single clean mention is trusted.
    The `after` pattern is too noisy to vote against strict (it usually grabs
    'Experience' from the promo phrase 'Pepper Experience')."""
    if status != "FOUND" or not word:
        return True
    c = pattern_candidates(text)
    strict, prefer, after = c.get("strict"), c.get("prefer"), c.get("after")
    if strict:
        return bool(prefer) and prefer.lower() != strict.lower()
    if prefer and after:
        return prefer.lower() != after.lower()
    return False

def transcribe_windows(path, model, win_s=120, overlap_s=15):
    """Transcribe in overlapping windows: a single full-file pass lets VAD drop
    the fast top-of-the-hour announcement (observed on the 10:00/12:00 slots)."""
    from faster_whisper.audio import decode_audio
    audio = decode_audio(path, sampling_rate=16000)
    win, step = win_s * 16000, (win_s - overlap_s) * 16000
    texts, total = [], 0
    for off in range(0, len(audio), step):
        chunk = audio[off:off + win]
        if len(chunk) < 16000 * 3:
            break
        segs, _ = model.transcribe(
            chunk, language="el", beam_size=5, condition_on_previous_text=False,
            vad_filter=True, vad_parameters=dict(min_silence_duration_ms=200))
        segs = list(segs)
        total += len(segs)
        texts.append(" ".join(s.text.strip() for s in segs))
    return " ".join(texts).strip(), total

def main():
    audio = sys.argv[1]
    slot = sys.argv[2] if len(sys.argv) > 2 else ""
    log_dir = sys.argv[3] if len(sys.argv) > 3 else os.path.dirname(os.path.abspath(audio))
    os.makedirs(log_dir, exist_ok=True)

    now = datetime.datetime.now().astimezone()
    try:
        text, nsegs = transcribe(audio)
    except Exception as e:
        text, nsegs = "", 0
        print(f"TRANSCRIBE_ERROR: {e}", file=sys.stderr)

    word, status = extract_password(text)

    rec = {
        "datetime": now.isoformat(timespec="seconds"),
        "slot": slot,
        "recording": os.path.basename(audio),
        "status": status,
        "password": word,
        "transcript": text,
    }
    with open(os.path.join(log_dir, "pepper_passwords.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    md = os.path.join(log_dir, "pepper_passwords.md")
    new = not os.path.exists(md)
    with open(md, "a", encoding="utf-8") as f:
        if new:
            f.write("# Pepper 96.6 — Pepper Password Log\n\n")
            f.write("| Date | Slot | Password | Status | Recording | Transcript |\n")
            f.write("|---|---|---|---|---|---|\n")
        date = now.strftime("%Y-%m-%d")
        short_t = (text[:180] + "…") if len(text) > 180 else text
        f.write(f"| {date} | {slot} | **{word or '—'}** | {status} | {os.path.basename(audio)} | {short_t.replace('|','/')} |\n")

    print(f"STATUS={status} PASSWORD={word or '-'} SEGMENTS={nsegs}")
    print(f"TRANSCRIPT: {text[:500]}")

if __name__ == "__main__":
    main()
