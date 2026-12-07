#!/usr/bin/env python3
"""Pepper 96.6 competition — Google Form auto-submit (multi-entrant).

Usage:
  python3 submit.py <password>            submit for ALL entrants (deduped)
  python3 submit.py <password> <entrant>  submit for one entrant (key or email)

Logs every submission to submissions.jsonl and refuses to send the same
password twice on the same day for the same entrant.
"""
import datetime
import json
import os
import sys
import urllib.parse
import urllib.request

FORM_ID = "YOUR_GOOGLE_FORM_ID"
FORM_RESPONSE_URL = f"https://docs.google.com/forms/d/e/{FORM_ID}/formResponse"
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(BOT_DIR, "submissions.jsonl")

GDPR_OPTION = ("Έχω διαβάσει τους όρους του διαγωνισμού και συμφωνώ στην "
               "επεξεργασία των ανωτέρω δεδομένων με σκοπό τη συμμετοχή μου "
               "σε δραστηριότητες του σταθμού.")
# Newsletter checkbox (entry.960603991) intentionally left unchecked.

ENTRANTS = {
    "primary": {
        "email": "your.email@example.com",
        "surname": "YourSurname",
        "first_name": "YourName",
        "gender": "ΆΝΔΡΑΣ",
        "area": "YourCity",
        "age": "00",
        "phone": "0000000000",
    },
}


def _load_log():
    if not os.path.exists(LOG):
        return []
    out = []
    with open(LOG, encoding="utf-8") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def already_submitted(password, today, email):
    return any(
        r.get("password", "").strip().lower() == password.strip().lower()
        and r.get("date") == today and r.get("ok")
        and r.get("email", "your.email@example.com") == email  # legacy rows = primary
        for r in _load_log()
    )


def submit_one(password, key, today):
    e = ENTRANTS[key]
    if already_submitted(password, today, e["email"]):
        msg = f"SKIP: '{password}' already submitted today for {key}"
        print(msg)
        return {"ok": True, "skipped": True, "message": msg, "entrant": key}

    payload = {
        "entry.841675655": password,          # Pepper Password
        "entry.198595850": e["surname"],      # ΕΠΩΝΥΜΟ
        "entry.929692069": e["first_name"],   # ΟΝΟΜΑ
        "entry.414434973": e["gender"],       # ΦΥΛΟ
        "entry.1725649477": e["area"],        # ΠΕΡΙΟΧΗ
        "entry.753710996": e["age"],          # ΗΛΙΚΙΑ
        "entry.208513548": e["phone"],        # ΤΗΛΕΦΩΝΟ
        "entry.1168991438": GDPR_OPTION,      # GDPR consent checkbox
        "emailAddress": e["email"],           # built-in email field
        "fvv": "1",
        "pageHistory": "0",
    }
    data = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(
        FORM_RESPONSE_URL, data=data,
        headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            code = resp.status
    except Exception as ex:
        code, body = 0, str(ex)

    # Strict confirmation: only an exact "response recorded" phrase counts —
    # a bare 200 or the string "formResponse" can appear on error pages too.
    # Verified against the real confirmation page on 2026-07-25 (probe_response.html):
    # the form serves the Greek wording «Η απάντησή σας καταγράφηκε.»
    CONFIRM_PHRASES = ("Η απάντησή σας καταγράφηκε",
                       "Η απάντησή σας καταχωρήθηκε",
                       "Your response has been recorded",
                       "response has been recorded")
    matched = next((p for p in CONFIRM_PHRASES if p in body), None)
    ok = code == 200 and matched is not None
    # Keep a short evidence snippet around the match (or the page title on failure)
    evidence = ""
    if matched:
        i = body.find(matched)
        evidence = body[max(0, i - 60):i + len(matched) + 40].replace("\n", " ").strip()
    else:
        import re as _re
        t = _re.search(r"<title>(.*?)</title>", body, _re.DOTALL | _re.IGNORECASE)
        evidence = (t.group(1).strip() if t else body[:160]).strip()
    rec = {
        "datetime": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "date": today,
        "password": password,
        "entrant": key,
        "email": e["email"],
        "http_status": code,
        "ok": ok,
        "evidence": evidence[:300],
    }
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"HTTP {code} | {'SUBMITTED' if ok else 'UNCERTAIN — check manually'} | {key} | password={password!r}")
    return {"ok": ok, "skipped": False, "http_status": code, "entrant": key}


def submit(password, entrant=None):
    """Submit for one named entrant, or all entrants when entrant is None."""
    today = datetime.date.today().isoformat()
    keys = [entrant] if entrant else list(ENTRANTS)
    results = [submit_one(password, k, today) for k in keys]
    ok = all(r["ok"] for r in results)
    skipped = all(r.get("skipped") for r in results)
    return {"ok": ok, "skipped": skipped, "results": results,
            "http_status": results[0].get("http_status") if len(results) == 1 else None}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python3 submit.py <password> [entrant]")
        sys.exit(1)
    result = submit(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    sys.exit(0 if result["ok"] else 2)
