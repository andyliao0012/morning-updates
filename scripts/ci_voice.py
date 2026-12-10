#!/usr/bin/env python3
"""Run by the GitHub "Voice episodes" workflow.

1. For each tech-unzip/pending/<date>.txt (script) + <date>.json (title, summary,
   link, optional type/suffix): voice it with Google Chirp 3 HD, publish it to the
   feed, and remove the pending files.
2. If samples/request.json exists ({"voices": [...], "text": "..."}): make one
   sample MP3 per voice in samples/, then remove the request.

Any error is written to a *.error.txt file next to the input so it shows up in the
repo (Google's error messages never contain the key).
"""
import datetime as dt
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TTS = [sys.executable, os.path.join(ROOT, "scripts", "google_tts.py")]
ELEVEN = [sys.executable, os.path.join(ROOT, "scripts", "eleven_tts.py")]
ELEVEN_VOICES = os.path.join(ROOT, "scripts", "eleven_voices.json")
failed = False


def eleven_today(date):
    """ElevenLabs only on the weekdays listed in eleven_voices.json ("days", default Mondays)."""
    if not os.path.exists(ELEVEN_VOICES):
        return False
    days = json.load(open(ELEVEN_VOICES)).get("days", ["Mon"])
    return dt.date.fromisoformat(date).strftime("%a") in days


def voice(show, script, mp3, date, force=False):
    """ElevenLabs for Tech Unzip on chosen days; Google Chirp 3 HD otherwise and as backup."""
    note = ""
    if show == "tech-unzip" and os.environ.get("ELEVENLABS_API_KEY") and (force or eleven_today(date)):
        r = subprocess.run(ELEVEN + [script, mp3], capture_output=True, text=True)
        if r.returncode == 0:
            return "elevenlabs", ""
        note = (r.stderr or r.stdout).strip().splitlines()[-1][:300] if (r.stderr or r.stdout).strip() else "unknown error"
        print(f"ElevenLabs failed, using Google: {note}", file=sys.stderr)
    run(TTS + [script, mp3])
    return "google", note


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-1500:])


def note_error(path, err):
    global failed
    failed = True
    open(path, "w").write(str(err) + "\n")
    print(f"ERROR ({path}): {err}", file=sys.stderr)


for meta_path in sorted(glob.glob(os.path.join(ROOT, "*", "pending", "*.json"))):
    show = os.path.basename(os.path.dirname(os.path.dirname(meta_path)))
    base = meta_path[:-5]
    date = os.path.basename(base)
    file_suffix = date[10:]  # "2026-11-28-2" -> date "2026-11-28", suffix "-2"
    date = date[:10]
    script = base + ".txt"
    err_path = base + ".error.txt"
    try:
        meta = json.load(open(meta_path, encoding="utf-8"))
        mp3 = f"/tmp/{show}-{date}.mp3"
        engine, note = voice(show, script, mp3, date, meta.get("elevenlabs", False))
        cmd = [sys.executable, os.path.join(ROOT, "scripts", "publish_episode.py"), "--show", show,
               "--date", date, "--title", meta["title"], "--summary", meta["summary"], "--mp3", mp3]
        if meta.get("link"):
            cmd += ["--link", meta["link"]]
        if meta.get("type"):
            cmd += ["--type", meta["type"]]
        suffix = meta.get("suffix") or file_suffix
        if suffix:
            cmd += [f"--suffix={suffix}"]
        run(cmd)
        for p in (meta_path, script, err_path):
            if os.path.exists(p):
                os.remove(p)
        with open(os.path.join(ROOT, show, "voicing-log.txt"), "a") as log:
            log.write(f"{date}{file_suffix}\t{engine}\t{note}\n")
        print(f"Published {show} {date} ({engine})")
    except Exception as e:  # keep going with other episodes
        note_error(err_path, e)

req = os.path.join(ROOT, "samples", "request.json")
if os.path.exists(req):
    err_path = os.path.join(ROOT, "samples", "error.txt")
    try:
        r = json.load(open(req, encoding="utf-8"))
        for v in r["voices"]:
            run(TTS + ["--say", r["text"], "--voice", v, os.path.join(ROOT, "samples", f"{v}.mp3")])
        os.remove(req)
        if os.path.exists(err_path):
            os.remove(err_path)
        print("Samples made")
    except Exception as e:
        note_error(err_path, e)

ereq = os.path.join(ROOT, "samples", "eleven-request.json")
if os.path.exists(ereq):
    err_path = os.path.join(ROOT, "samples", "error.txt")
    try:
        acct = subprocess.run(ELEVEN + ["--account"], capture_output=True, text=True)
        open(os.path.join(ROOT, "samples", "eleven-account.json"), "w").write(acct.stdout or acct.stderr)
        r = json.load(open(ereq, encoding="utf-8"))
        script = "/tmp/eleven-sample.txt"
        open(script, "w").write(r["script"])
        for ryan, heart in r["pairs"]:
            run(ELEVEN + [script, os.path.join(ROOT, "samples", f"eleven-{ryan}-{heart}.mp3"),
                          "--ryan", ryan, "--heart", heart])
        os.remove(ereq)
        if os.path.exists(err_path):
            os.remove(err_path)
        print("ElevenLabs samples made")
    except Exception as e:
        note_error(err_path, e)

sys.exit(1 if failed else 0)
