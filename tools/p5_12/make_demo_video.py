#!/usr/bin/env python3
"""P5.12: build the private simulator demo video from recorded command output.

Usage: make_demo_video.py SPEC.json CAPTURE_DIR WORKSPACE OUT_DIR

Inputs are the timed.py captures (JSONL: one record per output line with its
wall-clock offset) and the waveform SVGs that the judge demo rendered from
the captured GPIO transcript. Nothing shown is typed by hand except the
captions, which are the narration script. Each replayed terminal scene is
time-compressed; the frame states the real duration and the shown duration.

Tools: ImageMagick `convert` (text and line drawing; the SVGs hold only
rect/line/polyline/text, converted here to MVG draw commands) and FFmpeg
(libx264). No audio track is produced.
Outputs: demo.mp4, demo.srt, TRANSCRIPT.md, NARRATION.md, SOURCES.json.
"""
import hashlib, json, re, subprocess, sys
from pathlib import Path
from xml.etree import ElementTree

W, H, FPS = 1280, 720, 25
MONO = "DejaVu-Sans-Mono"
SANS = "DejaVu-Sans"
BANNER = "BIO simulator (bio-sim RTL in Verilator)  |  not BaoChip hardware, not a board, not silicon"
COLS = 148


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def wrap(text, width):
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            if len(line) + len(word) + 1 > width:
                out.append(line); line = word
            else:
                line = (line + " " + word).strip()
        out.append(line)
    return out


def capture(path):
    recs = [json.loads(l) for l in Path(path).read_text().splitlines()]
    return recs[0], [r for r in recs if "line" in r], recs[-1]


def svg_to_mvg(svg, x0, y0, scale):
    cmds = []
    for el in ElementTree.parse(svg).getroot():
        tag = el.tag.split("}")[1]
        a = el.attrib
        if tag == "line":
            cmds.append("stroke '%s' stroke-width 1 line %.1f,%.1f %.1f,%.1f" % (
                a.get("stroke", "#000"), x0 + float(a["x1"]) * scale, y0 + float(a["y1"]) * scale,
                x0 + float(a["x2"]) * scale, y0 + float(a["y2"]) * scale))
        elif tag == "polyline":
            pts = " ".join("%.1f,%.1f" % (x0 + float(p.split(",")[0]) * scale, y0 + float(p.split(",")[1]) * scale)
                           for p in a["points"].split())
            cmds.append("fill none stroke '%s' stroke-width 2 polyline %s" % (a.get("stroke", "#000"), pts))
        elif tag == "text":
            size = float(a.get("font-size", 12)) * scale
            x = x0 + float(a["x"]) * scale
            text = (el.text or "").replace("\\", "").replace("'", "")
            if a.get("text-anchor") == "middle":
                x -= len(text) * size * 0.28
            cmds.append("stroke none fill '%s' font-size %.1f text %.1f,%.1f '%s'" % (
                a.get("fill", "#000"), size, x, y0 + float(a["y"]) * scale, text))
    return cmds


def frame(path, title, body, caption, note="", svg=None):
    """One 1280x720 PNG: banner, scene title, body (monospace lines), caption."""
    args = ["convert", "-size", f"{W}x{H}", "xc:#0e1217",
            "-fill", "#7a1f1f", "-draw", f"rectangle 0,0 {W},34",
            "-fill", "#ffffff", "-font", SANS, "-pointsize", "17", "-annotate", "+14+23", BANNER,
            "-fill", "#8fd3ff", "-pointsize", "24", "-annotate", "+14+70", title]
    if note:
        args += ["-fill", "#ffcf6b", "-pointsize", "14", "-annotate", "+14+94", note]
    y = 120
    if svg:
        scale = (W - 40) / float(ElementTree.parse(svg).getroot().attrib["width"])
        height = float(ElementTree.parse(svg).getroot().attrib["height"]) * scale
        mvg = "\n".join(svg_to_mvg(svg, 20, y, scale))
        args += ["-fill", "#ffffff", "-draw", f"rectangle 20,{y} {W - 20},{int(y + height)}",
                 "-font", SANS, "-draw", mvg]
        y = int(y + height) + 24
    if body:
        txt = "\n".join(l[:COLS].replace("\\", "/").replace("%", "%%") for l in body)
        args += ["-fill", "#d6dde6", "-font", MONO, "-pointsize", "14", "-interline-spacing", "3",
                 "-annotate", f"+14+{y}", txt]
    cap = "\n".join(wrap(caption, 110)).replace("%", "%%")
    args += ["-fill", "#1b2430", "-draw", f"rectangle 0,{H - 96} {W},{H}",
             "-fill", "#ffffff", "-font", SANS, "-pointsize", "19", "-interline-spacing", "4",
             "-annotate", f"+14+{H - 68}", cap, str(path)]
    subprocess.run(args, check=True)


