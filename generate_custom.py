"""Bring-Your-Own-Key (BYOK) Custom Paper-Craft Animation Generator.
Lets any user plug in their own Google Gemini/Veo API key (GEMINI_API_KEY) or fal.ai key (FAL_KEY)
— or use a Fly.io Sprites Connector — to generate brand-new hand-painted faceted-paper keyframe plates
and animate them into a custom stop-motion wake-up film cached persistently on their Sprite.

Security: Keys passed via env or request are NEVER written to disk or printed to logs.
"""
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CUSTOM_PLATES = ROOT / "plates" / "custom"
CUSTOM_CLIPS = ROOT / "clips"

STYLE_BIBLE = (
    "16:9 widescreen physical tabletop stop-motion diorama photography in the style of Father's Letters. "
    "Faceted hand-cut painted cardstock character, hand-painted matte gouache on heavy crumpled watercolor paper walls, "
    "tactile visible paper fiber and folded cardstock edges, warm chiaroscuro cinema lighting, shallow depth of field, "
    "zero text, zero watermarks, zero glossy 3D CGI plastic sheen."
)

DEFAULT_BEATS = [
    ("S02", "waking up peacefully in bed under a thick quilted blanket beside a glowing brass bedside lamp as warm dawn light rises across the crumpled paper wall",
     "Static locked-off camera on the quiet paper bedroom. Warm morning sunlight slowly rises across the textured wall as the paper figure gently opens their eyes, lifts a hand to pull back the quilted blanket, and sits upright in bed. Calm physical stop-motion movement matching the exact handmade paper style of the image."),
    ("S03", "jogging gracefully along a misty sunlit paper birch forest trail with autumn paper leaves drifting down",
     "Smooth side-tracking camera following the paper figure jogging steadily from left to right along the dirt paper path through sunlit birch trees as autumn leaves drift slowly down. Calm physical stop-motion movement matching the exact handmade paper style of the image."),
    ("S05", "pouring dark coffee from a matte black gooseneck kettle into a terracotta ceramic mug on a sunlit wooden kitchen table beside toasted bread",
     "Static locked-off camera in the sunlit paper kitchen. The paper figure gently tilts the gooseneck kettle to pour coffee smoothly into the mug as soft wisps of paper steam drift upward, then sets the kettle down calmly. Natural physical stop-motion movement matching the exact handmade paper texture of the image."),
    ("S08", "sitting calmly upright at a tidy wooden studio desk with a paper laptop, open notebook, and steaming coffee mug by a tall sunlit arched window",
     "Static locked-off camera in the sunlit paper office. The paper figure calmly types a few gentle keystrokes on the paper laptop and jots a neat note in the open paper notebook under steady golden morning sunlight. Calm stop-motion movement matching the exact handmade paper style of the image."),
    ("S09", "frozen at the wooden desk under cold dim slate-blue shadow as the crumpled paper office walls behind them peel and curl forward into dark void",
     "Static locked-off camera in the dim cold paper office. The paper figure sits frozen at the desk, then slowly turns straight toward the camera with wide uneasy eyes while the crumpled paper wall panels behind them peel and curl forward into dark shadow. Quiet physical stop-motion movement, steady dim blue-grey lighting, no flashes or sparks."),
]


def http_json(url: str, headers: dict, payload: dict | None = None, timeout: int = 120) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} from {url.split('?')[0]}: {body[:400]}") from e


