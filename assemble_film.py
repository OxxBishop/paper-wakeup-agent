"""Master 24 FPS Film Assembler for Maya's Paper Wake-Up Film (Track 2 — Google Flow Veo + Live Daily Personalization).

Features:
- Maps every story beat cleanly to Veo clips in clips/S01_clock.mp4 .. clips/S12_alarm_close.mp4
- Gracefully falls back to gentle Ken-Burns animated plates from plates/SXX_*.jpg for any Veo clip not yet dropped in
- Dynamically renders today's hand-painted watercolor-paper Opening Date Slip, Act 3 Snooze Slip, and Hard-Cut Final Daily Wake-Up Line from script.json
- Applies unified Father's Letters matte finishing + Act 1-2 warm golden vs Act 3 cold drained dread color grade
- Mixes real CC0 field-recorded foley + antique music box + ElevenLabs nature-doc narrator (with automatic ducking) mastered to -14 LUFS
- Outputs BOTH 16:9 HD master (1280x720 @ 24fps) AND 9:16 vertical social cut (720x1280 @ 24fps)

Usage:
  python assemble_film.py                           # Assemble using sample-script.json & all available clips/plates
  python assemble_film.py --script ../out/script.json --date "Friday, Nov 27" --snoozes 4 --time "08:47"
"""
import argparse
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from narrator import synthesize_line
from paper_cards import (
    image_to_clip,
    load_serif,
    make_watercolor_paper,
    render_final_line_card,
    render_opening_card,
    render_snooze_slip,
)

ROOT = Path(__file__).resolve().parent
VENTURE = ROOT.parent.parent
CLIPS_DIR = ROOT / "clips"
PLATES_DIR = ROOT / "plates"
AUDIO_DIR = ROOT / "audio"
OUT_DIR = ROOT / "out"
WORK_DIR = OUT_DIR / "work"

# Ensure ~/bin (e.g. /home/sprite/bin/ffmpeg on Fly Sprites) is always on PATH
_HOME_BIN = str(Path.home() / "bin")
if os.path.isdir(_HOME_BIN) and _HOME_BIN not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _HOME_BIN + os.pathsep + os.environ.get("PATH", "")

# Daily edition scene subsets (chronological routine: Wash -> Run -> Coffee -> Dress -> Commute -> Office -> Unravel -> Reveal -> Melt)
EDITIONS = {
    "full": ["S01", "S02", "S04", "S03", "S05", "S06", "S07", "S08", "S09", "S10", "S11", "S12"],
    "overachiever": ["S01", "S02", "S04", "S03", "S06", "S07", "S08", "S09", "S10", "S11", "S12"],
    "coffee": ["S01", "S02", "S04", "S05", "S06", "S07", "S08", "S09", "S10", "S11", "S12"],
    "snooze_spiral": ["S01", "S02", "S05", "S07", "S08", "S09", "S10", "S11", "S12"],
}

