"""Daily Wake-Up Film Email Delivery Connector (Resend API / Sprites Connector / Dry-Run).
Safe by default: prints exact email payload in dry-run mode unless --send is explicitly passed.
"""
import argparse
import json
import os
import urllib.request
from pathlib import Path

from narrator import load_env_key


def build_email_html(manifest: dict, player_url: str) -> str:
    title = manifest.get("title", "Maya's Perfect Morning, Allegedly")
    date = manifest.get("date", "Today")
    final_line = manifest.get("final_line", "Get up.")
    snoozes = manifest.get("snoozes", 4)
    return f"""<!doctype html>
<html>
<body style="margin:0;padding:32px;background:#f4ecdc;font-family:Georgia,serif;color:#261c16;">
  <div style="max-width:560px;margin:0 auto;background:#fbf6ea;border:1px solid #d9ccb4;padding:32px;">
    <div style="display:inline-block;background:#a43e2a;color:#faf0dc;font-size:12px;letter-spacing:1.5px;padding:4px 10px;text-transform:uppercase;">
      {date} &middot; {snoozes} Snoozes
    </div>
    <h1 style="margin:18px 0 10px;font-size:26px;font-weight:normal;">{title}</h1>
    <p style="font-size:16px;line-height:1.6;color:#4a3c30;">
      Your hand-painted paper wake-up film was rendered fresh this morning while you were still under the quilt.
    </p>
    <p style="margin:24px 0;">
      <a href="{player_url}" style="display:inline-block;background:#261c16;color:#faf0dc;text-decoration:none;padding:12px 22px;font-size:15px;">
        Watch Today&rsquo;s Paper Film &rarr;
      </a>
    </p>
    <hr style="border:none;border-top:1px solid #dfd3bc;margin:24px 0;">
    <p style="font-style:italic;color:#6c5c4c;font-size:15px;">&ldquo;{final_line}&rdquo;</p>
  </div>
</body>
</html>"""


def _agentmail_ensure_inbox(base_url: str, headers: dict) -> str:
    inbox_id = load_env_key("AGENTMAIL_INBOX_ID")
    if inbox_id:
        return inbox_id
    cache_file = Path(__file__).resolve().parent / "out" / "agentmail_inbox.json"
    if cache_file.exists():
        try:
            saved = json.loads(cache_file.read_text(encoding="utf-8"))
            if saved.get("inbox_id"):
                return saved["inbox_id"]
        except Exception:
            pass
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v0/inboxes",
        data=json.dumps({"display_name": "Paper Wake-Up Agent"}).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        created = json.loads(resp.read().decode("utf-8"))
    inbox_id = created.get("inbox_id") or created.get("email") or ""
    if inbox_id:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(created, indent=2), encoding="utf-8")
    return inbox_id


def send_daily_email(manifest: dict, to_addr: str, player_url: str, live_send: bool = False) -> dict:
    subject = f"[{manifest.get('date', 'Morning')}] {manifest.get('title', 'Your Paper Wake-Up Film')}"
    html = build_email_html(manifest, player_url)
    text_body = f"{manifest.get('title', 'Your Paper Wake-Up Film')}\n\nWatch today's paper wake-up film: {player_url}\n\n\"{manifest.get('final_line', 'Get up.')}\""

    if not live_send:
        print(f"[email/dry-run] Would send to={to_addr} subject='{subject}' url={player_url}")
        return {"status": "dry_run", "to": to_addr, "subject": subject}

    # Priority 1: AgentMail (Fly Sprites Connector AGENTMAIL_BASE_URL or AGENTMAIL_API_KEY)
    am_base = load_env_key("AGENTMAIL_BASE_URL")
    am_key = load_env_key("AGENTMAIL_API_KEY")
    if am_base or am_key:
        base = (am_base or "https://api.agentmail.to").rstrip("/")
        headers = {"Content-Type": "application/json"}
        if am_key:
            headers["Authorization"] = f"Bearer {am_key}"
        inbox_id = _agentmail_ensure_inbox(base, headers)
        if not inbox_id:
            raise RuntimeError("Could not resolve or create AgentMail inbox_id")
        payload = {"to": [to_addr], "subject": subject, "text": text_body, "html": html}
        last_err = None
        for suffix in ("messages/send", "messages"):
            try:
                req = urllib.request.Request(
                    f"{base}/v0/inboxes/{inbox_id}/{suffix}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                print(f"[email/agentmail] sent via {inbox_id} to={to_addr}")
                return {"provider": "agentmail", "inbox_id": inbox_id, **res}
            except Exception as e:
                last_err = e
        raise RuntimeError(f"AgentMail send failed: {last_err}")

    # Priority 2: Resend / Generic Email Connector
    from_addr = load_env_key("EMAIL_FROM") or "Paper Wake-Up Agent <onboarding@resend.dev>"
    payload = {"from": from_addr, "to": [to_addr], "subject": subject, "html": html}
    api_key = load_env_key("RESEND_API_KEY")
    base_url = load_env_key("EMAIL_BASE_URL") or "https://api.resend.com"
    if not api_key and base_url == "https://api.resend.com":
        raise RuntimeError("AGENTMAIL_BASE_URL, RESEND_API_KEY, or EMAIL_BASE_URL connector is required for --send")

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    print(f"[email/sent] id={res.get('id')} to={to_addr}")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=str, default=str(Path(__file__).resolve().parent / "out" / "manifest.json"))
    ap.add_argument("--to", type=str, default=os.environ.get("WAKEUP_EMAIL_TO", "maya@example.com"))
    ap.add_argument("--url", type=str, default=os.environ.get("SPRITE_PUBLIC_URL", "https://trailer-agent-bzink.sprites.app/"))
    ap.add_argument("--send", action="store_true", help="Actually send email (omit for safe dry-run)")
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    send_daily_email(manifest, args.to, args.url, live_send=args.send)


if __name__ == "__main__":
    main()
