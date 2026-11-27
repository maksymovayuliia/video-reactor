"""Cut plan -> keeps: which stretches of the source stay, frame-exact, with pauses and hesitations removed.

usage: python3 cut.py plan.json [--out cutplan.json]

plan.json (written by Claude after reading the transcript from view.py; relative paths are looked up next to
the plan file first, then in the current folder):
{
  "src": "Сирі відео/take.mov",     the raw take (needed for its frame rate and audio offset)
  "words": "words.json",            default: words.json next to the plan
  "wav": "src.wav",                 analysis wav for the filler search, default: src.wav next to words.json
                                    (use src_boost.wav when words.py ran with --boost)
  "speed": 1.12,                    stored for render/seams/captions (1.0 = natural pace)
  "passages": [[12, 40], [55, 90]], word index ranges to keep, inclusive, in source order;
                                    default: every word between "start" and "end"
  "start": 0, "end": null,          source seconds limits (cut off "is it recording?" at both ends)
  "drop": [61, [70, 74]],           false starts, doubles, slips: word indices or inclusive ranges
  "fix": {"18": "Claude", "19": ""},caption text fixes by index ("" hides a word whisper split in two)
  "retime": {"23": [15.20, 15.76]}, corrected [start, end] source seconds for words whose timing is wrong
                                    (measured with levels.py after seams.py flagged a seam)
  "gap": 0.3,                       a pause longer than this between kept words is cut ...
  "pre": 0.08, "post": 0.12,        ... leaving this much air before the next word / after the last one
  "min_gap": 0.2,                   pieces closer than this are merged: cutting 30-100 ms of air only makes
                                    picture and sound jump
  "fillers": true,                  cut "эээ" found by sound (fillers.py); false keeps them
  "lang": "ru"                      language for the whisper check of filler candidates
}

Every pad is clamped against the neighbouring words (a start pad must not reach back into the previous,
dropped phrase; an end pad must not reach into the next word), then the keeps are snapped to the source's
video frame grid with the audio/video start offset applied (see common.snap_keeps).

cutplan.json: {src, speed, keeps [[s, e] wav seconds], fillers, words [{i, word, cs, ce}] (cs/ce = time in
the cut BEFORE the speed-up), seams [{t, removed}], duration}
"""
import argparse, os, sys
from common import die, load_json, save_json, snap_keeps, stream_starts
from fillers import find as find_fillers, trim as trim_fillers


def resolve(p, base):
    if p is None: return None
    p = os.path.expanduser(p)
    if os.path.isabs(p): return p
    for c in (os.path.join(base, p), p):        # next to the plan first, then the current folder
        if os.path.exists(c): return os.path.abspath(c)
    return os.path.abspath(os.path.join(base, p))