# Warm-humorous BBC/documentary narrator turning quietly ominous (every shot 6.8-8.8s so every line breathes with 1.5-2.5s of calm silence before cuts!)
SHOTS = [
    {
        "id": "S01", "clip": "S01_clock.mp4", "plate": "S01_clock.jpg", "ss": 2.0, "dur": 4.6, "act": "eerie_warm",
        "foley": [("clock_tick.mp3", 0.0, 0.42), ("alarm_bell.mp3", 1.4, 0.34)],
        "vo": None,
    },
    {
        "id": "S02", "clip": "S02_wake.mp4", "plate": "S02_wake_v2.jpg", "ss": 0.3, "dur": 7.2, "act": "eerie_warm",
        "foley": [("paper_rustle.mp3", 1.2, 0.44), ("dawn_birds.mp3", 0.0, 0.16)],
        "vo": "Five-thirty. [halt] Maya has risen, and she is ready to tackle the day.",
        "vo_delay": 0.65,
    },
    {
        "id": "S04", "clip": "S04_wash.mp4", "plate": "S04_wash.jpg", "ss": 0.4, "dur": 6.8, "act": "eerie_warm",
        "foley": [
            ("water-drops-from-spout.wav", 0.3, 0.40),
            ("shallow-water-burst.wav", 2.2, 0.52),
            ("water-drops-from-spout.wav", 4.6, 0.32),
        ],
        "vo": "She begins, sensibly enough, with cold water to the face.",
        "vo_delay": 0.65,
    },
    {
        "id": "S03", "clip": "S03_run.mp4", "plate": "S03_run.jpg", "ss": 0.2, "dur": 7.4, "act": "eerie_warm",
        "foley": [
            ("dawn_birds.mp3", 0.0, 0.16),
            ("leaf-litter-hurried-retreat.wav", 0.4, 0.48),
            ("dry-leaves-footstep.wav", 3.0, 0.46),
            ("leaf-litter-hurried-retreat.wav", 5.0, 0.46),
        ],
        "vo": "A light morning run through the trees. [halt] Chilly out today, hence the sweater, and the admirable optimism.",
        "vo_delay": 0.55,
    },
    {
        "id": "S05", "clip": "S05_coffee.mp4", "plate": "S05_coffee.jpg", "ss": 0.2, "dur": 7.6, "act": "eerie_warm",
        "foley": [
            ("metal-pail-pour.wav", 0.5, 0.42),
            ("metal-pail-pour.wav", 2.8, 0.34),
            ("page_turn.mp3", 5.4, 0.24),
        ],
        "vo": "Warm toast, black coffee, and the golden morning sun. [halt] The sort of morning most of us only hear rumours about.",
        "vo_delay": 0.55,
    },
    {
        "id": "S06", "clip": "S06_dress.mp4", "plate": "S06_dress.jpg", "ss": 0.3, "dur": 7.4, "act": "eerie_warm",
        "foley": [
            ("jacket-movement-rustle.wav", 0.5, 0.58),
            ("paper_rustle.mp3", 2.6, 0.32),
            ("jacket-movement-rustle.wav", 4.9, 0.52),
        ],
        "vo": "Coat on, collar straightened. [halt] Looking every bit the person who answers emails before nine.",
        "vo_delay": 0.65,
    },
    {
        "id": "S07", "clip": "S07_commute.mp4", "plate": "S07_commute.jpg", "ss": 0.0, "dur": 8.8, "slowmo": 1.12, "act": "unravel",
        "foley": [
            ("dry-leaves-footstep.wav", 0.5, 0.36),
            ("paper_tear.mp3", 2.2, 0.42),
            ("paper_crinkle.mp3", 4.4, 0.32),
            ("dry-leaves-footstep.wav", 6.8, 0.32),
        ],
        "vo": "Wait. [0.8s] What is that? [0.7s] It seems the world outside is coming apart.",
        "vo_delay": 1.25,
        "vo_speed": 0.80, "vo_stability": 0.36, "vo_style": 0.38,
    },
    {
        "id": "S08", "clip": "S08_office.mp4", "plate": "S08_office.jpg", "ss": 0.2, "dur": 7.5, "act": "unravel",
        "foley": [
            ("laptop-scissor-keyboard-typed-word.wav", 0.4, 0.44),
            ("laptop-scissor-keyboard-typed-word.wav", 2.0, 0.40),
            ("page_turn.mp3", 4.0, 0.30),
        ],
        "vo": "She steps inside as if nothing happened. [0.7s] Right on schedule.",
        "vo_delay": 0.80,
        "vo_speed": 0.80, "vo_stability": 0.38, "vo_style": 0.34,
    },
    {
        "id": "S09", "clip": "S09_glitch.mp4", "plate": "S09_glitch.jpg", "ss": 0.4, "dur": 8.8, "slowmo": 1.20, "act": "dread",
        "foley": [
            ("paper_tear.mp3", 1.0, 0.52),
            ("paper_crinkle.mp3", 3.4, 0.44),
            ("paper_tear.mp3", 6.8, 0.38),
        ],
        "vo": "Something is terribly wrong.",
        "vo_delay": 4.90,
        "vo_speed": 0.78, "vo_stability": 0.35, "vo_style": 0.42,
    },
    {
        "id": "S10", "clip": "S10_bed_reveal.mp4", "plate": "S10_bed_reveal.jpg", "ss": 0.6, "dur": 7.4, "act": "dread",
        "foley": [
            ("alarm_bell.mp3", 0.3, 0.22),
            ("clock_tick.mp3", 4.4, 0.38),
        ],
        "vo": "Because Maya... [0.75s] never left the bed.",
        "vo_delay": 1.45,
        "vo_speed": 0.76, "vo_stability": 0.34, "vo_style": 0.48,
    },
    {
        "id": "S11", "clip": "S11_melt.mp4", "plate": "S11_melt_start.jpg", "ss": 0.2, "dur": 7.0, "act": "dread",
        "foley": [
            ("rain-across-woven-reed-roofing-individual-drops-loop.wav", 0.0, 0.54),
            ("water-drops-from-spout.wav", 1.1, 0.44),
            ("paper_tear.mp3", 3.0, 0.56),
            ("paper_crinkle.mp3", 4.2, 0.62),
        ],
        "vo": None,
    },
    {
        "id": "S12", "clip": "S12_alarm_close.mp4", "alt_clip": "S01_clock.mp4", "crop_tight": True, "plate": "S12_alarm_close.jpg", "ss": 3.2, "dur": 2.2, "act": "dread",
        "foley": [("alarm_bell.mp3", 0.0, 0.74)],
        "vo": None,
    },
]


