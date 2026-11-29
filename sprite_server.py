"""Interactive Paper Wake-Up Film Agent Web Server for Fly.io Sprite (stdlib only, port 8080).
Features:
  - Streams today's rendered 16:9 & 9:16 paper wake-up film + daily manifest
  - Interactive "Generate Your Own Morning" form (POST /api/render) so any Fly.io judge
    can type their own Name, Snoozes, First Meeting, Time, and Daily Edition and watch
    the Sprite render their own tailored, voiced paper wake-up film live!
  - Live Sprites Connector status indicators (ElevenLabs TTS, Email Delivery)
"""
import datetime as dt
import functools
import html
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from narrator import load_env_key

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "out"
ALARM_FILE = OUT_DIR / "alarm_schedule.json"
RENDER_LOCK = threading.Lock()


def load_alarm_config() -> dict:
    default = {
        "enabled": False,
        "wake_time": "07:30",
        "utc_offset": 1,
        "hero": "Maya",
        "snoozes": 4,
        "meeting": "Standup",
        "meeting_time": "9:00",
        "email_to": "",
        "edition": "full",
        "last_fired_date": "",
    }
    if ALARM_FILE.exists():
        try:
            saved = json.loads(ALARM_FILE.read_text(encoding="utf-8"))
            default.update(saved)
        except Exception:
            pass
    return default


def save_alarm_config(cfg: dict) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ALARM_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def trigger_alarm_run(cfg: dict) -> dict:
    """Execute the daily wake-up film render & email delivery for a saved alarm schedule."""
    st = connector_status()
    cmd = [
        sys.executable, str(ROOT / "run_daily.py"),
        "--hero", str(cfg.get("hero", "Maya"))[:24] or "Maya",
        "--snoozes", str(max(1, min(12, int(cfg.get("snoozes", 4))))),
        "--meeting", str(cfg.get("meeting", "Standup"))[:32] or "Standup",
        "--meeting-time", str(cfg.get("meeting_time", "9:00"))[:12] or "9:00",
        "--edition", str(cfg.get("edition", "full")),
        "--only-available",
        "--no-vertical",
    ]
    email_to = str(cfg.get("email_to", "")).strip()
    if email_to and "@" in email_to:
        cmd.extend(["--to", email_to])
        if st["email"]:
            cmd.append("--send-email")
    subprocess.run(cmd, check=True, timeout=240)
    return json.loads((OUT_DIR / "manifest.json").read_text(encoding="utf-8"))


def alarm_daemon_loop():
    """Background alarm clock loop: while Sprite is warm, fires once daily at the scheduled HH:MM."""
    while True:
        try:
            cfg = load_alarm_config()
            if cfg.get("enabled") and cfg.get("wake_time"):
                offset = int(cfg.get("utc_offset", 0))
                now_local = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=offset)
                today_str = now_local.strftime("%Y-%m-%d")
                hhmm = now_local.strftime("%H:%M")
                if hhmm == cfg["wake_time"] and cfg.get("last_fired_date") != today_str:
                    if RENDER_LOCK.acquire(blocking=False):
                        try:
                            print(f"[alarm] Firing daily wake-up alarm for {cfg['hero']} at {hhmm} ({today_str})", flush=True)
                            trigger_alarm_run(cfg)
                            cfg["last_fired_date"] = today_str
                            save_alarm_config(cfg)
                        except Exception as e:
                            print(f"[alarm] run error: {e}", flush=True)
                        finally:
                            RENDER_LOCK.release()
        except Exception as e:
            print(f"[alarm] loop error: {e}", flush=True)
        time.sleep(25)


