"""Render the silent opening film shown in the README.

The wave, the exploded view and the reassembly use the shots of the complete
cart film. The panel carries every word, so the holds follow reading time and
no speech model is needed. A slow turn around the finished robot closes it.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import subprocess as sp
import tempfile

import art
from film import picture
from frames import path_for, render
from story import FPS, HEIGHT, WIDTH, MAT, Section, Shot, frames, script, shots

# Whole-step lengths in seconds. Movement is never cut or sped up to fit.
READ = {"o.intro": 0, "o.explode": 8, "o.done": 8.6}


def closing(first):
    turn = Shot(dict(key="cart", id="o.intro", still=True, plain=True, view="frontLeft", pad=1.04, frame=MAT),
                "Finished robot", motion=frames(3.9), pre=frames(.2), post=frames(2.4),
                orbit=(-.62, .4), kind="hero")
    return {**first, "id": "o.close", "title": "Finished robot", "verify": False}, [turn]


def sections():
    film = script()["productions"]["cart"]
    steps = {s["id"]: s for s in film["steps"]}
    plan = [(steps[name], shots(steps[name]), length) for name, length in READ.items()]
    plan.append((*closing(steps["o.intro"]), 0))
    result = []
    for step, views, length in plan:
        for v in views:
            if not v.motion:
                v.post += max(0, frames(1.62) - v.length)
        section = Section(step, result[-1].end if result else 0, views)
        views[-1].post += max(0, frames(length) - section.length)
        result.append(section)
    return film, result


def encode(film, parts, out, crf, preset):
    count = parts[-1].end
    keys = ",".join(f"{s.start * 1000 // FPS / 1000:.3f}" for s in parts)
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "warning", "-y", "-f", "nut", "-i", "pipe:0", "-an",
               "-vf", "scale=flags=lanczos+accurate_rnd+full_chroma_int:out_color_matrix=bt709:out_range=limited,"
               f"format=yuv420p,setsar=1,fps=fps={FPS}:round=near",
               "-c:v", "libx264", "-profile:v", "high", "-level:v", "5.0", "-preset", preset, "-crf", str(crf),
               "-force_key_frames", keys, "-g", str(FPS * 30), "-x264-params", "aq-mode=3:deblock=-1,-1:ref=4",
               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
               "-metadata", "title=XLeRobot 0.4.0", "-metadata", "artist=Lennart Rudolph",
               "-metadata", "comment=Unofficial two-wheel assembly guide. See NOTICE for credits.",
               "-movflags", "+faststart", str(out)]
    with sp.Popen(command, stdin=sp.PIPE) as encoder:
        try:
            picture(encoder.stdin, film, parts, count)
        finally:
            encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("FFmpeg failed")


def verify(path, parts):
    from verify_release import decode, require
    count = parts[-1].end
    info = json.loads(sp.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)]))
    require(len(info["streams"]) == 1, "The opening has one picture track and no sound")
    v = info["streams"][0]
    require((v["width"], v["height"], v["codec_name"], v["pix_fmt"], v["color_space"], v["avg_frame_rate"],
             int(v["nb_frames"])) == (WIDTH, HEIGHT, "h264", "yuv420p", "bt709", f"{FPS}/1", count), "Picture format")
    plan = []
    for s in parts:
        cuts = [s.start]
        for shot in s.shots:
            cuts.append(cuts[-1] + shot.length)
        plan.append({"id": s.step["id"], "number": s.step["number"], "cuts": cuts})
    views = decode(path, plan, FPS, 0, count, None)
    print(f"{path}  {count / FPS:.1f} s  {count:,} frames  {views} views  {path.stat().st_size / 2**20:.2f} MiB")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("build/review/hello.mp4"))
    parser.add_argument("--crf", type=float, default=17)
    parser.add_argument("--preset", default="slow")
    parser.add_argument("--plan", action="store_true", help="print the cuts without rendering")
    parser.add_argument("--check", action="store_true", help="decode and check an existing file")
    args = parser.parse_args()
    film, parts = sections()
    for s in parts:
        print(f"{s.start / FPS:5.1f} s  {s.step['title']}: " + ", ".join(f"{v.title} {v.length / FPS:.1f}" for v in s.shots))
    print(f"{parts[-1].end / FPS:5.1f} s  end")
    if args.plan:
        return
    if not args.check:
        render({path_for(req): req for s in parts for v in s.shots for req, _ in v.poses()})
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as scratch:
            draft = Path(scratch) / "opening.mp4"
            encode(film, parts, draft, args.crf, args.preset)
            verify(draft, parts)
            draft.replace(args.out)
    else:
        verify(args.out, parts)


if __name__ == "__main__":
    main()
