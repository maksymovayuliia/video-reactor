"""Shared helpers for the video-reactor scripts: tool lookup, probing, audio levels, ASR text,
frame-exact keep filters, loudness.

Not run directly. Every script in this folder does `from common import *` (the folder is on sys.path
because Python puts the running script's own directory there).

Environment variables (all optional):
  FFMPEG, FFPROBE        ffmpeg / ffprobe binaries (default: the ones on PATH)
  VR_ASR                 "whisper.cpp" (default) or "faster-whisper"
  VR_WHISPER_CLI         whisper.cpp CLI binary (default: whisper-cli on PATH)
  VR_WHISPER_MODEL       whisper.cpp ggml model file (e.g. ggml-large-v3-turbo-q5_0.bin)
  VR_FW_PYTHON           python that has faster-whisper installed (default: this python)
  VR_FW_MODEL            faster-whisper model name (default large-v3-turbo)
  VR_PARAKEET_PYTHON     python that has parakeet-mlx installed (Apple Silicon), used by words.py
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'
FP = os.environ.get('FFPROBE') or shutil.which('ffprobe') or 'ffprobe'


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def load_json(path, default=None):
    if not os.path.exists(path):
        if default is not None: return default
        die(f'not found: {path}')
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def probe(path):
    """width/height after rotation, rotation, duration, fps of the first video stream"""
    r = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'stream=width,height,r_frame_rate:stream_side_data=rotation:format=duration', '-of', 'json', path],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    s = d['streams'][0]
    rot = 0
    for sd in s.get('side_data_list', []) or []:
        if 'rotation' in sd: rot = int(sd['rotation'])
    w, h = s['width'], s['height']
    if abs(rot) in (90, 270): w, h = h, w
    n, dn = s.get('r_frame_rate', '30/1').split('/')
    fps = float(n) / float(dn) if float(dn) else 30.0
    return {'w': w, 'h': h, 'rot': rot, 'dur': float(d['format']['duration']), 'fps': round(fps, 3)}


def extract_wav(src, dst, gain_db=0.0):
    """16 kHz mono wav for analysis. Redone when the source is newer than the wav: a re-assembled source
    must never keep the previous take's audio (words and cuts would come from the old take)."""
    if os.path.exists(dst) and os.path.getmtime(src) <= os.path.getmtime(dst):
        return dst
    af = ['-af', f'volume={gain_db}dB'] if gain_db else []
    sh([FF, '-v', 'error', '-y', '-i', src, '-vn', '-ac', '1', '-ar', '16000', *af, '-c:a', 'pcm_s16le', dst])
    return dst


