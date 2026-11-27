"""Readable transcript for planning the cut.

usage:
  python3 view.py words.json [--pause 0.7]       source take: "(12.3s) [41]слово [42]слово ...",
                                                  a new line after every pause longer than --pause seconds
  python3 view.py cutplan.json                    the cut: words with their FINAL times (after the speed-up),
                                                  for chapters, captions fixes, freeze frames, titles

The [index] is what cut plans use in "passages", "drop" and "fix".
"""
import argparse
from common import load_json


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file'); ap.add_argument('--pause', type=float, default=0.7)
    a = ap.parse_args()
    d = load_json(a.file)
    if isinstance(d, dict) and 'keeps' in d:
        sp = d.get('speed', 1.0)
        line, last = [], None
        for x in d['words']:
            t, e = x['cs'] / sp, x['ce'] / sp
            if last is not None and t - last > 0.5 or len(line) > 14:
                print(' '.join(line)); line = []
            if not line: line.append(f'({t:6.2f}s)')
            line.append(f'[{x["i"]}]{x["word"] or "∅"}')
            last = e
        print(' '.join(line))
        print(f'\n{len(d["words"])} words, {len(d["keeps"])} pieces, final length {d["duration"] / sp:.1f} s at {sp}x')
        return
    line, last = [], None
    for i, x in enumerate(d):
        if last is not None and x['start'] - last > a.pause:
            print(' '.join(line)); line = []
        if not line: line.append(f'\n({x["start"]:.1f}s)')
        flag = '?' if x.get('src', '').startswith('est') else ''
        line.append(f'[{i}]{x["word"]}{flag}')
        last = x['end']
    print(' '.join(line))


if __name__ == '__main__':
    main()