def expand(items):
    out = set()
    for d in items or []:
        out |= set(range(int(d[0]), int(d[1]) + 1)) if isinstance(d, list) else {int(d)}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('plan'); ap.add_argument('--out')
    a = ap.parse_args()
    base = os.path.dirname(os.path.abspath(a.plan))
    cfg = load_json(a.plan)
    src = resolve(cfg.get('src'), base)
    if not src or not os.path.exists(src): die(f'plan "src" not found: {cfg.get("src")}')
    wpath = resolve(cfg.get('words', 'words.json'), base)
    W = load_json(wpath)
    for k, (s_, e_) in (cfg.get('retime') or {}).items():
        W[int(k)] = dict(W[int(k)], start=float(s_), end=float(e_), src='retimed')
    wav = resolve(cfg.get('wav', os.path.join(os.path.dirname(wpath), 'src.wav')), base)
    out_path = a.out or os.path.join(base, 'cutplan.json')

    SP = cfg.get('speed', 1.0)
    GAP, PRE, POST, MG = cfg.get('gap', 0.3), cfg.get('pre', 0.08), cfg.get('post', 0.12), cfg.get('min_gap', 0.2)
    START, END = cfg.get('start', 0) or 0, cfg.get('end') or 1e9
    drop = expand(cfg.get('drop'))
    passages = cfg.get('passages') or [[0, len(W) - 1]]
    for (a1, b1), (a2, b2) in zip(passages, passages[1:]):
        if a2 <= b1: die(f'passages must be in source order and not overlap: {[a1, b1]} then {[a2, b2]}')

    sel = [k for p0, p1 in passages for k in range(p0, min(p1, len(W) - 1) + 1)
           if k not in drop and W[k]['start'] >= START and W[k]['end'] <= END]
    if not sel: die('nothing selected')
    chosen = set(sel)
    runs, cur = [], [sel[0]]
    for k in sel[1:]:
        if k == cur[-1] + 1: cur.append(k)
        else: runs.append(cur); cur = [k]
    runs.append(cur)

    def lo(i):   # earliest start for word i: after the previous word (kept or not)
        return W[i - 1]['end'] + 0.02 if i > 0 else 0.0

    def hi(j):   # latest end after word j: before the next word starts
        return W[j + 1]['start'] - 0.05 if j + 1 < len(W) else W[j]['end'] + 1.0

    keeps = []
    for r in runs:
        s = max(W[r[0]]['start'] - PRE, lo(r[0]))
        for p, k in zip(r, r[1:]):
            if W[k]['start'] - W[p]['end'] > GAP:
                keeps.append([s, min(W[p]['end'] + POST, hi(p))])
                s = max(W[k]['start'] - PRE, lo(k))
        keeps.append([s, min(W[r[-1]]['end'] + POST, hi(r[-1]))])

    # merge close pieces, unless a word that is not kept sits between them
    m = []
    for s, e in sorted(keeps):
        if m and s <= m[-1][1] + MG and not any(i not in chosen and W[i]['start'] < s and W[i]['end'] > m[-1][1] for i in range(len(W))):
            m[-1][1] = max(m[-1][1], e)
        else:
            m.append([s, e])
    # a word that is not kept must not leak in through the pads
    for k in m:
        for i in range(len(W)):
            if i in chosen: continue
            d = W[i]
            if k[0] < d['end'] and d['start'] < k[1]:
                if d['start'] >= k[0] + 0.05: k[1] = min(k[1], d['start'])
                else: k[0] = max(k[0], d['end'])
    keeps = [[round(s, 3), round(e, 3)] for s, e in m if e - s > 0.08]

    fills = []
    if cfg.get('fillers', True):
        if not os.path.exists(wav): die(f'analysis wav not found: {wav}')
        keeps, fills = trim_fillers(keeps, find_fillers(wav, lang=cfg.get('lang', 'auto')), W)
    keeps = snap_keeps(keeps, src)

    def remap(t):
        acc = 0.0
        for s, e in keeps:
            if t < s: return acc
            if t <= e: return acc + t - s
            acc += e - s
        return acc

    fix = {int(k): v for k, v in (cfg.get('fix') or {}).items()}
    words = [{'i': k, 'word': fix.get(k, W[k]['word']), 'cs': round(remap(W[k]['start']), 3),
              'ce': round(remap(W[k]['end']), 3)} for k in sel]
    seams, acc = [], 0.0
    for n, (s, e) in enumerate(keeps[:-1]):
        acc += e - s
        seams.append({'t': round(acc, 3), 'removed': round(keeps[n + 1][0] - e, 3)})
    D = sum(e - s for s, e in keeps)
    off, fps = stream_starts(src)
    save_json(out_path, {'src': src, 'speed': SP, 'fps': fps, 'audio_offset': round(off, 4), 'keeps': keeps,
                         'fillers': fills, 'words': words, 'seams': seams, 'duration': round(D, 3),
                         'lang': cfg.get('lang', 'auto')})
    est = [f"[{k}]{W[k]['word']}" for k in sel if W[k].get('src', '').startswith('est')]
    print(f'{len(keeps)} pieces, {len(seams)} seams, kept {D:.1f} s of {W[sel[-1]]["end"] - W[sel[0]]["start"]:.1f} s '
          f'-> {D / SP:.1f} s at {SP}x')
    print(f'fillers cut: {len(fills)}, {sum(e - s for s, e in fills):.1f} s;  audio offset {off:+.3f} s, {fps:g} fps')
    if est: print('kept words with estimated timing (listen to them):', ' '.join(est))
    print('->', out_path)


if __name__ == '__main__':
    main()
