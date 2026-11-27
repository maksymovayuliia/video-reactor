"""First-run check: what this machine has for the video pipeline. Installs NOTHING; prints what is missing and
the usual install command, so Claude can ask the human before installing anything.

usage: python3 check_env.py [--whisper-model PATH] [--parakeet-python PATH]

Checks: ffmpeg/ffprobe (+ libass for burned captions, drawtext), python numpy/scipy/Pillow (for THIS python),
whisper.cpp (whisper-cli + a ggml model) or faster-whisper, parakeet-mlx (optional, Apple Silicon),
hardware decode (videotoolbox on macOS).
"""
import argparse, glob, os, platform, shutil, subprocess, sys
from common import FF, FP, HERE

def line(ok, name, detail='', fix='', optional=False):
    print(f"{'ok  ' if ok else ('opt ' if optional else 'MISS')} {name}{': ' + detail if detail else ''}")
    if not ok and fix: print(f'     -> {fix}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--whisper-model'); ap.add_argument('--parakeet-python')
    a = ap.parse_args()
    mac = platform.system() == 'Darwin'
    arm = platform.machine() in ('arm64', 'aarch64')
    print(f'system: {platform.system()} {platform.machine()}, python {sys.version.split()[0]} ({sys.executable})\n')

    ff = shutil.which(FF) or (FF if os.path.exists(FF) else None)
    if ff:
        v = subprocess.run([ff, '-hide_banner', '-version'], capture_output=True, text=True).stdout.splitlines()[0]
        filt = subprocess.run([ff, '-hide_banner', '-filters'], capture_output=True, text=True).stdout
        line(True, 'ffmpeg', v)
        line(' ass ' in filt, 'ffmpeg libass (burned captions)', '',
             'an ffmpeg build with libass (many static builds have it); without it ship the .srt only', optional=True)
        line(' drawtext ' in filt, 'ffmpeg drawtext', '', 'not required: contact sheets use Pillow', optional=True)
        if mac:
            hw = subprocess.run([ff, '-hide_banner', '-hwaccels'], capture_output=True, text=True).stdout
            line('videotoolbox' in hw, 'hardware decode videotoolbox (render.py --hwaccel videotoolbox)', optional=True)
    else:
        line(False, 'ffmpeg', 'not found', 'macOS: brew install ffmpeg; Linux: apt install ffmpeg; or set FFMPEG=/path')
    line(bool(shutil.which(FP) or os.path.exists(FP)), 'ffprobe', '', 'comes with ffmpeg; or set FFPROBE=/path')

    for mod, pip in (('numpy', 'numpy'), ('scipy', 'scipy'), ('PIL', 'Pillow')):
        r = subprocess.run([sys.executable, '-c', f'import {mod}; print({mod}.__version__)'], capture_output=True, text=True)
        line(r.returncode == 0, f'python {pip}', r.stdout.strip(), f'{sys.executable} -m pip install {pip} (or run the scripts with a python that has it)')

    cli = os.environ.get('VR_WHISPER_CLI') or shutil.which('whisper-cli')
    model = a.whisper_model or os.environ.get('VR_WHISPER_MODEL')
    if not model:
        for d in ('models', os.path.join(HERE, '..', 'models'), os.path.expanduser('~/.cache/whisper.cpp')):
            hits = [h for h in glob.glob(os.path.join(d, 'ggml-*.bin')) if 'silero' not in h and 'vad' not in h]
            if hits: model = sorted(hits)[0]; break
    fw = subprocess.run([os.environ.get('VR_FW_PYTHON') or sys.executable, '-c', 'import faster_whisper'], capture_output=True).returncode == 0
    line(bool(cli), 'whisper.cpp (whisper-cli)', cli or '', 'macOS: brew install whisper-cpp; or build github.com/ggml-org/whisper.cpp; or use faster-whisper')
    line(bool(model and os.path.exists(os.path.expanduser(model))), 'whisper.cpp model', model or 'none found',
         'download ggml-large-v3-turbo-q5_0.bin (whisper.cpp models/download-ggml-model.sh large-v3-turbo-q5_0), '
         'then export VR_WHISPER_MODEL=/path/to/it')
    line(fw, 'faster-whisper (alternative to whisper.cpp, VR_ASR=faster-whisper)', '',
         'pip install faster-whisper (in a venv), then VR_FW_PYTHON=/venv/bin/python', optional=bool(cli and model))

    pk = a.parakeet_python or os.environ.get('VR_PARAKEET_PYTHON') or sys.executable
    has_pk = os.path.exists(pk) and subprocess.run([pk, '-c', 'import parakeet_mlx'], capture_output=True).returncode == 0
    if mac and arm:
        line(has_pk, 'parakeet-mlx (optional, much better word timings)', pk if has_pk else '',
             'python3 -m venv <dir> && <dir>/bin/pip install parakeet-mlx, then VR_PARAKEET_PYTHON=<dir>/bin/python',
             optional=True)
    else:
        print('skip parakeet-mlx: needs Apple Silicon; words.py falls back to whisper timings')

    print()
    asr = bool(cli and model) or fw
    print('READY' if ff and asr else 'NOT READY: install the MISS items above (ask the human first)')


if __name__ == '__main__':
    main()
