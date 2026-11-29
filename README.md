# Paper Wake-Up Agent — *Maya's Perfect Morning, Allegedly*

> **Fly.io Hacksgiving 2026 Entry** *(targeting the Weird Uncle Award)*
> **Live Sprite Demo:** https://paper-wakeup-bzink.sprites.app

An autonomous wake-up agent running on **Fly.io Sprites** that turns your daily snoozes into an eerie, *Coraline*-style hand-painted paper stop-motion wildlife documentary — narrated in hushed deadpan *Nat Geo Wild* cadence about the imaginary, wildly productive paper version of you who woke up at 5:30 AM, ran through the birch woods, poured black coffee, and walked into work... right before the paper street and office walls peel away into pitch black, we cut to you still asleep hitting snooze, and your paper double literally melts and crumbles into wet cardstock.

Hard cut to black:

> *"Four snoozes. Standup is at 9:00. Get your ass up, Maya."*

---

## Why It Lives on a Fly.io Sprite

- **Persistent, stateful film studio VM (`paper-wakeup`):** Holds the canonical 24 fps faceted-paper clip library, 16 real audio stems, FFmpeg mastering pipeline, and interactive HTTP player (`sprite_server.py` on port `8080`) with instant cold-start wake via `sprite-env services`.
- **Zero-Secret Fly.io Sprites Connectors:**
  - **Resend Connector (`EMAIL_BASE_URL` via `https://api.sprites.dev/v1/gateway/resend/...`):** Delivers the morning wake-up film link straight to your inbox without ever placing a Resend API token inside the Sprite.
  - **Ollama Connector (`OLLAMA_BASE_URL` via `https://api.sprites.dev/v1/gateway/ollama/...`):** Optional deadpan closing-line personalization via Fly's zero-secret Ollama gateway.
  - **ElevenLabs TTS (`narrator.py`):** Voices the velvety British documentary narrator (*Lily*) with physical silence halts (`[halt]`), per-scene pacing & emotional shifts, and SHA-1 line caching.
- **Two Modes Out of the Box:**
  1. **Zero-Key Live Personalization (`POST /api/render`):** Enter any name, snooze count, first meeting, time, daily cut edition, and optional email address — the Sprite synthesizes fresh narration, grades all 12 stop-motion beats into a cohesive *Coraline* chiaroscuro arc (`eerie_warm → unravel → dread`), preserves native clip ambience alongside Lumina SFX + CC0 foley mixed to `-14 LUFS`, renders a universal `16:9` HD master (plus `9:16` vertical cut), and emails the watch link via the Resend Connector.
  2. **Bring Your Own Veo / Gemini API Key (`POST /api/generate-custom`):** Plug in your own `GEMINI_API_KEY` (Google Imagen + Veo 3 Fast) or `FAL_KEY` (fal.ai Hailuo 2.3 Fast) — strictly in-memory, never saved to disk — to paint and animate your own custom paper-craft character into an isolated pack (`out/custom/pack_<ts>/`) without overwriting the bundled default clips.

---

## Architecture (`app/paper-video/`)

| File | Role |
| --- | --- |
| `assemble_film.py` | 24 fps FFmpeg film assembler: 12-beat chronological routine, 3-act *Coraline* grade, antique music box that snaps dead silent at the wall-peel turn, Lumina SFX + CC0 foley mix, `-14 LUFS` mastering, `16:9` + `9:16` export |
| `narrator.py` | ElevenLabs TTS narrator (*Lily*) with physical `[halt]` silence stitching, per-scene cadence control, and SHA-1 line caching |
| `run_daily.py` | Autonomous daily runner: optional Ollama closing-line riff → film render → `daily_log.jsonl` → Resend/AgentMail email delivery |
| `send_email.py` | Email delivery supporting Fly Sprites **Resend** & **AgentMail** Gateway Connectors (safe dry-run by default) |
| `generate_custom.py` | BYOK custom paper-craft generator (Google Imagen 4/3 + Veo 3/2 REST `predictLongRunning`, or fal.ai Hailuo 2.3 Fast) into isolated per-run directories |
| `sprite_server.py` | Zero-dependency Python `ThreadingHTTPServer` (port `8080`) serving the player, `/health`, `/api/render`, and `/api/generate-custom` |
| `paper_cards.py` | Procedural watercolor-paper & stark cinema end-card renderer (Pillow + NumPy) |

---

## Quickstart (Self-Host on Your Own Fly.io Sprite)

```bash
sprite create paper-wakeup
sprite url update --auth public -s paper-wakeup

# Inside the Sprite:
pip install pillow numpy
# Ensure ffmpeg is on PATH (or ~/bin/ffmpeg)

# Configure Fly Sprites Connector Gateway URLs in /home/sprite/paper-video/.env
# (no Resend/Ollama tokens stored in the Sprite):
cat << 'EOF' > /home/sprite/paper-video/.env
EMAIL_BASE_URL=https://api.sprites.dev/v1/gateway/resend/<your-connection-id>
EMAIL_FROM=Paper Wake-Up Agent <onboarding@resend.dev>
OLLAMA_BASE_URL=https://api.sprites.dev/v1/gateway/ollama/<your-connection-id>
ELEVENLABS_API_KEY=<your-elevenlabs-key>
SPRITE_PUBLIC_URL=https://<your-sprite>.sprites.app/
EOF

# Render today's 16:9 + 9:16 film
python3 /home/sprite/paper-video/run_daily.py --only-available

# Register persistent HTTP service on port 8080
sprite-env services create paper-wakeup \
  --cmd /.sprite/bin/python3 \
  --args /home/sprite/paper-video/sprite_server.py \
  --http-port 8080
```

---

## Credits & Licensing

- **Sound Effects:** Includes real foley stems from [LuminaBench/lumina-sfx](https://github.com/LuminaBench/lumina-sfx) (MIT) and CC0 field recordings.
- **Built for:** [Fly.io Hacksgiving 2026](https://fly.io/hacksgiving).
