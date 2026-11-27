"""Listen to every seam: whisper re-transcribes a short window around each join of the rendered cut and the
result is printed next to the words the plan expects there.

usage: python3 seams.py cutplan.json cut.mp4 [--window 3] [--lang ru] [--out seams.txt] [--speed S]

Run it on the render BEFORE captions/music are added. Short windows, no VAD: a whole-file transcript (with VAD,
and even without it) silently skips phrases, which hides exactly the errors this check is for.

Each line: time in the cut | words before ‖ words after (plan) | what whisper heard | flag
A seam is flagged CHECK when the word right before or right after the seam is not heard (words of 1-2 letters
are skipped for the next one), when fewer than 60 % of the planned words are heard, or when the same word is
heard twice in a row where the plan has it once (a double from the neighbouring take). A clipped word usually
shows up exactly as a missing edge word: "учили пойти ‖ в этот" heard as "учили в этот". The flag is a hint, not a verdict:
read every line, and for flagged ones listen (or ask the human to listen) and measure levels around the seam.
A leftover word at a seam can come from the NEXT piece's start pad reaching back into the previous phrase,
not only from the previous end.
Exit code 0 always; the last line says how many seams were flagged.
"""
import argparse, difflib, os, tempfile
from common import FF, load_json, norm, sh, whisper_text


def heard_word(w, hn):
    """fuzzy: whisper spells differently, adds endings, splits or fuses words"""
    return any(w == h or (len(w) > 3 and (h.startswith(w[:4]) or w.startswith(h[:4]) and len(h) > 3))
               or difflib.SequenceMatcher(None, w, h).ratio() >= 0.75 for h in hn)


def edge(words, last):
    seq = [norm(x) for x in words if norm(x)]
    seq = seq[::-1] if last else seq
    return next((x for x in seq if len(x) > 2), seq[0] if seq else None)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cutplan'); ap.add_argument('video')
    ap.add_argument('--window', type=float, default=3.0)
    ap.add_argument('--lang')
    ap.add_argument('--out')
    ap.add_argument('--speed', type=float)
    a = ap.parse_args()
    p = load_json(a.cutplan)
    SP = a.speed or p.get('speed', 1.0)
    lang = a.lang or p.get('lang', 'auto')
    ws = [x for x in p['words'] if x['word']]
    half = a.window / 2
    lines, flagged = [], 0
    fd, tmp = tempfile.mkstemp(suffix='.wav'); os.close(fd)
    for s in p['seams']:
        t = s['t']                                    # cut time before the speed-up
        reach = half * SP
        before = [x['word'] for x in ws if t - reach < x['ce'] <= t + 0.01]
        after = [x['word'] for x in ws if t - 0.01 <= x['cs'] < t + reach]
        st = max(0.0, t / SP - half)
        sh([FF, '-v', 'error', '-y', '-ss', f'{st:.3f}', '-t', f'{a.window}', '-i', a.video, '-vn', '-ac', '1', '-ar', '16000', tmp])
        heard = whisper_text(tmp, lang)
        hn = [norm(x) for x in heard.split() if norm(x)]
        plan = [norm(x) for x in before + after if norm(x)]
        inner = plan[1:-1] or plan                    # edge words may be half outside the window
        got = sum(1 for x in inner if heard_word(x, hn)) / max(1, len(inner))
        doubled = [x for x, y in zip(hn, hn[1:]) if x == y and len(x) > 2 and plan.count(x) < 2]
        missing = [x for x in (edge(before, True), edge(after, False)) if x and not heard_word(x, hn)]
        flag = 'CHECK' if got < 0.6 or doubled or missing else 'ok'
        flagged += flag != 'ok'
        why = ([f'heard {round(got * 100)}%'] if got < 0.6 else []) + ([f'double: {",".join(doubled)}'] if doubled else []) \
            + ([f'not heard: {",".join(missing)}'] if missing else [])
        lines.append(f"{t / SP:7.2f}s | {' '.join(before)} ‖ {' '.join(after)} | {heard} | {flag}"
                     f"{' (' + '; '.join(why) + ')' if why else ''}")
        print(lines[-1], flush=True)
    os.remove(tmp)
    summary = f'{len(p["seams"])} seams, {flagged} flagged CHECK'
    print(summary)
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.cutplan)), 'seams.txt')
    with open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines + [summary]) + '\n')
    print('->', out)


if __name__ == '__main__':
    main()
