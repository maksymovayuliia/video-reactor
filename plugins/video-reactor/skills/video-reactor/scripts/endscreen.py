"""YouTube end-screen tail: the last frame frozen, blurred and dimmed for N seconds of silence.
YouTube end-screen elements (playlist, best video, subscribe) need 5..20 s of calm picture without captions.

usage: python3 endscreen.py in.mp4 out.mp4 [--tail 20] [--blur 18] [--dim 0.25]

Run it on the levelled video, before the final check. The tail is silent (a music bed mixed afterwards with
bed.py mix runs under it and fades out with the video).
"""
import argparse
from common import FF, probe, sh


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src'); ap.add_argument('out')
    ap.add_argument('--tail', type=float, default=20)
    ap.add_argument('--blur', type=int, default=18)
    ap.add_argument('--dim', type=float, default=0.25)
    a = ap.parse_args()
    dur = probe(a.src)['dur']
    vf = (f"tpad=stop_mode=clone:stop_duration={a.tail},"
          f"boxblur={a.blur}:2:enable='gte(t,{dur:.3f})',eq=brightness={-a.dim * 0.4:.3f}:enable='gte(t,{dur:.3f})',format=yuv420p")
    af = f"apad=pad_dur={a.tail}"
    sh([FF, '-v', 'error', '-y', '-i', a.src, '-vf', vf, '-af', af, '-t', f'{dur + a.tail:.3f}', '-c:v', 'libx264', '-crf', '17',
        '-preset', 'fast', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', a.out])
    print(f'{a.out}: {dur:.1f} s + {a.tail:g} s end screen')


if __name__ == '__main__':
    main()
