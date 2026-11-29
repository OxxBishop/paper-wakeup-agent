"""Procedural hand-painted watercolor-paper title slips & stark final wake-up card renderer.
Generates 100% live daily personalized clips (1280x720 @ 24fps) for the Fly.io Sprite autonomous agent:
  - Opening date/title slip on textured warm cold-press watercolor paper
  - Act 3 damp-paper snooze tally slip
  - Hard-cut pitch-black final daily wake-up line card
"""
import math
import os
import random
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


def load_serif(size: int, bold: bool = False, italic: bool = False):
    candidates = []
    if bold:
        candidates += ["C:/Windows/Fonts/georgiab.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"]
    if italic:
        candidates += ["C:/Windows/Fonts/georgiai.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf"]
    candidates += [
        "C:/Windows/Fonts/georgia.ttf",
        "C:/Windows/Fonts/times.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def make_watercolor_paper(w: int, h: int, base_rgb=(236, 224, 198), dark_vignette=True, seed=42) -> Image.Image:
    """Synthesize tactile cold-press watercolor paper with subtle pulp clouding, fibers, and chiaroscuro vignette."""
    rng = random.Random(seed)
    import numpy as np
    nrng = np.random.default_rng(seed)
    base = np.zeros((h, w, 3), dtype=np.float32)
    base[:, :, 0] = base_rgb[0]
    base[:, :, 1] = base_rgb[1]
    base[:, :, 2] = base_rgb[2]
    grain = (nrng.random((h, w, 1), dtype=np.float32) - 0.5) * 18.0
    arr = np.clip(base + grain * np.array([1.0, 0.95, 0.85], dtype=np.float32), 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")

    # Soft flocculent watercolor wash blotches
    wash = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wash)
    for _ in range(42):
        cx, cy = rng.randint(0, w), rng.randint(0, h)
        rx, ry = rng.randint(90, 260), rng.randint(70, 200)
        tone = rng.choice([(145, 118, 86, 16), (255, 248, 232, 18), (92, 74, 58, 12)])
        wd.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=tone)
    wash = wash.filter(ImageFilter.GaussianBlur(radius=42))
    img = Image.alpha_composite(img.convert("RGBA"), wash)

    # Subtle translucent cellulose paper fibers on separate RGBA layer (so Pillow respects alpha!)
    fib = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fib)
    for _ in range(280):
        x0, y0 = rng.randint(0, w), rng.randint(0, h)
        ang = rng.uniform(0, math.tau)
        ln = rng.uniform(5, 16)
        col = (110, 90, 68, 22) if rng.random() < 0.5 else (255, 250, 240, 28)
        fd.line([(x0, y0), (x0 + math.cos(ang) * ln, y0 + math.sin(ang) * ln)], fill=col, width=1)
    fib = fib.filter(ImageFilter.GaussianBlur(radius=0.5))
    img = Image.alpha_composite(img, fib)

    # Warm tabletop chiaroscuro vignette
    if dark_vignette:
        vig = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        vd = ImageDraw.Draw(vig)
        for i in range(18):
            pad = i * 16
            alpha = max(0, int(130 * ((18 - i) / 18) ** 2.2))
            vd.rectangle([pad, pad, w - pad, h - pad], outline=(24, 18, 14, alpha), width=18)
        vig = vig.filter(ImageFilter.GaussianBlur(radius=34))
        img = Image.alpha_composite(img, vig)

    return img.convert("RGB")


