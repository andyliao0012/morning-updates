#!/usr/bin/env python3
"""Voice a two-host script with Google Cloud Text-to-Speech (Chirp 3 HD voices).

Script format: one turn per line, starting "RYAN:" or "HEART:".
The API key is read from the GOOGLE_TTS_API_KEY environment variable
(a GitHub Actions secret). It is sent in a header, never in a URL, so it
can't end up in logs.

Usage:
    python3 scripts/google_tts.py script.txt out.mp3
    python3 scripts/google_tts.py --say "Hello there" --voice Charon out.mp3
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

API = "https://texttospeech.googleapis.com/v1/text:synthesize"
VOICES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices.json")
DEFAULT_VOICES = {"RYAN": "Charon", "HEART": "Aoede"}
RATE = 24000
PAUSE = 0.45          # seconds between turns
MAX_BYTES = 4000      # Google allows 5,000 bytes per request; stay under it


def voices():
    try:
        return {**DEFAULT_VOICES, **json.load(open(VOICES_FILE))}
    except FileNotFoundError:
        return dict(DEFAULT_VOICES)


def chunks(text):
    """Split long text on sentence ends so each request stays under the limit."""
    if len(text.encode()) <= MAX_BYTES:
        return [text]
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if cur and len((cur + " " + sent).encode()) > MAX_BYTES:
            out.append(cur)
            cur = sent
        else:
            cur = (cur + " " + sent).strip()
    if cur:
        out.append(cur)
    return out


def synth(text, voice, key):
    body = {
        "input": {"text": text},
        "voice": {"languageCode": "en-US", "name": f"en-US-Chirp3-HD-{voice}"},
        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": RATE},
    }
    req = urllib.request.Request(API, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Goog-Api-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            audio = base64.b64decode(json.load(r)["audioContent"])
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Google TTS error {e.code}: {e.read().decode(errors='replace')[:800]}")
    return audio[44:]  # drop the WAV header, keep raw 16-bit PCM


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("script", nargs="?")
    ap.add_argument("out")
    ap.add_argument("--say")
    ap.add_argument("--voice")
    a = ap.parse_args()
    key = os.environ.get("GOOGLE_TTS_API_KEY")
    if not key:
        raise SystemExit("GOOGLE_TTS_API_KEY is not set")

    if a.say:
        turns = [(a.voice or "Charon", a.say)]
    else:
        v = voices()
        turns = []
        for line in open(a.script, encoding="utf-8"):
            m = re.match(r"\s*(RYAN|HEART)\s*:\s*(.+)", line)
            if m:
                turns.append((v[m.group(1)], m.group(2).strip()))
        if not turns:
            raise SystemExit("No RYAN:/HEART: lines found")

    silence = b"\x00\x00" * int(RATE * PAUSE)
    pcm = bytearray()
    for i, (voice, text) in enumerate(turns):
        for part in chunks(text):
            pcm += synth(part, voice, key)
        pcm += silence
        print(f"turn {i + 1}/{len(turns)}", file=sys.stderr)

    with tempfile.NamedTemporaryFile(suffix=".pcm", delete=False) as f:
        f.write(pcm)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1",
                    "-i", f.name, "-ac", "1", "-b:a", "64k", a.out], check=True)
    os.unlink(f.name)


if __name__ == "__main__":
    main()
