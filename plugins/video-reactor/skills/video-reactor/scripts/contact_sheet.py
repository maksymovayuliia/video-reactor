"""Contact sheet: frames of a video in a labelled grid, for Claude to LOOK at before calling a video done.

usage:
  python3 contact_sheet.py video.mp4 sheet.jpg [--every 4 | --count 9] [--at 1.5,7.2,...] [--cols 6] [--width 240]

Default: one frame every 4 s. --count N spreads N frames evenly (9 = the 3x3 check before a full render),
--at takes exact times (e.g. every title start + 0.8 s). Each tile is labelled with its time.
Check on the sheet: titles not cut off, nothing covering the face or important text, captions inside the safe
area, no black or frozen frames, the grade looks the same on every shot.
Needs Pillow.
"""
import argparse, os, subprocess, tempfile
from PIL import Image, ImageDraw, ImageFont
from common import FF, probe


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                       # Pillow < 10.1
        return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video'); ap.add_argument('out')
    ap.add_argument('--every', type=float, default=4.0)
    ap.add_argument('--count', type=int)
    ap.add_argument('--at')
    ap.add_argument('--cols', type=int)
    ap.add_argument('--width', type=int, default=240)
    a = ap.parse_args()
    info = probe(a.video); dur = info['dur']
    if a.at:
        ts = [float(x) for x in a.at.split(',') if x.strip()]
    elif a.count:
        ts = [dur * (k + 0.5) / a.count for k in range(a.count)]
    else:
        ts = [t + 0.5 for t in range(0, int(dur), max(1, int(a.every)))] if a.every >= 1 else [0.5]
    ts = [min(max(0, t), max(0, dur - 0.05)) for t in ts]
    tw = a.width; th = round(tw * info['h'] / info['w'])
    cols = a.cols or (3 if a.count == 9 else (8 if info['h'] > info['w'] else 6))
    rows = (len(ts) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * th), (16, 16, 16))
    f = font(max(12, tw // 12))
    with tempfile.TemporaryDirectory() as d:
        for k, t in enumerate(ts):
            png = os.path.join(d, f'{k}.png')
            subprocess.run([FF, '-v', 'error', '-y', '-ss', f'{t:.3f}', '-i', a.video, '-frames:v', '1',
                            '-vf', f'scale={tw}:{th}', png], check=True)
            if not os.path.exists(png): continue
            im = Image.open(png).convert('RGB')
            dr = ImageDraw.Draw(im)
            dr.text((6, 4), f'{t:.1f}s', font=f, fill='white', stroke_width=2, stroke_fill='black')
            sheet.paste(im, ((k % cols) * tw, (k // cols) * th))
    sheet.save(a.out, quality=88)
    print(f'{a.out}: {len(ts)} frames, {cols}x{rows}')


if __name__ == '__main__':
    main()
