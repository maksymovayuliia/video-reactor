"""Put a separately recorded clean voice (lavalier, voice recorder) in place of the camera sound.

usage:
  python3 sync.py video.mp4 clean.wav out.mp4 [--max 30]

The offset is found by cross-correlating speech envelopes (8 kHz mono, FFT), so different microphone
colour and room noise do not matter. Then a 20 s window from the middle is checked again: a residual
over one frame means the two devices' clocks drift, and the recording should be split into parts.
The picture is copied, not re-encoded. Run this before words.py, so transcription uses the clean voice.
"""
import argparse, subprocess
import numpy as np
from scipy.signal import fftconvolve
from common import FF, FP, die

SR = 8000


def pcm(path, start=None, dur=None):
    cmd = [FF, '-hide_banner', '-loglevel', 'error']
    if start is not None: cmd += ['-ss', f'{start:.3f}']
    cmd += ['-i', path]
    if dur is not None: cmd += ['-t', f'{dur:.3f}']
    cmd += ['-vn', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-']
    x = np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32)
    if x.size == 0: die(f'no audio in {path}')
    return x


def envelope(x):
    """Speech envelope without DC: robust to different microphones."""
    x = np.abs(np.diff(x, prepend=0))
    k = int(0.005 * SR); x = np.convolve(x, np.ones(k) / k, 'same')
    return (x - x.mean()) / (x.std() + 1e-9)


def offset(cam, clean, max_s):
    """Seconds the clean track starts after the camera (negative: it started earlier), and match 0..1."""
    a, b = envelope(cam), envelope(clean)
    c = fftconvolve(a, b[::-1], 'full')
    lags = np.arange(-b.size + 1, a.size)
    i = np.argmax(np.where(np.abs(lags) <= max_s * SR, c, -np.inf))
    return lags[i] / SR, c[i] / np.sqrt((a ** 2).sum() * (b ** 2).sum())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video'); ap.add_argument('clean'); ap.add_argument('out')
    ap.add_argument('--max', type=float, default=30, help='largest offset to search, seconds')
    a = ap.parse_args()
    cam = pcm(a.video)
    off, match = offset(cam, pcm(a.clean), a.max)
    mid = max(cam.size / SR / 2 - 10, off, 0.0)        # the clean window must not start before 0
    rest, _ = offset(pcm(a.video, mid, 20), pcm(a.clean, mid - off, 20), 1.0)
    print(f'offset {off * 1000:+.0f} ms, match {match:.2f}, residual in the middle {rest * 1000:+.0f} ms')
    if match < 0.15: print('WARNING: weak match, is this the right file?')
    if abs(rest) > 0.034: print('WARNING: residual over one frame, the clocks drift: split the recording')
    af = f'adelay={off * 1000:.0f}:all=1' if off > 0 else f'atrim=start={-off:.4f},asetpts=PTS-STARTPTS'
    # explicit length: apad with -shortest never stops when the video stream is copied
    dur = float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', a.video],
                               capture_output=True, text=True).stdout)
    subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y', '-i', a.video, '-i', a.clean,
                    '-filter_complex', f'[1:a]{af},apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[a]',
                    '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k',
                    '-movflags', '+faststart', a.out], check=True)
    print(a.out)


if __name__ == '__main__':
    main()
