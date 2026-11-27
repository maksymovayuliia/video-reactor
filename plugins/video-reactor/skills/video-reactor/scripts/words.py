"""Word list of a take: whisper TEXT + parakeet TIMINGS + word ends re-measured from the audio.

usage:
  python3 words.py <video-or-wav> <out/words.json> [--lang ru] [--whisper-model PATH]
                   [--parakeet-python PATH | --no-parakeet] [--whisper-json FILE] [--boost DB] [--no-context]

What it does
  1. extracts a 16 kHz mono analysis wav next to the json (src.wav; redone when the source is newer);
  2. whisper (whisper.cpp, or faster-whisper with VR_ASR=faster-whisper) gives the TEXT, one entry per word;
  3. if parakeet-mlx is available (Apple Silicon), its word STARTS replace whisper's: whisper's word times drift
     (on a real take: 13 of 35 onsets off by >0.3 s after a pause, vs 2 of 35 for parakeet). Words are matched
     by difflib; words parakeet did not hear get estimated times (src "est": check them by ear);
     without parakeet the whisper times are used (src "wh");
  4. every word END is re-measured from the audio level (see fix_ends), because parakeet ends stretch to the
     next word and eat every pause, and whisper ends clip words.

Options
  --boost DB        very quiet recordings (mean around -50 dB): parakeet and the level analysis run on a copy
                    raised by DB (writes src_boost.wav, use it as "wav" in the cut plan), whisper still reads the
                    original wav (on a boosted wav whisper once looped one phrase 30 times). The render always
                    uses the untouched source audio.
  --whisper-json F  reuse an existing `whisper-cli -ojf -ml 1 -sow` result instead of running whisper.
  --no-context      pass -mc 0 to whisper.cpp: use it when whisper returns minutes of text as one
                    unpunctuated segment.

out json: [{"word", "start", "end", "src"}]; the index in this list is the word index used by cut plans.
src: "pk" parakeet time, "pk~" several words sharing one parakeet span, "est" estimated, "wh" whisper time,
a trailing "<" = start pulled back to a level dip (the word was said in one breath with the previous one).
"""
import argparse, difflib, json, os, re, subprocess, sys, tempfile
import numpy as np
from common import (FF, HERE, asr_backend, die, extract_wav, fw_python, levels_db, sh, whisper_cli,
                    whisper_model, save_json)

PUNCT_ONLY = re.compile(r'^[\-–—…\.\,\?!:;«»"\[\]\(\)]*$')


def nw(w):
    return re.sub(r'[^\w]', '', w.lower()).replace('ё', 'е')


def whisper_words(wav, lang, model, js=None, no_context=False):
    if asr_backend() == 'faster-whisper' and not js:
        out = tempfile.mktemp(suffix='.json')
        sh([fw_python(), '-I', os.path.join(HERE, 'fw_words.py'), wav, out, '--lang', lang])
        ws = json.load(open(out, encoding='utf-8'))['words']; os.remove(out)
        return [w for w in ws if not PUNCT_ONLY.match(w['word'])]
    tmp = None
    if not js:
        base = tempfile.mktemp(prefix='words_')
        extra = ['-mc', '0'] if no_context else []
        sh([whisper_cli(), '-m', whisper_model(model), '-f', wav, '-l', lang, '-ojf', '-ml', '1', '-sow', '-np',
            *extra, '-of', base], capture_output=True)
        js = tmp = base + '.json'
    t = json.load(open(js, encoding='utf-8'))['transcription']
    if tmp: os.remove(tmp)
    return [{'word': x['text'].strip(), 'start': x['offsets']['from'] / 1000, 'end': x['offsets']['to'] / 1000}
            for x in t if x['text'].strip() and not PUNCT_ONLY.match(x['text'].strip())]


def parakeet_python(arg, off):
    if off: return None
    for p in (arg, os.environ.get('VR_PARAKEET_PYTHON')):
        if p:
            p = os.path.expanduser(p)
            if not os.path.exists(p): die(f'parakeet python not found: {p}')
            return p
    r = subprocess.run([sys.executable, '-c', 'import parakeet_mlx'], capture_output=True)
    return sys.executable if r.returncode == 0 else None


def parakeet_words(wav, py):
    out = tempfile.mktemp(prefix='pk_', suffix='.json')
    # -I and an absolute script path: nothing from the take's folder gets imported
    sh([py, '-I', os.path.join(HERE, 'parakeet_words.py'), wav, out], capture_output=True)
    w = json.load(open(out, encoding='utf-8')); os.remove(out)
    return w


def spread(ws, s, e):
    """share [s, e] between words in proportion to their length"""
    L = sum(max(1, len(nw(w['word']))) for w in ws)
    t = s
    for w in ws:
        d = (e - s) * max(1, len(nw(w['word']))) / L
        w['start'], w['end'] = round(t, 3), round(t + d, 3)
        t += d