def connector_status() -> dict:
    has_el = bool(load_env_key("ELEVENLABS_API_KEY") or load_env_key("ELEVENLABS_BASE_URL"))
    has_email = bool(
        load_env_key("AGENTMAIL_BASE_URL")
        or load_env_key("AGENTMAIL_API_KEY")
        or load_env_key("RESEND_API_KEY")
        or load_env_key("EMAIL_BASE_URL")
    )
    has_ollama = bool(load_env_key("OLLAMA_BASE_URL") or load_env_key("OLLAMA_API_KEY"))
    has_fal = bool(load_env_key("FAL_KEY"))
    return {
        "elevenlabs": has_el,
        "email": has_email,
        "ollama": has_ollama,
        "custom_video_api": has_fal,
    }


def render_index_html() -> str:
    manifest_file = OUT_DIR / "manifest.json"
    m = json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.exists() else {
        "title": "Maya's Perfect Morning, Allegedly",
        "date": "Today",
        "snoozes": 4,
        "final_line": "Four snoozes. Standup is at 9:00. Get your ass up, Maya.",
        "duration_s": 0,
        "video_16x9": "maya_wakeup_16x9.mp4",
        "video_9x16": "maya_wakeup_9x16.mp4",
    }
    st = connector_status()
    alarm = load_alarm_config()
    v16 = html.escape(m.get("video_16x9") or "maya_wakeup_16x9.mp4")
    v9 = html.escape(m.get("video_9x16") or "maya_wakeup_9x16.mp4")
    cache_q = int(time.time())
    alarm_checked = "checked" if alarm.get("enabled") else ""

    def pill(label, active):
        bg = "#2b4a36" if active else "#2a2730"
        fg = "#c6f0d2" if active else "#9f98a8"
        txt = "CONNECTED" if active else "READY (DRY-RUN)"
        return f'<span class="pill" style="background:{bg};color:{fg}">{label}: {txt}</span>'

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{html.escape(m['title'])} — Paper Wake-Up Agent</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin:0; min-height:100vh; background:#121116; color:#f4ecdc; font-family:Georgia,serif; display:flex; justify-content:center; padding:32px 16px 64px; }}
  .wrap {{ max-width:940px; width:100%; }}
  .top-row {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; }}
  .badge {{ display:inline-block; background:#a43e2a; color:#faf0dc; font-size:12px; letter-spacing:1.6px; padding:5px 12px; text-transform:uppercase; }}
  .pills {{ display:flex; flex-wrap:wrap; gap:8px; }}
  .pill {{ font-family:system-ui,sans-serif; font-size:11px; letter-spacing:0.6px; padding:4px 9px; border-radius:3px; }}
  h1 {{ font-weight:normal; margin:16px 0 6px; font-size:34px; }}
  .meta {{ color:#b8aa96; margin-bottom:20px; font-style:italic; font-size:15px; }}
  video {{ width:100%; border-radius:4px; background:#000; box-shadow:0 20px 56px rgba(0,0,0,0.7); }}
  .quote {{ margin-top:20px; padding:18px 22px; background:#1c1921; border-left:3px solid #a43e2a; font-size:19px; }}
  .links {{ margin-top:14px; display:flex; flex-wrap:wrap; gap:18px; font-size:14px; font-family:system-ui,sans-serif; }}
  a {{ color:#e6b67c; text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  .card {{ margin-top:34px; padding:24px; background:#1a1820; border:1px solid #2e2a36; border-radius:4px; }}
  .card h2 {{ margin:0 0 8px; font-weight:normal; font-size:22px; color:#f6e8ce; }}
  .card p {{ margin:0 0 18px; color:#aea293; font-size:14px; font-family:system-ui,sans-serif; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; }}
  label {{ display:block; font-family:system-ui,sans-serif; font-size:12px; color:#b8aa96; margin-bottom:5px; text-transform:uppercase; letter-spacing:0.8px; }}
  input, select {{ width:100%; padding:10px 11px; background:#111016; border:1px solid #353040; color:#f4ecdc; font-family:Georgia,serif; font-size:15px; border-radius:3px; }}
  button {{ margin-top:16px; padding:12px 22px; background:#a43e2a; color:#faf0dc; border:none; border-radius:3px; font-family:Georgia,serif; font-size:16px; cursor:pointer; }}
  button:disabled {{ opacity:0.55; cursor:wait; }}
  #status {{ margin-top:12px; font-family:system-ui,sans-serif; font-size:13px; color:#e6b67c; min-height:20px; }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="top-row">
      <span class="badge" id="badge">{html.escape(m['date'])} &middot; {m['snoozes']} Snoozes</span>
      <div class="pills">
        {pill("ElevenLabs", st["elevenlabs"])}
        {pill("Resend Email", st["email"])}
        {pill("Ollama", st["ollama"])}
        {pill("Fly Sprite", True)}
      </div>
    </div>
    <h1 id="title">{html.escape(m['title'])}</h1>
    <div class="meta">Autonomous hand-painted paper wake-up film &middot; rendered live on Fly.io Sprite (<span id="dur">{m['duration_s']}</span>s)</div>
    <video id="player" controls playsinline preload="metadata" src="/{v16}?v={cache_q}"></video>
    <div class="quote" id="quote">&ldquo;{html.escape(m['final_line'])}&rdquo;</div>
    <div class="links">
      <a id="dl16" href="/{v16}?v={cache_q}" download>Download 16:9 Master</a>
      <a id="dl9" href="/{v9}?v={cache_q}" download>Download 9:16 Vertical Cut</a>
      <a href="/manifest.json" target="_blank">Daily Manifest JSON</a>
    </div>

    <div class="card">
      <h2>Set Daily Wake-Up Alarm (Persistent Sprite Schedule + Live Browser Alarm)</h2>
      <p>Schedule your morning wake-up time on this Sprite. When the clock hits your wake-up time, it auto-plays your voiced paper film right in this browser tab (if armed) and fires <code>POST /api/cron-wakeup</code> to render &amp; email a fresh morning cut via the Resend Sprites Connector. <em>(Because Sprites sleep when idle, pair with any free cron hitting <code>POST /api/cron-wakeup</code> to wake &amp; email you every morning automatically.)</em></p>
      <form id="alarmForm">
        <div class="grid">
          <div><label>Wake-Up Time</label><input name="wake_time" type="time" value="{html.escape(str(alarm.get('wake_time', '07:30')))}" required /></div>
          <div><label>UTC Offset (hrs)</label><input name="utc_offset" type="number" min="-12" max="14" value="{int(alarm.get('utc_offset', 1))}" required /></div>
          <div><label>Name</label><input name="hero" value="{html.escape(str(alarm.get('hero', 'Maya')))}" maxlength="24" required /></div>
          <div><label>Snoozes</label><input name="snoozes" type="number" min="1" max="12" value="{int(alarm.get('snoozes', 4))}" required /></div>
          <div><label>First Meeting</label><input name="meeting" value="{html.escape(str(alarm.get('meeting', 'Standup')))}" maxlength="32" required /></div>
          <div><label>Meeting Time</label><input name="meeting_time" value="{html.escape(str(alarm.get('meeting_time', '9:00')))}" maxlength="12" required /></div>
          <div><label>Email Wake-Up Link</label><input name="email_to" type="email" value="{html.escape(str(alarm.get('email_to', '')))}" placeholder="you@domain.com" maxlength="80" /></div>
          <div style="display:flex;align-items:flex-end;gap:8px;padding-bottom:8px;">
            <input id="alarmEnabled" name="enabled" type="checkbox" style="width:auto;" {alarm_checked} />
            <label for="alarmEnabled" style="margin:0;cursor:pointer;">Alarm Armed</label>
          </div>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:center;">
          <button id="alarmBtn" type="submit" style="background:#7a2e22;">Save Wake-Up Alarm &rarr;</button>
          <button id="testAlarmBtn" type="button" style="background:#2d3d35;">Test Alarm Trigger Now</button>
          <span id="alarmCountdown" style="margin-top:16px;font-family:system-ui,sans-serif;font-size:13px;color:#c6f0d2;"></span>
        </div>
        <div id="alarmStatus" style="margin-top:10px;font-family:system-ui,sans-serif;font-size:13px;color:#e6b67c;min-height:18px;"></div>
      </form>
    </div>

    <div class="card">
      <h2>Try Your Own Morning (Live Sprite Render)</h2>
      <p>Enter any name, snooze count, and first meeting. The Sprite voices a deadpan Nat Geo Wild narration via the ElevenLabs Sprites Connector, scores every beat with Lumina SFX &amp; CC0 foley, renders a fresh Coraline-graded film, and can email you the watch link via the Email Sprites Connector.</p>
      <form id="genForm">
        <div class="grid">
          <div><label>Name</label><input name="hero" value="Alex" maxlength="24" required /></div>
          <div><label>Snoozes</label><input name="snoozes" type="number" min="1" max="12" value="3" required /></div>
          <div><label>First Meeting</label><input name="meeting" value="Board Demo" maxlength="32" required /></div>
          <div><label>Meeting Time</label><input name="meeting_time" value="9:30" maxlength="12" required /></div>
          <div>
            <label>Daily Cut Edition</label>
            <select name="edition">
              <option value="full">Full Morning (All 12 Beats)</option>
              <option value="overachiever">Overachiever Run Day</option>
              <option value="coffee">Slow Coffee Morning</option>
              <option value="snooze_spiral">Short Snooze Spiral</option>
            </select>
          </div>
          <div><label>Email Link (Optional)</label><input name="email_to" type="email" placeholder="you@domain.com" maxlength="80" /></div>
        </div>
        <button id="genBtn" type="submit">Render My Paper Wake-Up Film &rarr;</button>
        <div id="status"></div>
      </form>
    </div>

    <div class="card">
      <h2>Bring Your Own Veo / Gemini API Key (Generate Your Own Paper-Craft Film)</h2>
      <p>Want your own custom paper character, clothes, and setting instead of the bundled default routine? Paste your Google Gemini/Veo API key (or fal.ai key) below—used strictly in-memory for this run, never saved to disk—and the Sprite will paint custom plates, animate them via Veo into an isolated pack (never overwriting Maya&rsquo;s defaults), score them with Lumina SFX + Lily&rsquo;s narration, load your finished custom film above, and email you the watch link if you enter an email.</p>
      <form id="customForm">
        <div class="grid">
          <div>
            <label>Video Provider</label>
            <select name="provider">
              <option value="veo">Google Veo 3 Fast (Gemini API Key)</option>
              <option value="fal">fal.ai Hailuo 2.3 Fast (FAL_KEY)</option>
            </select>
          </div>
          <div><label>Your API Key (in-memory only)</label><input name="api_key" type="password" placeholder="AIza... or fal_..." required /></div>
          <div><label>Name</label><input name="hero" value="Alex" maxlength="24" required /></div>
          <div><label>Snoozes</label><input name="snoozes" type="number" min="1" max="12" value="4" required /></div>
          <div><label>First Meeting</label><input name="meeting" value="Standup" maxlength="32" required /></div>
          <div><label>Meeting Time</label><input name="meeting_time" value="9:00" maxlength="12" required /></div>
          <div><label>Clips to Generate</label><input name="beats" type="number" min="1" max="5" value="3" /></div>
          <div><label>Email My Video (Optional)</label><input name="email_to" type="email" placeholder="you@domain.com" maxlength="80" /></div>
        </div>
        <div style="margin-top:12px;">
          <label>Describe Your Paper Character &amp; Outfit</label>
          <input name="character" value="young man in a cozy forest-green knit sweater and dark glasses, faceted hand-cut painted paper sculpture" maxlength="180" required />
        </div>
        <button id="customBtn" type="submit" style="background:#3a4a6e;">Generate, Assemble &amp; Email My Custom Paper Film &rarr;</button>
        <div id="customStatus" style="margin-top:12px;font-family:system-ui,sans-serif;font-size:13px;color:#b8d4f4;min-height:20px;"></div>
      </form>
    </div>
  </div>
<script>
let armedAlarmTime = {json.dumps(alarm.get("wake_time", "07:30") if alarm.get("enabled") else "")};
let lastBrowserFire = "";
function tickAlarmClock() {{
  const cd = document.getElementById('alarmCountdown');
  if (!armedAlarmTime) {{ cd.textContent = 'Alarm disarmed'; return; }}
  const now = new Date();
  const [hh, mm] = armedAlarmTime.split(':').map(Number);
  const target = new Date(now);
  target.setHours(hh, mm, 0, 0);
  const curKey = now.toDateString() + ' ' + armedAlarmTime;
  if (now.getHours() === hh && now.getMinutes() === mm && lastBrowserFire !== curKey) {{
    lastBrowserFire = curKey;
    cd.textContent = 'ALARM FIRING!';
    const player = document.getElementById('player');
    player.currentTime = 0;
    player.muted = false;
    player.play().catch(() => {{}});
    return;
  }}
  if (target <= now) target.setDate(target.getDate() + 1);
  const diff = Math.max(0, Math.floor((target - now) / 1000));
  const h = String(Math.floor(diff / 3600)).padStart(2, '0');
  const m = String(Math.floor((diff % 3600) / 60)).padStart(2, '0');
  const s = String(diff % 60).padStart(2, '0');
  cd.textContent = 'Next wake-up alarm in ' + h + ':' + m + ':' + s;
}}
setInterval(tickAlarmClock, 1000);
tickAlarmClock();

document.getElementById('alarmForm').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const st = document.getElementById('alarmStatus');
  const fd = new FormData(e.target);
  const body = Object.fromEntries(fd.entries());
  body.enabled = document.getElementById('alarmEnabled').checked;
  try {{
    const res = await fetch('/api/alarm', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify(body),
    }});
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Could not save alarm');
    armedAlarmTime = data.enabled ? data.wake_time : '';
    tickAlarmClock();
    st.textContent = data.enabled
      ? 'Alarm armed for ' + data.wake_time + ' (UTC' + (data.utc_offset >= 0 ? '+' : '') + data.utc_offset + '). Saved persistently on Sprite!'
      : 'Alarm saved (currently disarmed).';
  }} catch (err) {{
    st.textContent = 'Error: ' + err.message;
  }}
}});

document.getElementById('testAlarmBtn').addEventListener('click', async () => {{
  const btn = document.getElementById('testAlarmBtn');
  const st = document.getElementById('alarmStatus');
  btn.disabled = true;
  st.textContent = 'Triggering daily alarm webhook (/api/cron-wakeup)...';
  try {{
    const res = await fetch('/api/cron-wakeup', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: '{{}}' }});
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Alarm trigger failed');
    const q = Date.now();
    const player = document.getElementById('player');
    player.src = '/' + data.video_16x9 + '?v=' + q;
    player.load();
    player.play().catch(() => {{}});
    st.textContent = 'Alarm fired! Fresh cut rendered (' + data.duration_s + 's) and loaded above.';
  }} catch (err) {{
    st.textContent = 'Error: ' + err.message;
  }} finally {{
    btn.disabled = false;
  }}
}});

document.getElementById('customForm').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const btn = document.getElementById('customBtn');
  const st = document.getElementById('customStatus');
  const fd = new FormData(e.target);
  const body = Object.fromEntries(fd.entries());
  btn.disabled = true;
  st.textContent = 'Generating custom painted-paper plates & animating with your API key (2–5 min)...';
  try {{
    const res = await fetch('/api/generate-custom', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify(body),
    }});
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Custom generation failed');
    const q = Date.now();
    const player = document.getElementById('player');
    if (data.video_16x9) {{
      player.src = '/' + data.video_16x9 + '?v=' + q;
      player.load();
      player.play().catch(() => {{}});
      document.getElementById('dl16').href = '/' + data.video_16x9 + '?v=' + q;
    }}
    st.textContent = 'Done! Generated ' + data.generated.join(', ') + ' and loaded your custom paper film above.';
  }} catch (err) {{
    st.textContent = 'Error: ' + err.message;
  }} finally {{
    btn.disabled = false;
  }}
}});
document.getElementById('genForm').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const btn = document.getElementById('genBtn');
  const st = document.getElementById('status');
  const fd = new FormData(e.target);
  const body = Object.fromEntries(fd.entries());
  btn.disabled = true;
  st.textContent = 'Rendering personalized paper wake-up film on Fly Sprite (about 20–35 seconds)...';
  try {{
    const res = await fetch('/api/render', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify(body),
    }});
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Render failed');
    const q = Date.now();
    document.getElementById('badge').textContent = data.date + ' · ' + data.snoozes + ' Snoozes';
    document.getElementById('title').textContent = data.title;
    document.getElementById('dur').textContent = data.duration_s;
    document.getElementById('quote').textContent = '“' + data.final_line + '”';
    const player = document.getElementById('player');
    player.src = '/' + data.video_16x9 + '?v=' + q;
    player.load();
    player.play().catch(() => {{}});
    document.getElementById('dl16').href = '/' + data.video_16x9 + '?v=' + q;
    if (data.video_9x16) document.getElementById('dl9').href = '/' + data.video_9x16 + '?v=' + q;
    st.textContent = 'Done! Your personalized paper wake-up film is loaded above.';
  }} catch (err) {{
    st.textContent = 'Error: ' + err.message;
  }} finally {{
    btn.disabled = false;
  }}
}});
</script>
</body>
</html>"""


class FilmHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        clean_path = self.path.split("?", 1)[0]
        if clean_path in ("/", "/index.html"):
            body = render_index_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if clean_path == "/health":
            body = json.dumps({"ok": True, "connectors": connector_status(), "alarm": load_alarm_config()}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if clean_path == "/api/alarm":
            body = json.dumps(load_alarm_config()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.path = clean_path
        super().do_GET()

    def do_POST(self):
        route = self.path.split("?", 1)[0]
        if route not in ("/api/render", "/api/generate-custom", "/api/alarm", "/api/cron-wakeup"):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(min(length, 8192)) if length > 0 else b"{}"
        try:
            req = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            self.send_error(400, "Invalid JSON")
            return

        if route == "/api/alarm":
            cur = load_alarm_config()
            cur.update({
                "enabled": bool(req.get("enabled", False)),
                "wake_time": str(req.get("wake_time", cur["wake_time"])).strip()[:5] or "07:30",
                "utc_offset": max(-12, min(14, int(req.get("utc_offset", cur["utc_offset"])))),
                "hero": str(req.get("hero", cur["hero"])).strip()[:24] or "Maya",
                "snoozes": max(1, min(12, int(req.get("snoozes", cur["snoozes"])))),
                "meeting": str(req.get("meeting", cur["meeting"])).strip()[:32] or "Standup",
                "meeting_time": str(req.get("meeting_time", cur["meeting_time"])).strip()[:12] or "9:00",
                "email_to": str(req.get("email_to", cur["email_to"])).strip()[:80],
            })
            saved = save_alarm_config(cur)
            body = json.dumps(saved).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if route == "/api/cron-wakeup":
            if not RENDER_LOCK.acquire(blocking=False):
                body = json.dumps({"error": "Another render is already in progress."}).encode("utf-8")
                self.send_response(429)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            try:
                cfg = load_alarm_config()
                manifest = trigger_alarm_run(cfg)
                body = json.dumps({"ok": True, "alarm": cfg, **manifest}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                body = json.dumps({"error": str(e)}).encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            finally:
                RENDER_LOCK.release()
            return

        if route == "/api/generate-custom":
            provider = str(req.get("provider", "veo")).strip()
            api_key = str(req.get("api_key", "")).strip()
            character = str(req.get("character", "")).strip()[:200]
            beats = max(1, min(5, int(req.get("beats", 3))))
            if provider not in ("veo", "fal") or not api_key or not character:
                body = json.dumps({"error": "provider, api_key, and character description are required."}).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if not RENDER_LOCK.acquire(blocking=False):
                body = json.dumps({"error": "Another render/generation is in progress."}).encode("utf-8")
                self.send_response(429)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            try:
                from generate_custom import run_custom_pack
                st = connector_status()
                hero = str(req.get("hero", "Alex")).strip()[:24] or "Alex"
                snoozes = max(1, min(12, int(req.get("snoozes", 4))))
                meeting = str(req.get("meeting", "Standup")).strip()[:32] or "Standup"
                meeting_time = str(req.get("meeting_time", "9:00")).strip()[:12] or "9:00"
                email_to = str(req.get("email_to", "")).strip()[:80]
                pack_id = f"custom_{int(time.time())}"
                generated, cdir, pdir = run_custom_pack(
                    character, provider, api_key, beat_limit=beats,
                    out_dir=OUT_DIR / "custom" / pack_id,
                )
                cmd = [
                    sys.executable, str(ROOT / "run_daily.py"),
                    "--hero", hero,
                    "--snoozes", str(snoozes),
                    "--meeting", meeting,
                    "--meeting-time", meeting_time,
                    "--clips-dir", str(cdir),
                    "--plates-dir", str(pdir),
                    "--out-name", pack_id,
                    "--only-available",
                    "--no-vertical",
                ]
                if email_to and "@" in email_to:
                    cmd.extend(["--to", email_to])
                    if st["email"]:
                        cmd.append("--send-email")
                subprocess.run(cmd, check=True, timeout=240)
                manifest = json.loads((OUT_DIR / "manifest.json").read_text(encoding="utf-8"))
                body = json.dumps({"ok": True, "generated": generated, **manifest}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                body = json.dumps({"error": str(e)}).encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            finally:
                RENDER_LOCK.release()
            return

        hero = str(req.get("hero", "Maya")).strip()[:24] or "Maya"
        snoozes = max(1, min(12, int(req.get("snoozes", 4))))
        meeting = str(req.get("meeting", "Standup")).strip()[:32] or "Standup"
        meeting_time = str(req.get("meeting_time", "9:00")).strip()[:12] or "9:00"
        email_to = str(req.get("email_to", "")).strip()[:80]
        edition = str(req.get("edition", "full")).strip()
        if edition not in ("full", "overachiever", "coffee", "snooze_spiral"):
            edition = "full"

        if not RENDER_LOCK.acquire(blocking=False):
            body = json.dumps({"error": "Another render is already in progress; please wait a moment."}).encode("utf-8")
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        try:
            st = connector_status()
            cmd = [
                sys.executable, str(ROOT / "run_daily.py"),
                "--hero", hero,
                "--snoozes", str(snoozes),
                "--meeting", meeting,
                "--meeting-time", meeting_time,
                "--edition", edition,
                "--only-available",
                "--no-vertical",
            ]
            if email_to and "@" in email_to:
                cmd.extend(["--to", email_to])
                if st["email"]:
                    cmd.append("--send-email")
            subprocess.run(cmd, check=True, timeout=240)
            manifest = json.loads((OUT_DIR / "manifest.json").read_text(encoding="utf-8"))
            body = json.dumps(manifest).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            body = json.dumps({"error": str(e)}).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        finally:
            RENDER_LOCK.release()


def main():
    port = int(os.environ.get("PORT", "8080"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=alarm_daemon_loop, daemon=True).start()
    handler = functools.partial(FilmHandler, directory=str(OUT_DIR))
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
    print(f"Paper Wake-Up Film server listening on http://0.0.0.0:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
