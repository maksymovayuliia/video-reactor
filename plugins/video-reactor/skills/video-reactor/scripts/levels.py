"""Level strip of a stretch of audio with the word boundaries on it: how Claude "listens" to a doubtful seam.

usage: python3 levels.py src.wav FROM TO [--words words.json] [--step 0.02]

Prints one row per step: time, level in dB, a bar, and the word that starts or ends there. Speech sits around
-20..-35 dB, a pause near the room level (words.py prints it), a stop consonant inside a word ("т", "к", "п")
is a dip of only 40..100 ms. Use it when seams.py flags a seam or a word sounds clipped: find where the
word really starts/ends and put the corrected times into the plan's "retime" ({"23": [15.22, 15.70]}),
then run cut.py, render.py and seams.py again.
"""
import argparse
from common import levels_db, load_json


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('wav'); ap.add_argument('t0', type=float); ap.add_argument('t1', type=float)
    ap.add_argument('--words'); ap.add_argument('--step', type=float, default=0.02)
    a = ap.parse_args()
    db = levels_db(a.wav)
    W = load_json(a.words) if a.words else []
    marks = {}
    for i, w in enumerate(W):
        for t, tag in ((w['start'], f'[{i}] {w["word"]} >'), (w['end'], f'< [{i}] {w["word"]}')):
            if a.t0 <= t <= a.t1:
                marks.setdefault(round(round(t / a.step) * a.step, 3), []).append(tag)
    n = max(1, round(a.step / 0.01))
    k = int(a.t0 * 100)
    while k < min(int(a.t1 * 100), len(db)):
        v = float(db[k:k + n].max())
        t = round(k / 100, 3)
        bar = '#' * max(0, int((v + 70) / 2))
        print(f'{t:8.2f} {v:6.1f} {bar:<35} {" ".join(marks.get(round(round(t / a.step) * a.step, 3), []))}')
        k += n


if __name__ == '__main__':
    main()
