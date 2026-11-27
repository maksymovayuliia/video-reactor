"""Final technical check of a finished video (ffprobe + loudness).

usage: python3 check_output.py video.mp4 [--expect vertical|horizontal] [--min 0] [--max 0] [--target -14]

Prints size, resolution, fps, codecs, duration of each stream, integrated loudness and true peak, and WARN lines:
  - audio and video lengths differ by more than 0.1 s (drift, or a frame-rate problem: after a concat a bogus
    120/240 tbr once made ffmpeg extract 4x the frames and the picture ran 4x slow against the sound);
  - loudness more than 1 LU off the target, true peak above -1 dBFS;
  - resolution not 1080x1920 / 1920x1080 when --expect is given; duration outside --min/--max;
  - no audio stream, or a pixel format phones may not play (not yuv420p).
Exit code 1 if anything was flagged.
"""
import argparse, json, os, subprocess, sys
from common import FP, lufs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video')
    ap.add_argument('--expect', choices=['vertical', 'horizontal'])
    ap.add_argument('--min', type=float, default=0); ap.add_argument('--max', type=float, default=0)
    ap.add_argument('--target', type=float, default=-14.0)
    a = ap.parse_args()
    r = subprocess.run([FP, '-v', 'error', '-show_entries',
                        'stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,duration,sample_rate:format=duration,size',
                        '-of', 'json', a.video], capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    au = next((s for s in d['streams'] if s['codec_type'] == 'audio'), None)
    dur = float(d['format']['duration']); size = int(d['format']['size'])
    warn = []
    print(f"{os.path.basename(a.video)}: {size / 1e6:.1f} MB, {dur:.2f} s")
    if v:
        n, dn = v['r_frame_rate'].split('/')
        print(f"  video {v['codec_name']} {v['width']}x{v['height']} {float(n) / float(dn):g} fps {v.get('pix_fmt')} {float(v.get('duration', dur)):.2f} s")
        if v.get('pix_fmt') != 'yuv420p': warn.append(f"pixel format {v.get('pix_fmt')}, phones want yuv420p")
        exp = {'vertical': (1080, 1920), 'horizontal': (1920, 1080)}.get(a.expect)
        if exp and (v['width'], v['height']) != exp: warn.append(f"resolution {v['width']}x{v['height']}, expected {exp[0]}x{exp[1]}")
    else:
        warn.append('no video stream')
    if au:
        print(f"  audio {au['codec_name']} {au.get('sample_rate')} Hz {float(au.get('duration', dur)):.2f} s")
        if v and abs(float(au.get('duration', dur)) - float(v.get('duration', dur))) > 0.1:
            warn.append(f"audio {float(au['duration']):.2f} s vs video {float(v['duration']):.2f} s")
        i, pk = lufs(a.video)
        print(f'  loudness {i} LUFS, true peak {pk} dBFS')
        if i is None or abs(i - a.target) > 1: warn.append(f'loudness {i} LUFS, target {a.target}')
        if pk is not None and pk > -0.9: warn.append(f'true peak {pk} dBFS above -1')
    else:
        warn.append('no audio stream')
    if a.min and dur < a.min: warn.append(f'shorter than {a.min} s')
    if a.max and dur > a.max: warn.append(f'longer than {a.max} s')
    for w in warn: print('  WARN', w)
    print('  OK' if not warn else f'  {len(warn)} warning(s)')
    sys.exit(1 if warn else 0)


if __name__ == '__main__':
    main()
