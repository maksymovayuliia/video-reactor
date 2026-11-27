"""Captions from the cut plan: an .srt for the platforms, optionally an .ass file burned into the video.

usage:
  python3 captions.py cutplan.json out.srt
  python3 captions.py cutplan.json out.srt --ass out.ass --style vertical|horizontal
                      [--font "Arial"] [--size 80] [--margin 480] [--no-accent]
                      [--burn in.mp4 out.mp4]

Times are final times: word time in the cut / speed. Text comes from the plan's words, where "fix" was already
applied; an empty word ("") is skipped, which is how a word whisper split in two is hidden.
Captions are only as good as the transcript: names, brands and UI words are where whisper errs, so read the
.srt (or view.py on the cutplan) and put fixes into the plan's "fix" before burning anything.

.srt: phrases up to ~34 characters, broken at sentence ends, at pauses > 0.5 s, after a comma when long.
.ass vertical: 1..3 words per chunk (break on punctuation, pause > 0.3 s, or 18 characters), large bold white,
     bottom third above the area the Reels/TikTok interface covers (margin 480 px at 1080x1920); in every other
     chunk its longest word (7+ letters) is set in regular weight instead of bold: accent by weight, not colour.
.ass horizontal: up to 4 words per chunk, smaller, near the bottom.
--burn needs an ffmpeg built with libass (check_env.py tells).
"""
import argparse, os, re
from common import FF, die, load_json, norm, probe, sh, srt_time


def ass_time(t):
    cs = int(round(max(0, t) * 100))
    return f'{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}'


def words_final(p):
    sp = p.get('speed', 1.0)
    return [dict(t=x['word'], s=x['cs'] / sp, e=x['ce'] / sp) for x in p['words'] if x['word'].strip()]


def srt_groups(ws):
    groups, cur = [], []
    for k, x in enumerate(ws):
        cur.append(x)
        txt = ' '.join(y['t'] for y in cur)
        nxt = ws[k + 1] if k + 1 < len(ws) else None
        if (not nxt or x['t'][-1] in '.!?…' or len(txt) > 34 or nxt['s'] - x['e'] > 0.5
                or (x['t'][-1] == ',' and len(txt) > 22)):
            groups.append(cur); cur = []
    return groups


def chunks(ws, max_words, max_chars, pause):
    out, cur = [], []
    for x in ws:
        if cur:
            pv = cur[-1]; txt = ' '.join(y['t'] for y in cur + [x])
            if re.search(r'[.,?!:;…]$', pv['t']) or x['s'] - pv['e'] > pause or len(cur) >= max_words or len(txt) > max_chars:
                out.append(cur); cur = []
        cur.append(x)
    if cur: out.append(cur)
    return out


def esc(t):
    return t.replace('\\', '\\\\').replace('{', '(').replace('}', ')')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cutplan'); ap.add_argument('srt')
    ap.add_argument('--ass'); ap.add_argument('--style', default='vertical', choices=['vertical', 'horizontal'])
    ap.add_argument('--font', default='Arial'); ap.add_argument('--size', type=int)
    ap.add_argument('--margin', type=int); ap.add_argument('--no-accent', action='store_true')
    ap.add_argument('--burn', nargs=2, metavar=('IN', 'OUT'))
    a = ap.parse_args()
    p = load_json(a.cutplan)
    ws = words_final(p)
    if not ws: die('no words in the plan')
    end_all = p['duration'] / p.get('speed', 1.0)

    gs = srt_groups(ws)
    lines = []
    for n, g in enumerate(gs):
        s, e = g[0]['s'], g[-1]['e'] + 0.15
        if n + 1 < len(gs): e = min(e, gs[n + 1][0]['s'] - 0.02)
        lines.append(f"{n + 1}\n{srt_time(s)} --> {srt_time(max(e, s + 0.3))}\n{' '.join(y['t'] for y in g)}\n")
    with open(a.srt, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print(f'{a.srt}: {len(lines)} subtitles')

    if not (a.ass or a.burn): return
    ass = a.ass or os.path.splitext(a.srt)[0] + '.ass'
    vert = a.style == 'vertical'
    if a.burn:
        info = probe(a.burn[0]); W, H = info['w'], info['h']
    else:
        W, H = (1080, 1920) if vert else (1920, 1080)
    size = a.size or (round(80 * W / 1080) if vert else round(56 * H / 1080))
    margin = a.margin if a.margin is not None else (round(480 * H / 1920) if vert else round(70 * H / 1080))
    ch = chunks(ws, 3, 18, 0.3) if vert else chunks(ws, 4, 34, 0.35)
    ev, flip = [], False
    for k, c in enumerate(ch):
        s = c[0]['s'] - 0.03
        e = max(c[-1]['e'], s + 0.35)
        e = min(e, ch[k + 1][0]['s'] - 0.03) if k + 1 < len(ch) else max(e, min(end_all, c[-1]['e'] + 0.6))
        best = max(range(len(c)), key=lambda i: len(norm(c[i]['t'])))
        long_ = len(norm(c[best]['t'])) >= 7
        acc = vert and not a.no_accent and long_ and flip
        if long_: flip = not flip
        txt = ' '.join(('{\\b0}' + esc(x['t']) + '{\\b1}') if acc and i == best else esc(x['t']) for i, x in enumerate(c))
        ev.append(f'Dialogue: 0,{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{txt}')
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{a.font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H8C000000,-1,0,0,0,100,100,0,0,1,0,{2 if vert else 1.5},2,{round(W * 0.08)},{round(W * 0.08)},{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(ass, 'w', encoding='utf-8') as f:
        f.write(head + '\n'.join(ev) + '\n')
    print(f'{ass}: {len(ev)} caption chunks, {a.style}, {a.font} {size}px, margin {margin}px')
    if a.burn:
        src, out = (os.path.abspath(x) for x in a.burn)
        d, name = os.path.split(os.path.abspath(ass))
        sh([FF, '-v', 'error', '-y', '-i', src, '-vf', "ass='" + name.replace("'", "") + "'", '-c:v', 'libx264', '-crf', '17', '-preset', 'fast',
            '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart', out], cwd=d)
        print(f'{out}: captions burned in')


if __name__ == '__main__':
    main()
