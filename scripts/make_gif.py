"""Build a demo GIF from a run's CUA screenshots, captioned with the steps from trace.jsonl.

Usage: uv run python scripts/make_gif.py runs/<run_id> examples/task_02/demo.gif
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

CAPTION_HEIGHT = 64
MARGIN = 24
STEP_MS = 1400
VERDICT_MS = 2600
FONT = ImageFont.load_default(size=16)
SMALL = ImageFont.load_default(size=14)


def describe(step: dict) -> str:
    action = step["action"]
    if action == "click":
        return f"click [{step['mark']}]"
    if action == "type":
        return f"type [{step['mark']}] {step['text']!r}"
    if action == "press":
        return f"press {step['key']}"
    return "verdict: PASSED" if action == "done" else "verdict: FAILED"


def content_box(images: list[Image.Image]) -> tuple[int, int, int, int]:
    """Union of the non-white areas of all frames, plus a margin."""
    boxes = []
    for image in images:
        background = Image.new("RGB", image.size, (255, 255, 255))
        box = ImageChops.difference(image, background).getbbox()
        if box:
            boxes.append(box)
    left = max(0, min(b[0] for b in boxes) - MARGIN)
    top = max(0, min(b[1] for b in boxes) - MARGIN)
    right = min(images[0].width, max(b[2] for b in boxes) + MARGIN)
    bottom = min(images[0].height, max(b[3] for b in boxes) + MARGIN)
    return left, top, right, bottom


def main() -> None:
    run_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    events = [
        json.loads(line) for line in (run_dir / "trace.jsonl").read_text().splitlines()
    ]
    steps = [e["data"] for e in events if e["type"] == "cua_step"]
    goals = list(dict.fromkeys(s["goal"] for s in steps))

    images = [Image.open(run_dir / s["screenshot"]).convert("RGB") for s in steps]
    box = content_box(images)
    frames, durations = [], []
    for step, image in zip(steps, images, strict=True):
        shot = image.crop(box)
        frame = Image.new(
            "RGB", (shot.width, shot.height + CAPTION_HEIGHT), (255, 255, 255)
        )
        frame.paste(shot, (0, CAPTION_HEIGHT))
        draw = ImageDraw.Draw(frame)
        draw.rectangle([0, 0, frame.width, CAPTION_HEIGHT], fill=(28, 32, 40))
        index = goals.index(step["goal"]) + 1
        title = f"UI check {index}/{len(goals)}: {step['goal']}"
        while draw.textlength(title, font=FONT) > frame.width - 24:
            title = title[:-4].rstrip() + "..."
        draw.text((12, 10), title, fill=(255, 255, 255), font=FONT)
        verdict = step["action"] in ("done", "fail")
        color = {"done": (90, 220, 120), "fail": (255, 110, 110)}.get(
            step["action"], (200, 200, 200)
        )
        draw.text(
            (12, 36), f"step {step['step']}: {describe(step)}", fill=color, font=SMALL
        )
        frames.append(frame)
        durations.append(VERDICT_MS if verdict else STEP_MS)

    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        out, save_all=True, append_images=frames[1:], duration=durations, loop=0
    )
    print(f"wrote {out} ({len(frames)} frames, {out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