def generate_plate_gemini(character_desc: str, scene_desc: str, api_key: str, out_jpg: Path, base_url: str = "") -> Path:
    """Generate a 16:9 hand-painted paper-craft plate using Google Imagen 4 (fallback to Imagen 3)."""
    base = (base_url or "https://generativelanguage.googleapis.com").rstrip("/")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["x-goog-api-key"] = api_key
    prompt = f"{STYLE_BIBLE} Protagonist: {character_desc}. Scene: {scene_desc}."
    last_err = None
    for model in ("imagen-4.0-generate-001", "imagen-3.0-generate-002"):
        url = f"{base}/v1beta/models/{model}:predict"
        try:
            res = http_json(url, headers, {
                "instances": [{"prompt": prompt}],
                "parameters": {"sampleCount": 1, "aspectRatio": "16:9", "outputOptions": {"mimeType": "image/jpeg"}},
            })
            preds = res.get("predictions") or []
            if preds and preds[0].get("bytesBase64Encoded"):
                out_jpg.parent.mkdir(parents=True, exist_ok=True)
                out_jpg.write_bytes(base64.b64decode(preds[0]["bytesBase64Encoded"]))
                return out_jpg
            last_err = RuntimeError(f"{model} returned no image bytes: {list(res.keys())}")
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Imagen generation failed across models: {last_err}")


def animate_plate_veo(plate_jpg: Path, motion_prompt: str, api_key: str, out_mp4: Path, model: str = "veo-3.0-fast-generate-001", base_url: str = "") -> Path:
    """Animate a painted paper-craft plate via Google Veo predictLongRunning REST API (with model fallback)."""
    base = (base_url or "https://generativelanguage.googleapis.com").rstrip("/")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["x-goog-api-key"] = api_key

    img_b64 = base64.b64encode(plate_jpg.read_bytes()).decode("ascii")
    op = None
    last_err = None
    for candidate in (model, "veo-3.1-fast-generate-preview", "veo-2.0-generate-001"):
        url = f"{base}/v1beta/models/{candidate}:predictLongRunning"
        try:
            op = http_json(url, headers, {
                "instances": [{
                    "prompt": motion_prompt,
                    "image": {"bytesBase64Encoded": img_b64, "mimeType": "image/jpeg"},
                }],
                "parameters": {"aspectRatio": "16:9", "durationSeconds": 6},
            })
            if op.get("name"):
                break
        except Exception as e:
            last_err = e
            op = None
    if not op or not op.get("name"):
        raise RuntimeError(f"Veo start failed: {last_err or op}")
    op_name = op["name"]

    poll_url = f"{base}/v1beta/{op_name}"
    t0 = time.perf_counter()
    while True:
        st = http_json(poll_url, headers)
        if st.get("done"):
            if st.get("error"):
                raise RuntimeError(f"Veo operation error: {st['error']}")
            resp = st.get("response") or {}
            samples = (
                (resp.get("generateVideoResponse") or {}).get("generatedSamples")
                or resp.get("videos")
                or []
            )
            if not samples:
                raise RuntimeError(f"Veo completed without video samples: {resp}")
            sample = samples[0]
            vid = sample.get("video") or sample
            if vid.get("bytesBase64Encoded"):
                out_mp4.write_bytes(base64.b64decode(vid["bytesBase64Encoded"]))
                return out_mp4
            uri = vid.get("uri")
            if uri:
                dl_headers = {"x-goog-api-key": api_key} if api_key else {}
                req = urllib.request.Request(uri, headers=dl_headers)
                with urllib.request.urlopen(req, timeout=120) as r:
                    out_mp4.write_bytes(r.read())
                return out_mp4
            raise RuntimeError(f"Unexpected Veo video payload: {vid}")
        if time.perf_counter() - t0 > 360:
            raise TimeoutError("Veo generation exceeded 6-minute timeout")
        time.sleep(5.0)


def animate_plate_fal(plate_jpg: Path, motion_prompt: str, fal_key: str, out_mp4: Path) -> Path:
    """Alternative BYOK video provider: fal.ai MiniMax Hailuo 2.3 Fast Pro (~$0.30/clip)."""
    headers = {"Authorization": f"Key {fal_key}", "Content-Type": "application/json"}
    data_uri = "data:image/jpeg;base64," + base64.b64encode(plate_jpg.read_bytes()).decode("ascii")
    sub = http_json(
        "https://queue.fal.run/fal-ai/minimax/hailuo-2.3-fast/pro/image-to-video",
        headers,
        {"prompt": motion_prompt, "image_url": data_uri, "prompt_optimizer": False},
    )
    status_url, resp_url = sub["status_url"], sub["response_url"]
    while True:
        st = http_json(status_url, headers)
        if st.get("status") == "COMPLETED":
            break
        if st.get("status") in ("FAILED", "CANCELLED"):
            raise RuntimeError(f"fal.ai generation failed: {st}")
        time.sleep(3.0)
    res = http_json(resp_url, headers)
    urllib.request.urlretrieve(res["video"]["url"], out_mp4)
    return out_mp4