def probe_duration(path: Path) -> float:
    res = subprocess.run(
        ["ffmpeg", "-i", str(path)],
        capture_output=True, text=True,
    )
    for line in res.stderr.splitlines():
        if "Duration:" in line:
            part = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
            h, m, s = part.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 7.0


def build_placeholder_plate(shot_id: str, caption: str, act: str, out_png: Path):
    base = (44, 54, 76) if act == "dread" else (216, 198, 168)
    fg = (232, 232, 238) if act == "dread" else (42, 32, 24)
    img = make_watercolor_paper(1280, 720, base_rgb=base, dark_vignette=True, seed=abs(hash(shot_id)) % 9999)
    draw = ImageDraw.Draw(img)
    f1 = load_serif(42, bold=True)
    f2 = load_serif(26, italic=True)
    t1 = f"[{shot_id} · Awaiting Veo Plate]"
    b1 = draw.textbbox((0, 0), t1, font=f1)
    draw.text(((1280 - (b1[2] - b1[0])) // 2, 290), t1, font=f1, fill=fg)
    if caption:
        b2 = draw.textbbox((0, 0), caption, font=f2)
        draw.text(((1280 - (b2[2] - b2[0])) // 2, 360), caption, font=f2, fill=fg)
    img.save(out_png)


def has_audio_stream(path: Path) -> bool:
    res = subprocess.run(["ffmpeg", "-i", str(path)], capture_output=True, text=True)
    return "Audio:" in res.stderr


def normalize_shot(shot: dict, vo_text: str | None, out_mp4: Path, burn_subs: bool = False, clips_dir: Path | None = None, plates_dir: Path | None = None) -> tuple[float, str, Path | None]:
    """Normalize a Veo clip (or plate fallback) to 1280x720 24fps with Coraline eerie chiaroscuro grade.
    Preserves native Veo ambient audio into a matching WAV stem so the paper world sounds alive alongside the voice."""
    cdir = clips_dir or CLIPS_DIR
    pdir = plates_dir or PLATES_DIR
    clip_path = cdir / shot["clip"]
    if not clip_path.exists():
        clip_path = CLIPS_DIR / shot["clip"]
    if not clip_path.exists() and shot.get("alt_clip"):
        alt = cdir / shot["alt_clip"]
        if not alt.exists():
            alt = CLIPS_DIR / shot["alt_clip"]
        if alt.exists():
            clip_path = alt

    plate_path = pdir / shot["plate"]
    if not plate_path.exists():
        plate_path = PLATES_DIR / shot["plate"]
    act = shot["act"]
    clip_audio: Path | None = None
    # Coraline stop-motion color arc:
    # eerie_warm = deep moody shadows + slightly cool teal-slate shadow bias under warm lamp light
    # unravel    = warmth drains subtly, shadows deepen, slight uncanny cyan-blue tint creeps in
    # dread      = cold drained midnight slate-indigo with deep crushed shadows and heavy vignette
    if act == "eerie_warm":
        grade = "eq=contrast=1.10:saturation=0.92:brightness=-0.02,colorbalance=bs=0.05:gs=0.02:rs=-0.02:rh=0.03,vignette=angle=PI/4.5,unsharp=5:5:0.45:5:5:0.0,noise=alls=4:allf=t+u"
    elif act == "unravel":
        grade = "eq=contrast=1.12:saturation=0.76:brightness=-0.04,colorbalance=bs=0.08:bm=0.04:rs=-0.04,vignette=angle=PI/4.0,unsharp=5:5:0.48:5:5:0.0,noise=alls=5:allf=t+u"
    else:
        grade = "eq=contrast=1.15:saturation=0.48:brightness=-0.05,colorbalance=bs=0.10:bm=0.06:rs=-0.06,vignette=angle=PI/3.5,unsharp=5:5:0.50:5:5:0.0,noise=alls=6:allf=t+u"

    if clip_path.exists():
        raw_dur = probe_duration(clip_path)
        ss_val = float(shot.get("ss", 0.0))
        if ss_val >= raw_dur - 1.5:
            ss_val = 0.0
        start_ss = ["-ss", f"{ss_val:.2f}"] if ss_val > 0 else []
        slowmo = float(shot.get("slowmo", 1.0))
        eff_avail = (raw_dur - ss_val - 0.1) * slowmo
        if shot.get("crop_tight") and clip_path.name == "S01_clock.mp4":
            dur = min(shot["dur"], max(2.0, eff_avail))
            crop_vf = "crop=iw*0.58:ih*0.58:0:ih*0.02,scale=1280:720,fps=24"
        else:
            dur = min(shot["dur"], max(2.8, eff_avail))
            slow_prefix = f"setpts={slowmo:.3f}*PTS," if slowmo > 1.01 else ""
            crop_vf = f"{slow_prefix}scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,fps=24"
        status = f"VEO ({clip_path.name})"
        vf = f"{crop_vf},{grade}"
        subprocess.run([
            "ffmpeg", "-y", *start_ss, "-i", str(clip_path), "-t", f"{dur:.2f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-an",
            str(out_mp4),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Preserve native Veo ambient sound (time-matched for slowmo!) so it plays alongside Lily's narration
        if has_audio_stream(clip_path):
            aud_out = out_mp4.with_name(f"{shot['id']}_native.wav")
            atempo = f"atempo={1.0/slowmo:.4f}," if slowmo > 1.01 else ""
            af = f"{atempo}atrim=0:{dur:.2f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo"
            subprocess.run([
                "ffmpeg", "-y", *start_ss, "-i", str(clip_path), "-t", f"{dur:.2f}",
                "-vn", "-af", af, "-c:a", "pcm_s16le", str(aud_out),
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if aud_out.exists() and aud_out.stat().st_size > 2000:
                clip_audio = aud_out
    elif plate_path.exists():
        dur = min(shot["dur"], 5.2)
        status = f"PLATE ({plate_path.name})"
        tmp = WORK_DIR / f"{shot['id']}_plate_raw.mp4"
        image_to_clip(plate_path, tmp, duration=dur, fade_in=0.0, fade_out=0.0, zoom=True)
        subprocess.run([
            "ffmpeg", "-y", "-i", str(tmp),
            "-vf", grade,
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-an",
            str(out_mp4),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        dur = 4.2
        status = "PENDING_PLACEHOLDER"
        ph = WORK_DIR / f"{shot['id']}_ph.png"
        build_placeholder_plate(shot["id"], vo_text or shot["id"], act, ph)
        image_to_clip(ph, out_mp4, duration=dur, fade_in=0.0, fade_out=0.0, zoom=True)

    # Burn crisp cinema serif subtitle on bottom dark gradient if vo_text present
    if burn_subs and vo_text:
        sub_out = out_mp4.with_name(out_mp4.stem + "_sub.mp4")
        safe_txt = (
            vo_text.replace("\\", "\\\\")
            .replace(":", "\\:")
            .replace("'", "\u2019")
            .replace(",", "\\,")
        )
        font_file = "C\\:/Windows/Fonts/georgia.ttf" if os.name == "nt" else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
        # Clean floating cinema serif subtitle (no boxy gray rectangle bar!) with crisp dark drop shadow
        fade_expr = f"if(lt(t,0.30),0,if(lt(t,0.55),(t-0.30)/0.25,if(lt(t,{dur-0.55:.2f}),1,if(lt(t,{dur-0.25:.2f}),({dur-0.25:.2f}-t)/0.30,0))))"
        drawtext = (
            f"drawtext=fontfile='{font_file}':text='{safe_txt}':"
            f"fontcolor=0xFBF4E4:fontsize=30:x=(w-text_w)/2:y=h-62:"
            f"borderw=2:bordercolor=black@0.75:shadowcolor=black@0.92:shadowx=0:shadowy=3:alpha='{fade_expr}'"
        )
        subprocess.run([
            "ffmpeg", "-y", "-i", str(out_mp4),
            "-vf", drawtext,
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-an",
            str(sub_out),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sub_out.replace(out_mp4)

    return dur, status, clip_audio


def build_audio_master(timeline: list[dict], total_dur: float, dread_start: float, hard_cut_t: float, out_m4a: Path):
    """Mix real CC0 foley + antique music box (cuts dead silent at dread turn!) + narrator VO into -14 LUFS master."""
    inputs = ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={total_dur:.2f}"]
    n_inputs = 1
    filters = []
    mix_labels = ["[0:a]"]

    def add_stem(path: Path) -> int:
        nonlocal n_inputs
        idx = n_inputs
        inputs.extend(["-i", str(path)])
        n_inputs += 1
        return idx

    # 1. Eerie antique music box across Acts 1-2 (plays softly alongside Lily's voice, cuts dead silent at S09 dread turn!)
    mbox = AUDIO_DIR / "music_box.mp3"
    if mbox.exists() and dread_start > 4.0:
        idx = add_stem(mbox)
        mbox_start_s = 2.0
        mbox_dur = max(2.0, dread_start - mbox_start_s - 0.15)
        filters.append(
            f"[{idx}:a]aloop=loop=-1:size=2e+09,atrim=0:{mbox_dur:.2f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,highpass=f=120,volume=0.22,"
            f"afade=t=in:st=0:d=1.4,afade=t=out:st={max(0.1, mbox_dur - 0.9):.2f}:d=0.9,"
            f"adelay={int(mbox_start_s * 1000)}|{int(mbox_start_s * 1000)}[score_warm]"
        )
        mix_labels.append("[score_warm]")

    # 2. Scene-locked native Veo ambient audio + Lumina/CC0 foley + narrator VO
    f_idx = 0
    for seg in timeline:
        t0 = seg["start"]
        seg_dur = seg["dur"]
        clip_aud = seg.get("clip_audio")
        if clip_aud and Path(clip_aud).exists():
            idx = add_stem(Path(clip_aud))
            delay_ms = int(round(t0 * 1000))
            lbl = f"[nat{f_idx}]"
            f_idx += 1
            nat_vol = 0.65 if seg["id"] in ("S01", "S09", "S11", "S12") else 0.45
            filters.append(
                f"[{idx}:a]atrim=0:{seg_dur:.2f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo,highpass=f=80,volume={nat_vol:.2f},"
                f"afade=t=in:st=0:d=0.14,afade=t=out:st={max(0.05, seg_dur - 0.18):.2f}:d=0.18,"
                f"adelay={delay_ms}|{delay_ms}{lbl}"
            )
            mix_labels.append(lbl)
        for fname, rel_t, vol in seg.get("foley", []):
            fpath = AUDIO_DIR / fname
            if not fpath.exists():
                continue
            idx = add_stem(fpath)
            delay_ms = int(round((t0 + rel_t) * 1000))
            clip_len = max(0.5, min(seg_dur - rel_t + 0.3, hard_cut_t - (t0 + rel_t)))
            if clip_len <= 0.25:
                continue
            lbl = f"[f{f_idx}]"
            f_idx += 1
            filters.append(
                f"[{idx}:a]atrim=0:{clip_len:.2f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo,highpass=f=150,volume={vol:.2f},"
                f"afade=t=in:st=0:d=0.12,afade=t=out:st={max(0.05, clip_len - 0.28):.2f}:d=0.28,"
                f"adelay={delay_ms}|{delay_ms}{lbl}"
            )
            mix_labels.append(lbl)

        vo_path = seg.get("vo_audio")
        if vo_path and Path(vo_path).exists():
            idx = add_stem(Path(vo_path))
            vo_delay = float(seg.get("vo_delay", 0.65))
            vo_raw_dur = probe_duration(Path(vo_path))
            max_vo = max(0.8, seg_dur - vo_delay - 0.22)
            # If the line is close to the cut, shift start slightly earlier so it never bleeds past the cut
            if vo_raw_dur > max_vo and vo_delay > 0.35:
                vo_delay = max(0.25, seg_dur - vo_raw_dur - 0.25)
                max_vo = max(0.8, seg_dur - vo_delay - 0.15)
            eff_vo = min(vo_raw_dur, max_vo)
            delay_ms = int(round((t0 + vo_delay) * 1000))
            lbl = f"[vo{f_idx}]"
            f_idx += 1
            print(f"    [vo-sync] {seg['id']}: delay={vo_delay:.2f}s vo={vo_raw_dur:.2f}s / seg={seg_dur:.2f}s", flush=True)
            filters.append(
                f"[{idx}:a]atrim=0:{eff_vo:.2f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,"
                f"afade=t=out:st={max(0.1, eff_vo - 0.12):.2f}:d=0.12,"
                f"volume=1.18,adelay={delay_ms}|{delay_ms}{lbl}"
            )
            mix_labels.append(lbl)

    if len(mix_labels) == 1:
        subprocess.run([
            "ffmpeg", "-y", *inputs, "-c:a", "aac", "-b:a", "192k", str(out_m4a),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return

    fc = ";".join(filters) + (";" if filters else "") + (
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
        f"atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9[out]"
    )
    subprocess.run(
        ["ffmpeg", "-y", *inputs, "-filter_complex", fc, "-map", "[out]", "-c:a", "aac", "-ar", "48000", "-b:a", "192k", str(out_m4a)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def render_vertical_9x16(src_16x9: Path, out_9x16: Path):
    """Create a 720x1280 9:16 social cut: full 16:9 picture centered over a soft blurred gouache background."""
    vf = (
        "split[bg][fg];"
        "[bg]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=24:4,eq=brightness=-0.12:saturation=0.85[bgb];"
        "[fg]scale=720:-2[fgc];"
        "[bgb][fgc]overlay=(W-w)/2:(H-h)/2"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", str(src_16x9),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart",
        str(out_9x16),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", type=str, default=str(VENTURE / "app" / "data" / "sample-script.json"))
    ap.add_argument("--date", type=str, default=dt.datetime.now().strftime("%A · %B %d"))
    ap.add_argument("--snoozes", type=int, default=4)
    ap.add_argument("--wake-time", type=str, default="08:47 AM")
    ap.add_argument("--edition", choices=list(EDITIONS.keys()), default="full", help="Daily scene-order edition for day-to-day variety")
    ap.add_argument("--only-available", action="store_true", help="Only assemble shots that have real Veo clips or plates (skip placeholders)")
    ap.add_argument("--burn-subs", action="store_true", help="Optionally burn subtitles (off by default — narrator explains!)")
    ap.add_argument("--with-cards", action="store_true", help="Optionally include opening/mid title cards (off by default — pure cinema!)")
    ap.add_argument("--sapi", action="store_true", help="Enable offline Windows SAPI fallback if ElevenLabs key is absent")
    ap.add_argument("--clips-dir", type=str, default="", help="Optional custom BYOK clips directory (overrides matching clips without touching defaults)")
    ap.add_argument("--plates-dir", type=str, default="", help="Optional custom BYOK plates directory")
    ap.add_argument("--out-name", type=str, default="maya_wakeup", help="Output filename stem (e.g. maya_wakeup -> maya_wakeup_16x9.mp4)")
    ap.add_argument("--no-vertical", action="store_true")
    args = ap.parse_args()

    custom_clips = Path(args.clips_dir) if args.clips_dir else None
    custom_plates = Path(args.plates_dir) if args.plates_dir else None

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    script = json.loads(Path(args.script).read_text(encoding="utf-8"))
    title = script.get("title", "Maya's Perfect Morning, Allegedly")
    hero_name = script.get("hero", "Maya")
    final_line = script.get("final_line", "Four snoozes. Standup is at 9:00. Get your ass up, Maya.")

    # Map live VO lines from script.json onto our 12 storyboard shots when available
    script_vos = [s.get("vo") for s in script.get("scenes", []) if s.get("kind") not in ("message",)]

    print(f"=== Assembling '{title}' ({args.date}) ===", flush=True)
    segments = []
    timeline = []
    cursor = 0.0

    # Pure unbroken cinema opening by default (no writeup card; optional --with-cards restores it)
    if args.with_cards:
        open_mp4 = WORK_DIR / "00_opening.mp4"
        render_opening_card(f"{args.date} · 05:30", title, open_mp4, duration=3.2)
        segments.append(open_mp4)
        timeline.append({"id": "OPEN", "start": cursor, "dur": 3.2, "foley": [("page_turn.mp3", 0.3, 0.36)]})
        cursor += 3.2

    dread_start = cursor
    dread_marked = False
    vo_dir = WORK_DIR / "vo"

    allowed_ids = set(EDITIONS[args.edition])
    for i, shot in enumerate(SHOTS):
        if shot["id"] not in allowed_ids:
            continue
        has_real = (CLIPS_DIR / shot["clip"]).exists() or (shot.get("alt_clip") and (CLIPS_DIR / shot["alt_clip"]).exists()) or (PLATES_DIR / shot["plate"]).exists()
        if args.only_available and not has_real:
            continue

        if args.with_cards and shot["id"] == "S10":
            slip_mp4 = WORK_DIR / "09b_snooze_slip.mp4"
            render_snooze_slip(args.snoozes, args.wake_time, slip_mp4, duration=2.2)
            segments.append(slip_mp4)
            timeline.append({"id": "SLIP", "start": cursor, "dur": 2.2, "foley": [("paper_crinkle.mp3", 0.2, 0.45)]})
            cursor += 2.2

        if shot["act"] == "dread" and not dread_marked:
            dread_start = cursor
            dread_marked = True

        # Spare Coraline-style narrator line personalized for today's hero
        vo_txt = shot["vo"].replace("Maya", hero_name) if shot["vo"] else None

        vo_audio = synthesize_line(
            vo_txt, vo_dir, shot["id"], allow_offline_sapi=args.sapi,
            speed=float(shot.get("vo_speed", 0.85)),
            stability=float(shot.get("vo_stability", 0.42)),
            style=float(shot.get("vo_style", 0.30)),
        ) if vo_txt else None
        seg_mp4 = WORK_DIR / f"{shot['id']}.mp4"
        dur, status, clip_audio = normalize_shot(shot, vo_txt, seg_mp4, burn_subs=args.burn_subs, clips_dir=custom_clips, plates_dir=custom_plates)
        print(f"  {shot['id']}: {dur:4.2f}s  [{status}]", flush=True)
        segments.append(seg_mp4)
        timeline.append({
            "id": shot["id"], "start": cursor, "dur": dur,
            "foley": shot["foley"], "clip_audio": clip_audio, "vo_audio": vo_audio,
            "vo_delay": shot.get("vo_delay", 0.65),
        })
        cursor += dur

    hard_cut_t = cursor

    # Final hard cut to pure black + blunt daily wake-up line (with real dramatic halts!)
    end_mp4 = WORK_DIR / "99_final_line.mp4"
    end_vo_text = final_line.replace(". ", ". [halt] ").replace(":00", "")
    end_vo = synthesize_line(end_vo_text, vo_dir, "FINAL", allow_offline_sapi=args.sapi, speed=0.83, stability=0.40, style=0.38)
    end_dur = max(6.4, (probe_duration(end_vo) + 1.6) if end_vo and end_vo.exists() else 5.8)
    render_final_line_card(final_line, args.date, end_mp4, duration=end_dur)
    segments.append(end_mp4)
    timeline.append({"id": "FINAL", "start": cursor, "dur": end_dur, "foley": [], "vo_audio": end_vo, "vo_delay": 0.70})
    cursor += end_dur

    # Re-encode cleanly across concat boundaries (NEVER -c copy across mixed H.264 SPS/PPS/timebases — breaks browser <video>!)
    concat_txt = WORK_DIR / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in segments), encoding="utf-8")

    # Mix master audio
    audio_m4a = WORK_DIR / "audio_master.m4a"
    build_audio_master(timeline, cursor, dread_start, hard_cut_t, audio_m4a)

    # Mux & cleanly encode final 16:9 master with universal browser/mobile H.264 compatibility
    out_16x9 = OUT_DIR / f"{args.out_name}_16x9.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-i", str(audio_m4a),
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", "scale=1280:720,fps=24,format=yuv420p",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart",
        str(out_16x9),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"\n16:9 Master ready -> {out_16x9} ({cursor:.1f}s)", flush=True)

    # Render 9:16 vertical cut
    if not args.no_vertical:
        out_9x16 = OUT_DIR / f"{args.out_name}_9x16.mp4"
        render_vertical_9x16(out_16x9, out_9x16)
        print(f"9:16 Social ready -> {out_9x16}", flush=True)

    # Write build manifest for Sprite player & submission verification
    manifest = {
        "title": title,
        "date": args.date,
        "snoozes": args.snoozes,
        "final_line": final_line,
        "duration_s": round(cursor, 2),
        "video_16x9": out_16x9.name,
        "video_9x16": f"{args.out_name}_9x16.mp4" if not args.no_vertical else None,
        "shots": [{"id": s["id"], "start": round(s["start"], 2), "dur": round(s["dur"], 2)} for s in timeline],
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