def read_audio(path, sr=16000):
    """mono float32 samples of any media file"""
    import numpy as np
    raw = subprocess.run([FF, '-v', 'error', '-i', path, '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def levels_db(path, hop=0.01):
    """RMS level in dB per hop (default 10 ms) of a media file's audio"""
    import numpy as np
    x = read_audio(path)
    H = int(16000 * hop)
    n = len(x) // H * H
    return 20 * np.log10(np.sqrt((x[:n].reshape(-1, H) ** 2).mean(1)) + 1e-9)


def norm(s):
    return re.sub(r'[^\w%]', '', s.lower().replace('ё', 'е'))


# ---------- speech recognition ----------

def asr_backend():
    return os.environ.get('VR_ASR', 'whisper.cpp')


def whisper_model(explicit=None):
    """the whisper.cpp ggml model: --whisper-model, $VR_WHISPER_MODEL, or the first ggml-*.bin found in
    ./models, the skill's models/ folder or ~/.cache/whisper.cpp"""
    for m in (explicit, os.environ.get('VR_WHISPER_MODEL')):
        if m:
            m = os.path.expanduser(m)
            if not os.path.exists(m): die(f'whisper model not found: {m}')
            return m
    for d in ('models', os.path.join(HERE, '..', 'models'), os.path.expanduser('~/.cache/whisper.cpp')):
        hits = sorted(glob.glob(os.path.join(d, 'ggml-*.bin')), key=lambda p: ('turbo' not in p, 'large' not in p, p))
        hits = [h for h in hits if 'silero' not in h and 'vad' not in h]
        if hits: return hits[0]
    die('no whisper.cpp model: pass --whisper-model or set VR_WHISPER_MODEL (see check_env.py)')


def whisper_cli():
    return os.environ.get('VR_WHISPER_CLI') or shutil.which('whisper-cli') or 'whisper-cli'


def fw_python():
    return os.environ.get('VR_FW_PYTHON') or sys.executable


def whisper_text(wav, lang='auto', model=None):
    """plain text of a (short) wav. No VAD on purpose: VAD runs silently skip whole phrases."""
    if asr_backend() == 'faster-whisper':
        out = tempfile.mktemp(suffix='.json')
        sh([fw_python(), '-I', os.path.join(HERE, 'fw_words.py'), wav, out, '--lang', lang, '--text'], capture_output=True)
        t = load_json(out)['text']; os.remove(out)
        return t.strip()
    r = subprocess.run([whisper_cli(), '-m', whisper_model(model), '-f', wav, '-l', lang, '-np', '-nt'],
                       capture_output=True, text=True)
    return r.stdout.strip().replace('\n', ' ')


# ---------- frame-exact, click-free cutting ----------

def stream_starts(path):
    """(audio start - video start, video fps). Many webcam .mov files start their audio ~0.2 s after the
    picture. The analysis wav (and so every word time) begins at the first audio sample, the picture at
    the first frame: cutting the picture by wav times clips the end of every word at every seam."""
    r = subprocess.run([FP, '-v', 'error', '-show_entries', 'stream=codec_type,start_time,r_frame_rate', '-of', 'json', path],
                       capture_output=True, text=True, check=True)
    st, fps = {}, 30.0
    for s in json.loads(r.stdout)['streams']:
        t = s.get('codec_type')
        if t not in ('audio', 'video') or t in st: continue
        st[t] = float(s.get('start_time') or 0)
        if t == 'video':
            n, d = s['r_frame_rate'].split('/')
            fps = float(n) / float(d) if float(d) else 30.0
    return st.get('audio', 0) - st.get('video', 0), fps


def snap_keeps(keeps, src):
    """snap keeps (wav seconds) onto the source's video frame grid, so picture and sound get exactly the
    same lengths and the word timings computed from these keeps stay frame-true to the end of a long cut"""
    off, fps = stream_starts(src)
    g = lambda t: round(round((t + off) * fps) / fps - off, 4)
    return [[g(a), g(b)] for a, b in keeps if g(b) > g(a)]


def tree(terms, op):
    """a balanced expression tree: a flat sum of more than ~100 between() terms makes ffmpeg fail with
    'Cannot allocate memory' while parsing the select expression"""
    if len(terms) == 1: return terms[0]
    m = len(terms) // 2
    return f'({tree(terms[:m], op)}{op}{tree(terms[m:], op)})'


def seg_filters(keeps, src, fade=0.006):
    """keeps in wav seconds -> (seek s0, video select expr, audio filter chain head).
    - bounds are shifted by the audio/video start offset and snapped to the frame grid;
    - audio is cut at 1 ms granularity (asetnsamples 48): aselect on default 1024-sample frames rounds
      every cut by up to 21 ms;
    - every seam gets a short V-dip in volume (fade s each side) so the join does not click."""
    off, fps = stream_starts(src)
    g = lambda t: round(t * fps) / fps
    s0 = max(0, g(max(0, keeps[0][0] + off - 1) - 0.5 / fps)) if keeps[0][0] + off > 1 else 0
    ks = [(g(a + off) - s0, g(b + off) - s0) for a, b in keeps]
    ks = [(a, b) for a, b in ks if b > a]
    h = 0.5 / fps
    vsel = tree([f'gte(t,{a - h:.4f})*lt(t,{b - h:.4f})' for a, b in ks], '+')
    asel = tree([f'gte(t,{a:.4f})*lt(t,{b:.4f})' for a, b in ks], '+')
    seams, acc = [], 0
    for a, b in ks[:-1]:
        acc += b - a
        seams.append(acc)
    env = (f",volume='{tree([f'min(1,abs(t-{s:.4f})/{fade})' for s in seams], '*')}':eval=frame" if seams else '')
    return s0, vsel, f"asetnsamples=n=48:p=0,aselect='{asel}',asetpts=N/SR/TB{env}"


# ---------- colour ----------

# starting points, not a look: show them as stills (grade_stills.py) and let the human choose.
# A grade that suits one room can ruin another: a cool shift turned a pink-room webcam skin green.
GRADES = {
    'none': '',
    'clean': 'eq=contrast=1.04:saturation=0.96:brightness=0.005,unsharp=5:5:0.35',
    'soft': 'eq=contrast=0.94:brightness=0.02:saturation=1.04,curves=all=0/0.03 0.5/0.52 1/0.98',
    'warm': 'colorbalance=rs=0.03:gs=0.01:bs=-0.04:rm=0.02:bm=-0.03,eq=saturation=1.05',
    'cool': 'colorbalance=rs=-0.03:bs=0.04:rm=-0.02:bm=0.04,eq=saturation=1.02',
    'cinematic': ('eq=contrast=1.1:brightness=0.005:saturation=0.9,colorbalance=rs=-0.07:bs=0.07:rm=0.03:gm=-0.03:'
                  'rh=0.02:gh=-0.015:bh=-0.015,hue=h=-2.5,vignette=angle=0.35'),
}


def grade_filter(g):
    """a preset name, @file with a filter string, or a literal ffmpeg filter string"""
    if not g: return ''
    if g.startswith('@'):
        with open(os.path.expanduser(g[1:]), encoding='utf-8') as f:
            return f.read().strip()
    return GRADES.get(g, g)


# ---------- loudness ----------

def lufs(path):
    r = subprocess.run([FF, '-hide_banner', '-nostats', '-i', path, '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                       capture_output=True, text=True).stderr
    i = re.findall(r'I:\s+(-?[\d.]+) LUFS', r)
    p = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r)
    return (float(i[-1]) if i else None), (float(p[-1]) if p else None)


def loudnorm_2pass_filter(path, target=-14.0, tp=-1.0, lra=11.0, pre=''):
    """measure, then return a linear loudnorm filter string (2-pass: no pumping, exact target)"""
    chain = (pre + ',' if pre else '') + f'loudnorm=I={target}:TP={tp}:LRA={lra}:print_format=json'
    r = subprocess.run([FF, '-hide_banner', '-nostats', '-i', path, '-vn', '-af', chain, '-f', 'null', '-'],
                       capture_output=True, text=True).stderr
    d = json.loads(r[r.rindex('{'):r.rindex('}') + 1])
    return (f"loudnorm=I={target}:TP={tp}:LRA={lra}:measured_I={d['input_i']}:measured_TP={d['input_tp']}:"
            f"measured_LRA={d['input_lra']}:measured_thresh={d['input_thresh']}:offset={d['target_offset']}:linear=true")


def mmss(t):
    return f'{int(t) // 60}:{int(t) % 60:02d}'


def srt_time(t):
    t = max(0.0, t)
    ms = int(round(t * 1000))
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'
