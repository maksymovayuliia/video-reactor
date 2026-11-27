"""Colour-grade options as stills, side by side, so the human picks a look BEFORE a long render.

usage:
  python3 grade_stills.py source.mov out.jpg [--at 12.5] [--grades none,clean,warm,cool,cinematic]
                          [--format vertical|horizontal|source] [--crop-x 0.5] [--mirror]

--grades takes preset names from common.GRADES, @files with a filter string, or literal filter chains
(separate several with ';' when a literal chain contains commas). Each tile is labelled 1..N with the
grade name; tell the human the numbers and ask which one. Judge skin first: it must stay alive, never
yellow or green (do not desaturate reds in skin). Re-render only after the choice.
"""
import argparse, os, subprocess, tempfile
from PIL import Image, ImageDraw
from common import FF, GRADES, grade_filter, probe
from contact_sheet import font


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src'); ap.add_argument('out')
    ap.add_argument('--at', type=float)
    ap.add_argument('--grades', default='none,clean,soft,warm,cool,cinematic')
    ap.add_argument('--format', default='source', choices=['vertical', 'horizontal', 'source'])
    ap.add_argument('--crop-x', type=float, default=0.5)
    ap.add_argument('--mirror', action='store_true')
    ap.add_argument('--height', type=int, default=540)
    a = ap.parse_args()
    info = probe(a.src)
    t = a.at if a.at is not None else info['dur'] / 2
    sep = ';' if ';' in a.grades else ','
    gs = [g.strip() for g in a.grades.split(sep) if g.strip()]
    if a.format == 'vertical': W, H = 1080, 1920
    elif a.format == 'horizontal': W, H = 1920, 1080
    else: W, H = info['w'] // 2 * 2, info['h'] // 2 * 2
    th = a.height; tw = round(th * W / H) // 2 * 2
    frame = [f'scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos', f'crop={W}:{H}:(iw-{W})*{a.crop_x}:(ih-{H})/2']
    if a.mirror: frame.insert(0, 'hflip')
    tiles = []
    with tempfile.TemporaryDirectory() as d:
        for k, g in enumerate(gs):
            png = os.path.join(d, f'{k}.png')
            vf = ','.join(frame + ([grade_filter(g)] if grade_filter(g) else []) + [f'scale={tw}:{th}'])
            subprocess.run([FF, '-v', 'error', '-y', '-ss', f'{t:.3f}', '-i', a.src, '-frames:v', '1', '-vf', vf, png], check=True)
            im = Image.open(png).convert('RGB')
            name = g if g in GRADES or len(g) < 24 else os.path.basename(g)[:24]
            ImageDraw.Draw(im).text((10, 8), f'{k + 1}. {name}', font=font(max(14, th // 22)), fill='white',
                                    stroke_width=2, stroke_fill='black')
            tiles.append(im)
    cols = min(len(tiles), 3 if tw < th else 2)
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * th), (16, 16, 16))
    for k, im in enumerate(tiles):
        sheet.paste(im, ((k % cols) * tw, (k // cols) * th))
    sheet.save(a.out, quality=90)
    print(f'{a.out}: {len(tiles)} grades at {t:.1f} s: ' + ', '.join(f'{k + 1}={g}' for k, g in enumerate(gs)))


if __name__ == '__main__':
    main()
