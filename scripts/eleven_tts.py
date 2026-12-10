#!/usr/bin/env python3
"""Voice a two-host script with ElevenLabs Text to Dialogue (Eleven v3).

Script format: one turn per line, starting "RYAN:" or "HEART:".
The key comes from the ELEVENLABS_API_KEY environment variable (a GitHub
Actions secret) and is only ever sent in a request header.

Usage:
    python3 scripts/eleven_tts.py script.txt out.mp3 [--ryan NAME_OR_ID --heart NAME_OR_ID]
    python3 scripts/eleven_tts.py --account          # print plan and credits left (JSON)
Exit code 3 = not enough credits left (caller can fall back to another voice).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

API = "https://api.elevenlabs.io"
VOICES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eleven_voices.json")
MAX_CHARS = 2000   # characters per dialogue request; long scripts are split into chunks
PAUSE = 0.35       # seconds of silence between chunks
# ElevenLabs' standard voices, used when the key can't list voices (no voices_read permission)
KNOWN = {"brian": "nPczCjzI2devNBz1zQrb", "sarah": "EXAVITQu4vr4xnSDCMaL", "chris": "iP95p4xoKVk53GoZ742B",
         "jessica": "cgSgspJ2msm6clMCkdW9", "eric": "cjVigY5qzO86Huf0OWal", "laura": "FGY2WhTYpPnrIDTdsKH5",
         "liam": "TX3LPaxmHKxFdv7VOQHJ", "alice": "Xb7hH8MSUJpSbSDYk0k2", "george": "JBFqnCBsd6RMkjVDRZzb"}


class NoPermission(Exception):
    pass


def key():
    k = os.environ.get("ELEVENLABS_API_KEY")
    if not k:
        raise SystemExit("ELEVENLABS_API_KEY is not set")
    return k


def call(path, body=None):
    req = urllib.request.Request(API + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"xi-api-key": key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:800]
        if "missing_permissions" in msg:
            raise NoPermission(msg)
        if "quota" in msg.lower():
            print(f"ElevenLabs credits ran out: {msg}", file=sys.stderr)
            sys.exit(3)
        raise SystemExit(f"ElevenLabs error {e.code}: {msg}")


def account():
    """Plan and credits left, or None if the key isn't allowed to read them."""
    try:
        s = json.loads(call("/v1/user/subscription"))
    except NoPermission:
        return None
    return {"tier": s.get("tier"), "used": s.get("character_count"), "limit": s.get("character_limit"),
            "left": (s.get("character_limit") or 0) - (s.get("character_count") or 0),
            "resets_unix": s.get("next_character_count_reset_unix")}


def resolve(names):
    """Turn voice names (e.g. "Brian") into voice IDs; IDs pass through unchanged."""
    out = {}
    lookup = None
    for n in names:
        if re.fullmatch(r"[A-Za-z0-9]{20}", n):
            out[n] = n
            continue
        if lookup is None:
            try:
                vs = json.loads(call("/v1/voices"))["voices"]
                lookup = {v["name"].split(" - ")[0].strip().lower(): v["voice_id"] for v in vs}
            except NoPermission:
                lookup = KNOWN
        vid = lookup.get(n.lower())
        if not vid:
            raise SystemExit(f"Voice not found in this ElevenLabs account: {n}")
        out[n] = vid
    return out


def parse(script):
    turns = []
    for line in open(script, encoding="utf-8"):
        m = re.match(r"\s*(RYAN|HEART)\s*:\s*(.+)", line)
        if m:
            turns.append((m.group(1), m.group(2).strip()))
    if not turns:
        raise SystemExit("No RYAN:/HEART: lines found")
    return turns


def chunk(turns):
    groups, cur, size = [], [], 0
    for who, text in turns:
        if cur and size + len(text) > MAX_CHARS:
            groups.append(cur)
            cur, size = [], 0
        cur.append((who, text))
        size += len(text)
    if cur:
        groups.append(cur)
    return groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("script", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--ryan")
    ap.add_argument("--heart")
    ap.add_argument("--account", action="store_true")
    a = ap.parse_args()

    if a.account:
        print(json.dumps(account() or {"note": "key has no user_read permission"}))
        return

    cfg = {}
    if os.path.exists(VOICES_FILE):
        cfg = json.load(open(VOICES_FILE))
    ryan, heart = a.ryan or cfg.get("RYAN"), a.heart or cfg.get("HEART")
    if not (ryan and heart):
        raise SystemExit("No ElevenLabs voices chosen (scripts/eleven_voices.json)")
    ids = resolve([ryan, heart])
    voice = {"RYAN": ids[ryan], "HEART": ids[heart]}

    turns = parse(a.script)
    need = sum(len(t) for _, t in turns)
    acct = account()
    if acct and acct["left"] < need:
        print(f"Not enough ElevenLabs credits: need about {need}, have {acct['left']}", file=sys.stderr)
        sys.exit(3)

    tmp = tempfile.mkdtemp()
    parts = []
    groups = chunk(turns)
    for i, g in enumerate(groups):
        audio = call("/v1/text-to-dialogue?output_format=mp3_44100_128",
                     {"inputs": [{"text": t, "voice_id": voice[w]} for w, t in g], "model_id": "eleven_v3"})
        mp3 = os.path.join(tmp, f"{i:03d}.mp3")
        open(mp3, "wb").write(audio)
        wav = os.path.join(tmp, f"{i:03d}.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-af", f"apad=pad_dur={PAUSE}",
                        "-ar", "44100", "-ac", "1", wav], check=True)
        parts.append(wav)
        print(f"chunk {i + 1}/{len(groups)}", file=sys.stderr)

    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-ac", "1", "-b:a", "96k", a.out], check=True)


if __name__ == "__main__":
    main()