def image_to_clip(img_path: Path, out_mp4: Path, duration: float, fade_in=0.45, fade_out=0.45, zoom=True):
    """Turn a rendered card PNG into a 1280x720 24fps cinema clip with gentle breathing motion and fades."""
    frames = max(12, int(round(duration * 24)))
    vf_parts = []
    if zoom:
        # IMPORTANT: Do NOT combine -loop 1 with zoompan=d=N (that multiplies frames by N!). Single input image + zoompan=d=frames renders in <1s!
        in_args = ["-i", str(img_path)]
        vf_parts.append(
            f"scale=1600:-1,zoompan=z='1.0+0.03*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1280x720:fps=24"
        )
    else:
        in_args = ["-loop", "1", "-t", f"{duration:.2f}", "-i", str(img_path)]
        vf_parts.append("scale=1280:720,fps=24")
    vf_parts.append("noise=alls=4:allf=t+u")
    if fade_in > 0:
        vf_parts.append(f"fade=t=in:st=0:d={fade_in:.2f}")
    if fade_out > 0:
        vf_parts.append(f"fade=t=out:st={max(0.05, duration - fade_out):.2f}:d={fade_out:.2f}")

    subprocess.run([
        "ffmpeg", "-y", *in_args,
        "-vf", ",".join(vf_parts),
        "-t", f"{duration:.2f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17",
        "-pix_fmt", "yuv420p", "-an",
        str(out_mp4),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def render_opening_card(date_label: str, title: str, out_mp4: Path, duration: float = 3.6) -> Path:
    w, h = 1280, 720
    img = make_watercolor_paper(w, h, base_rgb=(234, 220, 192), dark_vignette=True, seed=101)
    draw = ImageDraw.Draw(img)

    # Terracotta wax-stamp date badge at top center
    f_badge = load_serif(22, bold=True)
    badge_txt = date_label.upper()
    bb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw, bh = bb[2] - bb[0] + 44, bb[3] - bb[1] + 20
    bx = (w - bw) // 2
    by = 216
    draw.rectangle([bx, by, bx + bw, by + bh], fill=(164, 62, 42))
    draw.text((bx + 22, by + 8), badge_txt, font=f_badge, fill=(248, 238, 218))

    # Main storybook title
    f_title = load_serif(54, bold=False)
    lines = textwrap.wrap(title, width=28)
    y = 294
    for line in lines:
        tb = draw.textbbox((0, 0), line, font=f_title)
        tw = tb[2] - tb[0]
        draw.text(((w - tw) // 2, y), line, font=f_title, fill=(38, 28, 22))
        y += 68

    # Delicate hand-inked horizontal rule + subtitle
    draw.line([(w // 2 - 120, y + 18), (w // 2 + 120, y + 18)], fill=(120, 96, 76), width=2)
    f_sub = load_serif(24, italic=True)
    sub = "A paper wake-up film, rendered fresh this morning."
    sb = draw.textbbox((0, 0), sub, font=f_sub)
    draw.text(((w - (sb[2] - sb[0])) // 2, y + 36), sub, font=f_sub, fill=(92, 74, 58))

    png = out_mp4.with_suffix(".png")
    img.save(png)
    image_to_clip(png, out_mp4, duration=duration, fade_in=0.55, fade_out=0.45, zoom=True)
    return out_mp4


def render_snooze_slip(snoozes: int, wake_time: str, out_mp4: Path, duration: float = 2.4) -> Path:
    """Cold damp blue-grey paper tally slip for Act 3 dread beat."""
    w, h = 1280, 720
    img = make_watercolor_paper(w, h, base_rgb=(42, 52, 74), dark_vignette=True, seed=307)
    draw = ImageDraw.Draw(img)

    # Torn damp cream paper note centered on dark slate table
    nx0, ny0, nx1, ny1 = 330, 195, 950, 525
    note = make_watercolor_paper(nx1 - nx0, ny1 - ny0, base_rgb=(210, 206, 196), dark_vignette=False, seed=409)
    # Cold water stain creeping across bottom-right of note
    stain = Image.new("RGBA", note.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(stain)
    sd.ellipse([260, 140, 680, 420], fill=(38, 50, 74, 115))
    stain = stain.filter(ImageFilter.GaussianBlur(radius=36))
    note = Image.alpha_composite(note.convert("RGBA"), stain).convert("RGB")
    img.paste(note, (nx0, ny0))

    draw = ImageDraw.Draw(img)
    # Ink tally marks for snoozes
    f_big = load_serif(36, bold=True)
    f_small = load_serif(24, italic=True)
    count = max(1, min(snoozes, 10))
    start_x = w // 2 - (count * 26) // 2
    for i in range(count):
        x = start_x + i * 26
        draw.line([(x, 255), (x - 4, 330)], fill=(32, 30, 38), width=6)
    lbl = f"{snoozes} SNOOZES  ·  {wake_time}"
    lb = draw.textbbox((0, 0), lbl, font=f_big)
    draw.text(((w - (lb[2] - lb[0])) // 2, 365), lbl, font=f_big, fill=(32, 30, 38))
    sub = "She never left the bed."
    sb = draw.textbbox((0, 0), sub, font=f_small)
    draw.text(((w - (sb[2] - sb[0])) // 2, 430), sub, font=f_small, fill=(76, 82, 98))

    png = out_mp4.with_suffix(".png")
    img.save(png)
    image_to_clip(png, out_mp4, duration=duration, fade_in=0.25, fade_out=0.30, zoom=True)
    return out_mp4


def render_final_line_card(final_line: str, date_label: str, out_mp4: Path, duration: float = 5.4) -> Path:
    """Hard cut to pure black — crisp stark white blunt daily wake-up line."""
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), (4, 4, 6))
    draw = ImageDraw.Draw(img)

    f_main = load_serif(44, bold=False)
    lines = textwrap.wrap(final_line, width=36)
    total_h = len(lines) * 62
    y = (h - total_h) // 2 - 14
    for line in lines:
        tb = draw.textbbox((0, 0), line, font=f_main)
        draw.text(((w - (tb[2] - tb[0])) // 2, y), line, font=f_main, fill=(246, 244, 238))
        y += 62

    # Tiny muted footer date tag
    f_foot = load_serif(18, italic=True)
    foot = f"{date_label}  ·  Paper Wake-Up Agent"
    fb = draw.textbbox((0, 0), foot, font=f_foot)
    draw.text(((w - (fb[2] - fb[0])) // 2, h - 72), foot, font=f_foot, fill=(118, 118, 128))

    png = out_mp4.with_suffix(".png")
    img.save(png)
    image_to_clip(png, out_mp4, duration=duration, fade_in=0.45, fade_out=0.80, zoom=False)
    return out_mp4
