#!/usr/bin/env python3
"""Render examples/demo-output.txt into an animated GIF.

The demo text is real output - `examples/record-demo.sh` produces it by
feeding a recorded payload through the real export hook and the real CLI.
This script only types it out; it never invents a line.

    python examples/record-demo-gif.py

Needs Pillow. Writes examples/demo.gif next to this file.
"""
import os
import sys

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.exit("this script needs Pillow: pip install pillow")

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "demo-output.txt")
OUT = os.path.join(HERE, "demo.gif")

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\CascadiaMono.ttf",
    r"C:\Windows\Fonts\consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
]
FONT_SIZE = 13
CHARS_PER_FRAME = 6
FRAME_MS = 55
HOLD_TAIL_FRAMES = 36  # 2s at 45ms

BG = (18, 20, 24)
BAR = (30, 33, 39)
FG = (208, 214, 222)
DIM = (110, 118, 130)
GREEN = (126, 199, 122)
PROMPT = (114, 159, 214)
CURSOR = (208, 214, 222)


def pick_font():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, FONT_SIZE)
    return ImageFont.load_default()


def load_lines():
    with open(SRC, "r", encoding="utf-8") as fh:
        raw = fh.read().splitlines()
    # Drop the two meta header lines - they talk about the recording, not
    # about the tool.
    lines = [ln for ln in raw if not ln.startswith("#")]
    return [ln for ln in lines if ln.strip()]


def main():
    if not os.path.exists(SRC):
        sys.exit("missing %s - run 'bash examples/record-demo.sh' first" % SRC)

    font = pick_font()
    probe = Image.new("RGB", (10, 10))
    d = ImageDraw.Draw(probe)
    cw = d.textlength("M", font=font)
    ch = FONT_SIZE + 6
    lh = int(ch * 1.35)

    lines = load_lines()
    cols = max((len(ln) for ln in lines), default=40) + 2
    pad = 18
    bar = 34
    width = int(cw * cols) + pad * 2
    height = bar + pad * 2 + lh * len(lines)

    def new_frame():
        img = Image.new("RGB", (width, height), BG)
        dr = ImageDraw.Draw(img)
        dr.rectangle([0, 0, width, bar], fill=BAR)
        dr.text((pad, 8), "x-migrate  -  examples/demo-hook.mjs  +  xm.py", font=font, fill=DIM)
        dots = ((255, 95, 86), (39, 201, 63), (255, 189, 46))
        x = width - pad - (len(dots) - 1) * 18 - 6
        for colour in dots:
            dr.ellipse([x, bar // 2 - 6, x + 12, bar // 2 + 6], fill=colour)
            x += 18
        return img, dr

    # A frame is (lines already fully drawn, current typing buffer).
    frames = []
    drawn = []
    typed = ""

    def snapshot(cursor_on):
        img, dr = new_frame()
        y = bar + pad
        for ln in drawn:
            colour = PROMPT if ln.startswith("$") else FG
            dr.text((pad, y), ln, font=font, fill=colour)
            y += lh
        if typed:
            colour = PROMPT if typed.startswith("$") else FG
            dr.text((pad, y), typed, font=font, fill=colour)
            y += lh
        if cursor_on:
            dr.rectangle([pad, y, pad + cw * 0.6, y + ch - 2], fill=CURSOR)
        return img

    for ln in lines:
        if ln.startswith("$"):
            # Type the command out.
            for i in range(len(ln) + 1):
                typed = ln[:i]
                frames.append(snapshot(i % 6 < 3))
            typed = ""
            drawn.append(ln)
            frames.append(snapshot(True))
        else:
            drawn.append(ln)
            frames.append(snapshot(True))

    for i in range(HOLD_TAIL_FRAMES):
        frames.append(snapshot(i % 6 < 3))

    # One shared palette keeps the file small and stops colours flickering
    # between frames (per-frame adaptive palettes do exactly that).
    master = frames[-1].quantize(colors=64, method=Image.Quantize.MEDIANCUT)
    palette = master.getpalette()[: 64 * 3]
    quantised = [f.quantize(palette=master, dither=Image.Dither.NONE) for f in frames]

    quantised[0].save(
        OUT,
        save_all=True,
        append_images=quantised[1:],
        duration=FRAME_MS,
        loop=0,
        optimize=True,
    )
    print("wrote %s (%d frames, %.1f KB)" % (OUT, len(quantised), os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
