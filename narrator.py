"""Calm Nature-Documentary Narrator Engine (ElevenLabs connector + offline fallback).
Priority:
  1. ElevenLabs API (ELEVENLABS_API_KEY env var or app/paper-video/.env, or Sprites connector ELEVENLABS_BASE_URL)
     Default voice: George (JBFqnCBsd6RMkjVDRZzb) — calm British documentary delivery.
  2. edge-tts (if installed: en-GB-RyanNeural — calm British documentary voice, free)
  3. Graceful silent fallback (subtitles still burned cleanly so pipeline never breaks!)
"""
import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_VOICE_ID = "pFZP5JQG7iQjIQuC4Bku"  # ElevenLabs Lily (Velvety British Eerie Narrator)


def load_env_key(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip().strip('"').strip("'")
    return ""


def _synth_elevenlabs_chunk(
    text: str,
    out_mp3: Path,
    api_key: str,
    voice_id: str = DEFAULT_VOICE_ID,
    speed: float = 0.85,
    stability: float = 0.42,
    style: float = 0.30,
) -> bool:
    base = load_env_key("ELEVENLABS_BASE_URL") or "https://api.elevenlabs.io"
    url = f"{base.rstrip('/')}/v1/text-to-speech/{voice_id}"
    payload = json.dumps({
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": stability,
            "similarity_boost": 0.80,
            "style": style,
            "use_speaker_boost": True,
            "speed": speed,
        },
    }).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    if api_key:
        headers["xi-api-key"] = api_key
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            out_mp3.write_bytes(resp.read())
        return out_mp3.exists() and out_mp3.stat().st_size > 1500
    except Exception as e:
        print(f"[tts/elevenlabs] error: {e}")
        return False


def synth_elevenlabs(
    text: str,
    out_mp3: Path,
    api_key: str,
    voice_id: str = DEFAULT_VOICE_ID,
    speed: float = 0.85,
    stability: float = 0.42,
    style: float = 0.30,
) -> bool:
    """Synthesize a line with real physical silence halts via [halt] (0.55s) or [0.9s] markers."""
    tokens = re.split(r"(\[halt\]|\[\d+(?:\.\d+)?s\])", text)
    parts = [t.strip() for t in tokens if t and t.strip()]
    if len(parts) <= 1:
        return _synth_elevenlabs_chunk(text.strip(), out_mp3, api_key, voice_id, speed=speed, stability=stability, style=style)

    # Synthesize each spoken phrase separately & stitch with exact digital silence pauses
    tmp_files: list[Path] = []
    inputs: list[str] = []
    filters: list[str] = []
    concat_labels: list[str] = []
    idx = 0
    for i, part in enumerate(parts):
        m = re.fullmatch(r"\[(\d+(?:\.\d+)?)s\]", part)
        if part == "[halt]" or m:
            pause_s = 0.55 if part == "[halt]" else float(m.group(1))
            inputs.extend(["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={pause_s:.2f}"])
            filters.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo[p{idx}]")
            concat_labels.append(f"[p{idx}]")
            idx += 1
        else:
            chunk = out_mp3.with_name(f"{out_mp3.stem}_c{i}.mp3")
            if not _synth_elevenlabs_chunk(part, chunk, api_key, voice_id, speed=speed, stability=stability, style=style):
                return False
            tmp_files.append(chunk)
            inputs.extend(["-i", str(chunk)])
            # Trim ONLY leading/trailing dead air (-50dB) so internal speech is untouched and pauses are exact
            filters.append(
                f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                f"silenceremove=start_periods=1:start_threshold=-50dB,"
                f"areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse[p{idx}]"
            )
            concat_labels.append(f"[p{idx}]")
            idx += 1

    fc = ";".join(filters) + f";{''.join(concat_labels)}concat=n={idx}:v=0:a=1[out]"
    subprocess.run(
        ["ffmpeg", "-y", *inputs, "-filter_complex", fc, "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "128k", str(out_mp3)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for f in tmp_files:
        f.unlink(missing_ok=True)
    return out_mp3.exists() and out_mp3.stat().st_size > 1500


def synth_windows_sapi(text: str, out_wav: Path) -> bool:
    """Offline fallback using built-in Windows SpeechSynthesizer (only on Windows)."""
    if os.name != "nt":
        return False
    safe = text.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = -1; "
        f"$s.SetOutputToWaveFile('{str(out_wav)}'); "
        f"$s.Speak('{safe}'); "
        "$s.Dispose();"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=20)
        return out_wav.exists() and out_wav.stat().st_size > 2000
    except Exception as e:
        print(f"[tts/sapi] unavailable: {e}")
        return False


def synthesize_line(
    text: str,
    out_dir: Path,
    slug: str,
    allow_offline_sapi: bool = False,
    speed: float = 0.85,
    stability: float = 0.42,
    style: float = 0.30,
) -> Path | None:
    """Synthesize a narrator line; returns audio path or None if running silent mode."""
    out_dir.mkdir(parents=True, exist_ok=True)
    api_key = load_env_key("ELEVENLABS_API_KEY")
    base_url = load_env_key("ELEVENLABS_BASE_URL")
    voice_id = load_env_key("ELEVENLABS_VOICE_ID") or DEFAULT_VOICE_ID

    if api_key or base_url:
        sig = hashlib.sha1(f"{voice_id}:{speed:.2f}:{stability:.2f}:{style:.2f}:{text}".encode("utf-8")).hexdigest()[:10]
        mp3 = out_dir / f"{slug}_{sig}_el.mp3"
        if mp3.exists() and mp3.stat().st_size > 1500:
            return mp3
        if synth_elevenlabs(text, mp3, api_key, voice_id, speed=speed, stability=stability, style=style):
            print(f"[tts] ElevenLabs -> {mp3.name}")
            return mp3

    if allow_offline_sapi:
        wav = out_dir / f"{slug}_sapi.wav"
        if synth_windows_sapi(text, wav):
            print(f"[tts] Windows SAPI fallback -> {wav.name}")
            return wav

    return None