def run_custom_pack(character: str, provider: str, api_key: str, model: str = "veo-3.0-fast-generate-001", beat_limit: int = 5, base_url: str = "", out_dir: Path | None = None) -> tuple[list[str], Path, Path]:
    """Generate a custom paper-craft animation pack into an isolated directory (never overwrites bundled default clips!)."""
    run_root = out_dir or (ROOT / "out" / "custom" / f"pack_{int(time.time())}")
    plates_dir = run_root / "plates"
    clips_dir = run_root / "clips"
    plates_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)
    clip_names = {"S02": "S02_wake.mp4", "S03": "S03_run.mp4", "S05": "S05_coffee.mp4", "S08": "S08_office.mp4", "S09": "S09_glitch.mp4"}
    generated = []

    for shot_id, scene_desc, motion_prompt in DEFAULT_BEATS[:beat_limit]:
        plate = plates_dir / f"{shot_id}_custom.jpg"
        clip_out = clips_dir / clip_names[shot_id]
        print(f"[custom/{provider}] {shot_id}: generating painted paper plate...", flush=True)
        if provider == "veo":
            generate_plate_gemini(character, scene_desc, api_key, plate, base_url=base_url)
            print(f"[custom/veo] {shot_id}: animating with {model}...", flush=True)
            animate_plate_veo(plate, motion_prompt, api_key, clip_out, model=model, base_url=base_url)
        elif provider == "fal":
            fallback_plate = ROOT / "plates" / f"{shot_id}_{clip_names[shot_id].split('_', 1)[1].replace('.mp4', '.jpg')}"
            src_plate = plate if plate.exists() else fallback_plate
            print(f"[custom/fal] {shot_id}: animating {src_plate.name} via fal.ai Hailuo 2.3 Fast...", flush=True)
            animate_plate_fal(src_plate, motion_prompt, api_key, clip_out)
        else:
            raise ValueError(f"Unsupported provider: {provider}")
        generated.append(clip_out.name)
    return generated, clips_dir, plates_dir


def main():
    ap = argparse.ArgumentParser(description="BYOK Custom Paper-Craft Animation Generator (Veo / Gemini API or fal.ai)")
    ap.add_argument("--provider", choices=["veo", "fal"], default="veo")
    ap.add_argument("--character", type=str, default="young developer in a cozy olive knit sweater, faceted painted paper figure with warm expressive eyes")
    ap.add_argument("--model", type=str, default="veo-3.0-fast-generate-001")
    ap.add_argument("--beats", type=int, default=5, help="Number of hero beats to regenerate (1-5)")
    args = ap.parse_args()

    key = os.environ.get("GEMINI_API_KEY" if args.provider == "veo" else "FAL_KEY", "").strip()
    base_url = os.environ.get("GEMINI_BASE_URL", "").strip()
    if not key and not base_url:
        env_var = "GEMINI_API_KEY" if args.provider == "veo" else "FAL_KEY"
        print(f"Missing {env_var}. Pass via environment variable or Fly Sprites Connector.", file=sys.stderr)
        sys.exit(2)

    done, cdir, pdir = run_custom_pack(args.character, args.provider, key, model=args.model, beat_limit=args.beats, base_url=base_url)
    print(f"[custom] Generated {len(done)} custom paper-craft clips in {cdir}: {', '.join(done)}")


if __name__ == "__main__":
    main()
