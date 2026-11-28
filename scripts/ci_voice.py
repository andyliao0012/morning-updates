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
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TTS = [sys.executable, os.path.join(ROOT, "scripts", "google_tts.py")]
failed = False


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
        run(TTS + [script, mp3])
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
        print(f"Published {show} {date}")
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

sys.exit(1 if failed else 0)
