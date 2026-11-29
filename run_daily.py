"""Autonomous Daily Wake-Up Agent Runner (Fly.io Sprite entrypoint).
Runs every morning:
  1. Builds today's personalized script (from app/src/write-script.js if configured, else live-templated from today's date/meeting/snoozes)
  2. Assembles today's fresh 16:9 + 9:16 paper wake-up film with ElevenLabs narration + real CC0 audio
  3. Logs run metadata to out/daily_log.jsonl
  4. Prepares (or sends with --send) today's daily wake-up email via Sprites connector
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from narrator import load_env_key
from send_email import send_daily_email

ROOT = Path(__file__).resolve().parent
VENTURE = ROOT.parent.parent
OUT_DIR = ROOT / "out"


def ollama_riff_final_line(hero: str, snoozes: int, meeting: str, meeting_time: str, weekday: str) -> str | None:
    """Optionally call Fly Sprites Ollama Connector to riff a deadpan Nat Geo Wild closing wake-up line."""
    base = load_env_key("OLLAMA_BASE_URL")
    key = load_env_key("OLLAMA_API_KEY")
    if not base and not key:
        return None
    url = f"{(base or 'https://ollama.com').rstrip('/')}/v1/chat/completions"
    model = load_env_key("OLLAMA_MODEL") or "gpt-oss:120b"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    prompt = (
        f"Write ONE blunt, deadpan 1-sentence wake-up call (max 16 words) ending a David Attenborough wildlife "
        f"parody film about {hero} snoozing {snoozes} times on {weekday} before {meeting} at {meeting_time}. "
        f"End with 'Get your ass up, {hero}.' Return ONLY the single sentence, no quotes."
    )
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 50,
        "temperature": 0.7,
        "stream": False,
    }
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        line = (out.get("choices") or [{}])[0].get("message", {}).get("content", "").strip().strip('"').strip("'")
        if line and len(line) <= 130:
            print(f"[ollama] generated closing line -> {line}")
            return line
    except Exception as e:
        print(f"[ollama] skipped ({e})")
    return None


def build_today_script(hero: str, snoozes: int, meeting: str, meeting_time: str, out_json: Path) -> Path:
    base_path = VENTURE / "app" / "data" / "sample-script.json"
    data = json.loads(base_path.read_text(encoding="utf-8")) if base_path.exists() else {"scenes": []}
    today = dt.datetime.now()
    weekday = today.strftime("%A")
    snooze_word = {1: "One snooze", 2: "Two snoozes", 3: "Three snoozes", 4: "Four snoozes", 5: "Five snoozes"}.get(
        snoozes, f"{snoozes} snoozes"
    )
    data["title"] = f"{hero}'s Perfect {weekday}, Allegedly"
    data["hero"] = hero
    riff = ollama_riff_final_line(hero, snoozes, meeting, meeting_time, weekday)
    data["final_line"] = riff or f"{snooze_word}. {meeting} is at {meeting_time}. Get your ass up, {hero}."
    for sc in data.get("scenes", []):
        if sc.get("kind") == "message":
            sc["card"] = data["final_line"]
        elif sc.get("kind") == "arrive" and sc.get("vo"):
            sc["vo"] = f"She arrives at {meeting.lower()}, early. Tickets, updated."
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return out_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hero", type=str, default=os.environ.get("HERO_NAME", "Maya"))
    ap.add_argument("--snoozes", type=int, default=int(os.environ.get("SNOOZE_COUNT", "4")))
    ap.add_argument("--meeting", type=str, default=os.environ.get("FIRST_MEETING", "Standup"))
    ap.add_argument("--meeting-time", type=str, default=os.environ.get("FIRST_MEETING_TIME", "9:00"))
    ap.add_argument("--wake-time", type=str, default=os.environ.get("ACTUAL_WAKE_TIME", "08:47 AM"))
    ap.add_argument("--edition", type=str, default=os.environ.get("FILM_EDITION", "full"))
    ap.add_argument("--clips-dir", type=str, default="")
    ap.add_argument("--plates-dir", type=str, default="")
    ap.add_argument("--out-name", type=str, default="maya_wakeup")
    ap.add_argument("--only-available", action="store_true")
    ap.add_argument("--no-vertical", action="store_true")
    ap.add_argument("--send-email", action="store_true")
    ap.add_argument("--to", type=str, default=os.environ.get("WAKEUP_EMAIL_TO", "maya@example.com"))
    ap.add_argument("--url", type=str, default=os.environ.get("SPRITE_PUBLIC_URL", "https://paper-wakeup-bzink.sprites.app/"))
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    date_label = dt.datetime.now().strftime("%A · %B %d")
    today_script = build_today_script(args.hero, args.snoozes, args.meeting, args.meeting_time, OUT_DIR / "today_script.json")

    cmd = [
        sys.executable, str(ROOT / "assemble_film.py"),
        "--script", str(today_script),
        "--date", date_label,
        "--snoozes", str(args.snoozes),
        "--wake-time", args.wake_time,
        "--edition", args.edition,
        "--out-name", args.out_name,
    ]
    if args.clips_dir:
        cmd.extend(["--clips-dir", args.clips_dir])
    if args.plates_dir:
        cmd.extend(["--plates-dir", args.plates_dir])
    if args.only_available:
        cmd.append("--only-available")
    if args.no_vertical:
        cmd.append("--no-vertical")
    subprocess.run(cmd, check=True)

    manifest_path = OUT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    email_res = send_daily_email(manifest, args.to, args.url, live_send=args.send_email)

    log_entry = {
        "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
        "date": date_label,
        "title": manifest["title"],
        "duration_s": manifest["duration_s"],
        "final_line": manifest["final_line"],
        "email": email_res,
    }
    with (OUT_DIR / "daily_log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(log_entry) + "\n")
    print(f"[daily] Completed autonomous run -> {manifest['video_16x9']} ({manifest['duration_s']}s)")


if __name__ == "__main__":
    main()