def align(W, P):
    """whisper words W get parakeet times from P"""
    a, b = [nw(w['word']) for w in W], [nw(w['word']) for w in P]
    out = [dict(w) for w in W]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == 'equal' or (op == 'replace' and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                out[i1 + k].update(start=P[j1 + k]['start'], end=P[j1 + k]['end'], src='pk')
        elif op == 'replace':              # same stretch of speech split differently ("насыдаю" vs "нас даю")
            spread(out[i1:i2], P[j1]['start'], P[j2 - 1]['end'])
            for w in out[i1:i2]: w['src'] = 'pk~'
        elif op == 'delete':
            for w in out[i1:i2]: w['src'] = 'est'
    i = 0                                   # words parakeet did not hear: into the gap, close to the next word
    while i < len(out):
        if out[i]['src'] != 'est':
            i += 1; continue
        j = i
        while j < len(out) and out[j]['src'] == 'est': j += 1
        lo = out[i - 1]['end'] if i else 0.0
        hi = out[j]['start'] if j < len(out) else max(lo, out[j - 1]['end'])
        need = 0.32 * (j - i)
        s = max(lo, hi - need) if hi - lo > need else lo
        spread(out[i:j], s, max(s + 0.05, hi))
        i = j
    return out


def monotonic(out):
    for k in range(1, len(out)):
        if out[k]['start'] < out[k - 1]['end']:
            out[k]['start'] = out[k - 1]['end']
            out[k]['end'] = max(out[k]['end'], out[k]['start'] + 0.04)
    return out


def fix_ends(out, db, run=12):
    """Re-measure every word end from 10 ms levels.
    A word ends at the first 120 ms run below END dB after its start, but only if nothing louder than LOUD dB
    follows before the next word (its last 120 ms excluded, the next onset often starts a bit before its
    timestamp): a stop consonant inside a word ("та-к-ое") also gives 120 ms of silence, a breath in a pause
    stays quiet. If voiced audio between this word and the next belongs to no word, the next start was placed
    late: split at the deepest dip, only if that dip is a real gap (< DIP dB); fused speech has no real dip.
    Thresholds follow the room: a noisy room at -50 dB would beat a fixed -50 dB end test."""
    room = float(np.percentile(db, 15))
    END, LOUD, DIP, MID = max(-50, room + 4), max(-35, room + 15), max(-38, room + 12), max(-45, room + 8)
    quiet = np.convolve((db < END).astype(int), np.ones(run, int), 'valid') == run
    for k, w in enumerate(out):
        nxt = out[k + 1]['start'] if k + 1 < len(out) else len(db) / 100
        a, b = int((w['start'] + 0.06) * 100), int(nxt * 100)
        hit = [h for h in np.flatnonzero(quiet[a:max(a, min(b, len(quiet)))])
               if db[a + h:max(a + h + 1, b - 12)].max() < LOUD][:1]
        if hit:
            w['end'] = round(min(nxt, (a + hit[0]) / 100 + 0.02), 3)
        elif (k + 1 < len(out) and nxt - w['end'] > 0.15 and b > int(w['end'] * 100)
              and np.median(db[int(w['end'] * 100):b]) > MID
              and db[int(max(w['start'] + 0.1, w['end'] - 0.1) * 100):b].min() < DIP):
            lo = int(max(w['start'] + 0.1, w['end'] - 0.1) * 100)
            cut = (lo + int(np.argmin(db[lo:b]))) / 100
            w['end'] = round(cut, 3)
            out[k + 1]['start'] = round(cut, 3)
            out[k + 1]['src'] += '<'
        else:
            w['end'] = round(min(w['end'], nxt), 3)
        w['end'] = max(w['end'], round(w['start'] + 0.04, 3))
    return out, room


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src'); ap.add_argument('out')
    ap.add_argument('--lang', default='auto')
    ap.add_argument('--whisper-model')
    ap.add_argument('--whisper-json')
    ap.add_argument('--parakeet-python')
    ap.add_argument('--no-parakeet', action='store_true')
    ap.add_argument('--boost', type=float, default=0.0)
    ap.add_argument('--no-context', action='store_true')
    a = ap.parse_args()

    d = os.path.dirname(os.path.abspath(a.out))
    os.makedirs(d, exist_ok=True)
    wav = extract_wav(a.src, os.path.join(d, 'src.wav'))
    awav = extract_wav(a.src, os.path.join(d, 'src_boost.wav'), a.boost) if a.boost else wav

    W = whisper_words(wav, a.lang, a.whisper_model, a.whisper_json, a.no_context)
    if not W: die('whisper returned no words')
    py = parakeet_python(a.parakeet_python, a.no_parakeet)
    if py:
        out = align(W, parakeet_words(awav, py))
    else:
        print('parakeet not available: whisper timings only (starts drift more; check seams carefully)')
        out = [dict(w, src='wh') for w in W]
    out, room = fix_ends(monotonic(out), levels_db(awav))
    save_json(a.out, out)

    n = {k: sum(w['src'].rstrip('<') == k for w in out) for k in ('pk', 'pk~', 'est', 'wh')}
    print(f"{len(out)} words -> {a.out}  (timed: parakeet {n['pk']}, shared {n['pk~']}, estimated {n['est']}, whisper {n['wh']})")
    print(f'analysis wav: {awav}   room level {room:.0f} dB')
    print('starts pulled back to a dip:', ' '.join(f"{w['word']}@{w['start']:.2f}" for w in out if w['src'].endswith('<')) or 'none')
    print('pauses after words (>0.3 s):', sum(1 for x, y in zip(out, out[1:]) if y['start'] - x['end'] > 0.3))
    print('estimated, check by ear:', ' '.join(f"{w['word']}@{w['start']:.1f}" for w in out if w['src'].startswith('est')) or 'none')


if __name__ == '__main__':
    main()
