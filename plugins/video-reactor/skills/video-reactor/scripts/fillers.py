"""Hesitation sounds ("эээ", "ааа", "ммм", "uh") that speech recognition never writes down, found by SOUND.

usage:
  python3 fillers.py src.wav [words.json] [--lang ru] [--no-check]    print the runs it finds (preview)
  from fillers import find, trim                                         used by cut.py

A hesitation is a sustained voiced sound with a steady pitch and an almost unchanging spectrum. Normal speech
changes its spectrum every 60-100 ms. Strict runs (>= 0.30 s, very steady) always count; looser runs
(>= 0.22 s) only count when whisper, run on that snippet alone, hears a hesitation ("А.", "uh", nothing at
all) or one of its stock hallucinations on non-speech ("Субтитры сделал ...", "Thanks for watching").
Prompting whisper to transcribe disfluencies does not work (it returned 0 fillers), hence the sound test.
"""
import argparse, os, re, subprocess, tempfile, json
import numpy as np
from common import FF, read_audio, whisper_text

SR, HOP, WIN = 16000, 160, 640           # 10 ms hop, 40 ms window
MIN = 0.30


def features(a):
    n = (len(a) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]
    fr = a[idx] * np.hanning(WIN)
    db = 10 * np.log10((fr ** 2).mean(1) + 1e-10)
    spec = np.log(np.abs(np.fft.rfft(fr, 1024))[:, 4:200] + 1e-6)       # 60..3100 Hz
    spec -= spec.mean(1, keepdims=True)
    flux = np.r_[0, np.abs(np.diff(spec, axis=0)).mean(1)]
    flux = np.convolve(flux, np.ones(5) / 5, 'same')
    ac = np.fft.irfft(np.abs(np.fft.rfft(fr, 2048)) ** 2)[:, :SR // 75 + 1]   # pitch by autocorrelation, 75..400 Hz
    lo, hi = SR // 400, SR // 75
    lag = lo + ac[:, lo:hi].argmax(1)
    voiced = ac[np.arange(n), lag] / (ac[:, 0] + 1e-10) > 0.45
    f0 = np.where(voiced, SR / lag, 0)
    return db, flux, voiced, f0


def _runs(db, flux, voiced, f0, pct, min_len, f0_cv):
    loud = db > max(-45, np.percentile(db, 60) - 18)
    if not (loud & voiced).any(): return []
    th = np.percentile(flux[loud & voiced], pct)
    steady = loud & voiced & (flux < th)
    runs, i = [], 0
    while i < len(steady):
        if steady[i]:
            j = i
            while j < len(steady) and (steady[j] or (j + 3 < len(steady) and steady[j + 1:j + 4].all())): j += 1
            if (j - i) * HOP / SR >= min_len:
                f = f0[i:j][f0[i:j] > 0]
                if len(f) and np.std(f) / np.mean(f) < f0_cv:
                    runs.append([round(i * HOP / SR, 2), round(j * HOP / SR, 2)])
            i = j
        i += 1
    return runs


FILLER_TEXT = re.compile(r'^(а+|э+|у+|м+|ы+|о+|uh+|um+|hm+|ah+|er+|эм+|ам+|угу|ага)?$')
HALLUCINATION = ('субтитр', 'редактор', 'продолжение следует', 'спасибо за просмотр', 'thanks for watching',
                 'thank you for watching', 'subtitles by', 'amara.org')


def is_filler_sound(wav, s, e, lang):
    fd, tmp = tempfile.mkstemp(suffix='.wav'); os.close(fd)
    subprocess.run([FF, '-v', 'error', '-y', '-ss', str(s), '-to', str(e), '-i', wav, '-af', 'apad=pad_dur=0.5', tmp], check=True)
    t = whisper_text(tmp, lang).lower(); os.remove(tmp)
    return any(h in t for h in HALLUCINATION) or bool(FILLER_TEXT.match(re.sub(r'[^\w]', '', t)))


def find(wav, check=True, lang='auto'):
    """strict runs always count; looser runs only when whisper hears a hesitation there"""
    feats = features(read_audio(wav))
    strict = _runs(*feats, pct=22, min_len=MIN, f0_cv=0.08)
    if not check: return strict
    loose = [r for r in _runs(*feats, pct=32, min_len=0.22, f0_cv=0.12)
             if not any(r[0] < b and a < r[1] for a, b in strict)]
    return sorted(strict + [r for r in loose if is_filler_sound(wav, *r, lang)])


def trim(keeps, runs, words, lead=0.08, tail=0.04, min_cut=0.15):
    """Cut hesitation runs out of keeps ([[s, e], ...] source seconds). The first `lead` s of a run stay (the
    vowel that ends the previous word must not sound clipped); if a real word starts inside the run, the cut
    stops 0.03 s before it (never cut into a word start). A steady sound right at the start of a long word is
    that word ("эс" of СМС, "Ан" of Анной): left alone. Returns (keeps, cuts made)."""
    starts = sorted(w['start'] for w in words)
    cuts = []
    for s, e in runs:
        head = [w for w in words if s - 0.15 <= w['start'] <= s + 0.05]
        if any(len(re.sub(r'[^\w]', '', w['word'].lower())) >= 4 for w in head): continue
        a, b = s + lead, e - tail
        inside = [t for t in starts if s + 0.05 < t < e]
        if inside: b = min(b, inside[0] - 0.03)
        if b - a >= min_cut: cuts.append([round(a, 3), round(b, 3)])
    out = []
    for ks, ke in keeps:
        segs = [[ks, ke]]
        for a, b in cuts:
            nxt = []
            for x, y in segs:
                if b <= x or a >= y: nxt.append([x, y]); continue
                if a > x: nxt.append([x, a])
                if b < y: nxt.append([b, y])
            segs = nxt
        out += [[round(x, 3), round(y, 3)] for x, y in segs if y - x > 0.08]
    made = [c for c in cuts if any(k[0] < c[1] and c[0] < k[1] for k in keeps)]
    return out, made


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('wav'); ap.add_argument('words', nargs='?')
    ap.add_argument('--lang', default='auto'); ap.add_argument('--no-check', action='store_true')
    a = ap.parse_args()
    runs = find(a.wav, not a.no_check, a.lang)
    w = json.load(open(a.words, encoding='utf-8')) if a.words else []
    for s, e in runs:
        ctx = ' '.join(x['word'] for x in w if s - 1.2 < x['start'] < e + 0.8)
        print(f'{s:7.2f}-{e:6.2f} ({e - s:.2f}s)  {ctx}')
    print(len(runs), 'runs')
