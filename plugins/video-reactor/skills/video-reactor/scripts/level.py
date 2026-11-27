"""Even out the voice and bring the video to -14 LUFS (two-pass, linear loudnorm). The picture is copied.

usage:
  python3 level.py in.mp4 out.mp4                    full levelling chain + 2-pass loudnorm
  python3 level.py in.mp4 out.mp4 --light            only 2-pass loudnorm (a well-recorded, even voice)
  options: --gain auto|DB  --no-denoise  --target -14  --lra 7

Full chain (for a speaker who turns away from the mic, or says single words 20 dB louder):
  highpass 80 Hz -> afftdn (mild denoise) -> gain -> acompressor (-30 dB, 6:1) ->
  dynaudnorm (1.5 s window: quiet passages up) -> alimiter -> loudnorm -14 LUFS, TP -1, measured first.
--gain auto raises the mean level to about -25 dB before the compressor (+24 dB was right for a screen
recorder whose mic sat at -49 dB mean). The analysis audio is never touched: this works on the render.
"""
import argparse, os, re, subprocess, tempfile
from common import FF, lufs, loudnorm_2pass_filter, sh


def mean_volume(path):
    r = subprocess.run([FF, '-hide_banner', '-nostats', '-i', path, '-vn', '-af', 'volumedetect', '-f', 'null', '-'],
                       capture_output=True, text=True).stderr
    m = re.findall(r'mean_volume:\s+(-?[\d.]+) dB', r)
    return float(m[-1]) if m else -25.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src'); ap.add_argument('out')
    ap.add_argument('--light', action='store_true')
    ap.add_argument('--gain', default='auto')
    ap.add_argument('--no-denoise', action='store_true')
    ap.add_argument('--target', type=float, default=-14.0)
    ap.add_argument('--lra', type=float, default=7.0)
    a = ap.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    if a.light:
        ln = loudnorm_2pass_filter(a.src, a.target, -1.0, 11.0)
        sh([FF, '-v', 'error', '-y', '-i', a.src, '-c:v', 'copy', '-af', ln, '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
            '-movflags', '+faststart', a.out])
    else:
        mv = mean_volume(a.src)
        gain = min(30.0, max(-6.0, -25.0 - mv)) if a.gain == 'auto' else float(a.gain)
        chain = ','.join(x for x in [
            'highpass=f=80',
            '' if a.no_denoise else 'afftdn=nr=10:nf=-55:tn=1',
            f'volume={gain:.1f}dB',
            'acompressor=threshold=-30dB:ratio=6:attack=2:release=150:knee=6',
            'dynaudnorm=f=150:g=7:p=0.9:m=20',
            'alimiter=limit=0.89'] if x)
        fd, lv = tempfile.mkstemp(suffix='.wav'); os.close(fd)
        sh([FF, '-v', 'error', '-y', '-i', a.src, '-vn', '-af', chain, '-ar', '48000', '-c:a', 'pcm_s16le', lv])
        ln = loudnorm_2pass_filter(lv, a.target, -1.0, a.lra)
        sh([FF, '-v', 'error', '-y', '-i', a.src, '-i', lv, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-af', ln,
            '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', a.out])
        os.remove(lv)
        print(f'mean volume {mv:.1f} dB, gain {gain:+.1f} dB')
    i, pk = lufs(a.out)
    print(f'{a.out}: {i} LUFS, true peak {pk} dBFS')


if __name__ == '__main__':
    main()