def srt_time(t):
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def main():
    spec_path, cap_dir, ws, out = (Path(p) for p in sys.argv[1:5])
    spec = json.loads(spec_path.read_text())
    frames = out / "frames"; frames.mkdir(parents=True)
    concat, srt, transcript, sources, t = [], [], [], {}, 0.0
    for n, sc in enumerate(spec["scenes"], 1):
        note, pages, svg = "", [[]], None
        if "capture" in sc:
            src = cap_dir / sc["capture"]
            head, lines, tail = capture(src)
            sources[sc["capture"]] = {"sha256": sha(src), "cmd": head["cmd"], "start_utc": head["start_utc"],
                                      "rc": tail["rc"], "real_seconds": tail["seconds"]}
            keep = [r for r in lines if re.search(sc["match"], r["line"])]
            if sc.get("cut"):
                keep = [dict(r, line=re.sub(sc["cut"], sc.get("cut_to", ""), r["line"])) for r in keep]
            if not keep:
                raise SystemExit(f"scene {n}: no captured line matches {sc['match']!r}")
            shown = [r["line"] for r in keep]
            if sc.get("split"):   # P5.13: break long lines at a pattern; continuation lines are indented
                shown = [("    " if k else "") + part for line in shown
                         for k, part in enumerate(re.split(sc["split"], line))]
            steps = min(sc.get("steps", 6), len(shown))
            pages = [shown[: max(1, round(len(shown) * (k + 1) / steps))] for k in range(steps)]
            pages = [["$ " + " ".join(head["cmd"])] + p for p in pages]
            note = ("Replay of recorded output (%d of %d lines shown, long columns cut). Time-compressed: "
                    "real run %.0f s, shown %.0f s. Exit code %d."
                    % (len(shown), len(lines), tail["seconds"], sc["seconds"], tail["rc"]))
        elif "text" in sc:
            pages = [sc["text"]]
        if "svg" in sc:
            found = sorted(ws.glob(sc["svg"]))
            if not found:
                raise SystemExit(f"scene {n}: no waveform matches {sc['svg']}")
            svg = found[-1]
            sources[sc["svg"]] = {"sha256": sha(svg), "file": svg.relative_to(ws).as_posix()}
            note = (note + "  " if note else "") + "Waveform: rendered by the judge demo from the captured GPIO transcript."
        per = sc["seconds"] / len(pages)
        for k, body in enumerate(pages):
            png = frames / f"s{n:02d}_{k:02d}.png"
            frame(png, f"{n}. {sc['title']}", body, sc["caption"], note, svg)
            concat += [f"file '{png.resolve()}'", f"duration {per:.3f}"]
        srt.append(f"{n}\n{srt_time(t)} --> {srt_time(t + sc['seconds'])}\n" + "\n".join(wrap(sc["caption"], 60)) + "\n")
        transcript.append(f"| {n} | {srt_time(t)[3:8]} | {sc['title']} | {sc['caption']} | {note or 'authored slide'} |")
        t += sc["seconds"]
    concat.append(concat[-2])
    (out / "concat.txt").write_text("\n".join(concat) + "\n")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(out / "concat.txt"),
                    "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-movflags", "+faststart", str(out / "demo.mp4")], check=True)
    (out / "demo.srt").write_text("\n".join(srt))
    (out / "NARRATION.md").write_text("# Narration script (also the captions)\n\n" + "\n\n".join(
        f"**{n}. {sc['title']}** ({sc['seconds']} s)\n\n{sc['caption']}" for n, sc in enumerate(spec["scenes"], 1)) + "\n")
    (out / "TRANSCRIPT.md").write_text(
        "# Demo video transcript\n\nSilent video; captions are burned in and also in `demo.srt`.\n"
        f"Total length {t:.0f} s. Every frame carries the banner: {BANNER}\n\n"
        "| # | Start | Scene | Caption | On-screen source |\n|---|---|---|---|---|\n" + "\n".join(transcript) + "\n")
    (out / "SOURCES.json").write_text(json.dumps({"spec_sha256": sha(spec_path), "seconds": t, "sources": sources}, indent=1) + "\n")
    print(f"seconds={t:.0f} video_sha256={sha(out / 'demo.mp4')}")


if __name__ == "__main__":
    main()
