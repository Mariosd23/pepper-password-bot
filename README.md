# Pepper Password Bot (Private Portfolio)

**Status:** local single-user prototype; not deployed as a hosted service. The original scheduled task was disabled after runtime dependency failures in November 2026. This repository is a sanitized source export for portfolio review, not an open-source release. No license is granted for reuse or redistribution.

## Purpose

Automates a repetitive radio-competition workflow:

1. Record a Greek live radio stream around scheduled announcements with FFmpeg.
2. Transcribe the audio locally with `faster-whisper`.
3. Extract the announced password using Greek/English rule-based NLP.
4. Escalate uncertain reads from the medium model to Whisper large-v3-turbo.
5. Submit a Google Form entry with per-day deduplication and response-confirmation checks.
6. Append audit records and show current state in a local web dashboard.

## Architecture

```text
Cron / Kimi Blueprint schedule
        |
        v
FFmpeg chunk recorder + reconnects
        |
        v
16 kHz PCM -> overlapping Whisper windows (120 s / 15 s overlap)
        |
        v
Strict -> preferred -> fallback extraction regexes
        |
        +-- clean read ----------------------+
        |                                   |
        +-- missing/conflicting read        |
               |                            |
               v                            v
      large-v3-turbo verification      JSONL + Markdown audit log
               |                            |
               +------------+---------------+
                            v
              Google Forms HTTP submission
                            |
                            v
                Zero-dependency Node dashboard
```

## Source layout

- `automation/automation.py` — scheduled orchestration, chunked recording, model escalation, form submission, artifact aggregation.
- `competition-bot/pepper-bot/transcribe.py` — local Whisper inference, windowed transcription, extraction rules, suspicion detection.
- `competition-bot/pepper-bot/submit.py` — Google Forms payload, deduplication, confirmation-phrase verification, JSONL submission log.
- `competition-bot/pepper-bot/pepper_bot.sh` — alternative shell-based recording entrypoint.
- `pepper-dashboard/server.js` — zero-dependency local HTTP/JSON server.
- `pepper-dashboard/index.html` — responsive dashboard with slot status and submission state.
- `install.sh`, `crontab.txt` — original installation and scheduling examples.

The shell scripts and some configuration defaults predate the later `automation.py` orchestrator. Local paths, form identifiers, entrant configuration, and runtime directories must be configured before reuse.

## Stack

Python 3, faster-whisper 1.2.1 (CTranslate2), FFmpeg/ffprobe, JavaScript (Node.js, no npm dependencies), HTML/CSS, Google Forms HTTP endpoint, Hugging Face model downloads, cron and Kimi Blueprint scheduled execution.

No database, Docker image, cloud deployment, CI/CD, LLM provider, agent framework, MCP integration, RAG, embeddings, or vector store is used.

## Evidence from the original local logs

Through 2026-08-14, the logs contain **156 capture records across 23 dates**: 149 `FOUND`, 1 `KEYWORD_ONLY`, and 6 `NOT_FOUND`. There are **174 submission rows marked `ok` and 2 marked failed**. These are local audit-trail counts, not independently verified competition wins or proof that the station accepted entries. Early `ok` checks were weaker than the later confirmation-phrase validation.

Recordings, transcripts, submission logs, entrant details, and response dumps are intentionally excluded from this export.

## Implemented safeguards

- Reconnecting 60-second recording chunks and empty-recording errors.
- Overlapping transcription windows to reduce VAD announcement loss.
- Extraction stopwords and pattern disagreement detection.
- Larger-model fallback and `needsReview` flags.
- Same-password/same-day submission deduplication.
- Confirmation-phrase checks rather than trusting HTTP 200 alone.
- Loopback-only dashboard binding by default.

## Known limitations

- No persisted automated test suite or CI; regression checks were run interactively during development.
- No authentication on the local dashboard, though it defaults to `127.0.0.1`.
- No database, queue, retry ledger, metrics service, or distributed scaling.
- Extraction can still be confidently wrong when all patterns agree on a mishearing.
- Replayed radio announcements can cause stale/repeated entries.
- The original runtime later failed with `ModuleNotFoundError: faster_whisper`; dependency isolation must be fixed before reactivation.

## Dashboard

The dashboard is a local viewer, not a hosted demo:

```bash
cd pepper-dashboard
node server.js --port 2525
# open http://127.0.0.1:2525/
```

## Portable runtime configuration

The orchestration uses these optional environment variables:

- `PEPPER_BOT_DIR` — data directory; defaults to `competition-bot/pepper-bot` in this repository
- `FFMPEG_BIN` / `FFPROBE_BIN` — executable names or paths, defaulting to `ffmpeg` and `ffprobe` on `PATH`
- `PEPPER_STREAM_URL` — stream source
- `WHISPER_MODEL` — local Whisper model, default `medium`

Entrant details and the Google Form identifier must be supplied locally. They are not included in this repository. The current prototype remains disabled until the pinned `faster-whisper==1.2.1` dependency is installed and the runtime is revalidated.
