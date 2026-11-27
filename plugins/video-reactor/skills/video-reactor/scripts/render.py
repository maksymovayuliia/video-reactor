"""Render the keeps of a cut plan: one ffmpeg pass, frame-exact picture, click-free sound.

usage:
  python3 render.py cutplan.json out.mp4 [--format vertical|horizontal|source] [--size WxH]
                    [--speed 1.12] [--grade PRESET|@file|"ffmpeg filters"] [--crop-x 0.5]
                    [--crop W:H:X:Y] [--fit fill|pad] [--mirror] [--fps 30] [--hwaccel videotoolbox]
                    [--crf 17] [--preset fast] [--tune stillimage]

What it does
  - select keeps with a balanced-tree expression (a flat sum of >100 terms crashes ffmpeg's parser);
  - shifts every keep by the audio/video start offset (webcam .mov files start audio ~0.2 s late) and cuts
    the picture on its frame grid, the sound at 1 ms granularity, with a 6 ms volume dip at every seam;
  - speed-up via setpts + atempo (pitch stays natural), default from the plan ("speed");
  - framing: --format vertical = 1080x1920, horizontal = 1920x1080, source = keep the source size.
    --fit fill scales to cover and crops (--crop-x 0..1 picks where a landscape take is cut to 9:16,
    0.5 = centre), --fit pad fits inside and pads black (screen recordings). --crop W:H:X:Y cuts a region
    first (e.g. the useful panels of a screen recording, leaving watermarks in the margins out);
  - --mirror flips a selfie-mirrored take (text in the room reads backwards);
  - --grade: a preset from common.GRADES (none, clean, soft, warm, cool, cinematic), @file, or a literal
    filter chain. Pick it from grade_stills.py stills with the human BEFORE a long render.
  - --hwaccel videotoolbox (macOS) decodes 4K HEVC in hardware: software decode made a 1-minute reel take 10 min.

The output keeps its own audio (AAC 256k). Loudness is set later by level.py.
"""
import argparse, os
from common import FF, die, grade_filter, load_json, probe, seg_filters, sh


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cutplan'); ap.add_argument('out')
    ap.add_argument('--format', default='source', choices=['vertical', 'horizontal', 'source'])
    ap.add_argument('--size')
    ap.add_argument('--speed', type=float)
    ap.add_argument('--grade', default='none')
    ap.add_argument('--crop-x', type=float, default=0.5)
    ap.add_argument('--crop')
    ap.add_argument('--fit', default='fill', choices=['fill', 'pad'])
    ap.add_argument('--mirror', action='store_true')
    ap.add_argument('--fps', type=float, default=30)
    ap.add_argument('--hwaccel')
    ap.add_argument('--crf', type=int, default=17)
    ap.add_argument('--preset', default='fast')
    ap.add_argument('--tune')
    a = ap.parse_args()

    p = load_json(a.cutplan)
    src, keeps = p['src'], p['keeps']
    if not os.path.exists(src): die(f'source not found: {src}')
    SP = a.speed or p.get('speed', 1.0)
    info = probe(src)
    if a.size:
        W, H = (int(x) for x in a.size.lower().split('x'))
    elif a.format == 'vertical':
        W, H = 1080, 1920
    elif a.format == 'horizontal':
        W, H = 1920, 1080
    else:
        W, H = info['w'] // 2 * 2, info['h'] // 2 * 2

    s0, sel, a_head = seg_filters(keeps, src)
    v = [f"select='{sel}'", 'setpts=N/FRAME_RATE/TB', f'setpts=PTS/{SP}', f'fps={a.fps:g}']
    if a.mirror: v.append('hflip')
    if a.crop: v.append(f'crop={a.crop}')
    if a.fit == 'fill':
        cx = min(max(a.crop_x, 0.0), 1.0)
        v += [f'scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos',
              f'crop={W}:{H}:(iw-{W})*{cx}:(ih-{H})/2']
    else:
        v += [f'scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos',
              f'pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black']
    g = grade_filter(a.grade)
    if g: v.append(g)
    v += ['setsar=1', 'format=yuv420p']
    af = f'{a_head},atempo={SP}' if SP != 1 else a_head
    cmd = [FF, '-v', 'error', '-y']
    if a.hwaccel: cmd += ['-hwaccel', a.hwaccel]
    cmd += ['-ss', f'{s0:.4f}', '-i', src, '-filter_complex', f"[0:v]{','.join(v)}[v];[0:a]{af}[a]",
            '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-crf', str(a.crf), '-preset', a.preset]
    if a.tune: cmd += ['-tune', a.tune]
    cmd += ['-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-movflags', '+faststart', a.out]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    sh(cmd)
    o = probe(a.out)
    print(f"{a.out}: {o['w']}x{o['h']}, {o['dur']:.2f} s (plan {p['duration'] / SP:.2f} s at {SP}x), "
          f"{len(keeps)} pieces, grade {a.grade}")


if __name__ == '__main__':
    main()
