"""Freeze frame on a punchline: the picture holds, the voice pauses, a ring sounds under the hold and a
falling whoosh leads out. Use it once per video at most.

usage: python3 freeze.py in.mp4 out.mp4 AT HOLD [--fps 30] [--no-sfx]
  AT    seconds in in.mp4 where the picture freezes (pick a word end from view.py on the cutplan)
  HOLD  seconds the frame is held (0.6..1.2 reads well)

The held frame is exported as a PNG and looped as its own input: looping it inside the filter graph
interleaved two frames. Output is normalised to -14 LUFS (one pass); run it on the levelled video.
"""
import argparse, os, tempfile
from bed import make_sfx, save
from common import FF, sh


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src'); ap.add_argument('out')
    ap.add_argument('at', type=float); ap.add_argument('hold', type=float)
    ap.add_argument('--fps', type=float, default=30)
    ap.add_argument('--no-sfx', action='store_true')
    a = ap.parse_args()
    fps = a.fps
    N = round(a.at * fps); K = round(a.hold * fps); F = N / fps; D = K / fps
    with tempfile.TemporaryDirectory() as d:
        png, ring, wout = (os.path.join(d, x) for x in ('hold.png', 'ring.wav', 'wout.wav'))
        save(ring, make_sfx('ring')); save(wout, make_sfx('whoosh_out'))
        sh([FF, '-v', 'error', '-y', '-i', a.src, '-vf', f'select=eq(n\\,{N})', '-frames:v', '1', png])
        rv, wv = (0.0, 0.0) if a.no_sfx else (0.32, 0.22)
        fc = (f"[0:v]trim=end_frame={N},setpts=PTS-STARTPTS[v1];"
              f"[3:v]format=yuv420p,trim=end_frame={K},setpts=N/{fps:g}/TB[vf];"
              f"[0:v]trim=start_frame={N},setpts=PTS-STARTPTS[v2];[v1][vf][v2]concat=n=3:v=1:a=0,setpts=N/{fps:g}/TB[v];"
              f"[0:a]atrim=0:{F},asetpts=PTS-STARTPTS,apad=pad_dur={D}[a1];"
              f"[0:a]atrim=start={F},asetpts=PTS-STARTPTS[a2];[a1][a2]concat=n=2:v=0:a=1[a];"
              f"[1:a]volume={rv},adelay={int(F * 1000)}:all=1[r];[2:a]volume={wv},adelay={int(max(0, F + D - 0.3) * 1000)}:all=1[w];"
              f"[a][r][w]amix=inputs=3:normalize=0:duration=first,loudnorm=I=-14:TP=-1:LRA=11[ao]")
        sh([FF, '-v', 'error', '-y', '-i', a.src, '-i', ring, '-i', wout, '-loop', '1', '-framerate', f'{fps:g}', '-i', png,
            '-filter_complex', fc, '-map', '[v]', '-map', '[ao]', '-c:v', 'libx264', '-crf', '17', '-preset', 'fast',
            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', a.out])
    print(f'{a.out}: freeze at {F:.3f} s for {D:.2f} s')


if __name__ == '__main__':
    main()
