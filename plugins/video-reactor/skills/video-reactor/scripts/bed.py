#!/usr/bin/env python3
"""Synthesized music bed and short sound effects (no samples, so no licences), and the mix under the voice.

usage:
  python3 bed.py bed out.wav --dur 30 [--bpm 80 --mood hope|calm|drive --seed 1]
  python3 bed.py sfx out.wav --kind pop|whoosh|whoosh_out|boom|click|ring|chime
  python3 bed.py mix video.mp4 bed.wav out.mp4 [--under 27]

bed: soft keys (one chord per bar), sub bass, quiet kick, brushed snare, swung hats, all under a 5 kHz low-pass
     with a slight tape wobble. Peak -3 dBFS; the level is set in the mix. Every note gets a short fade tail:
     a note cut off abruptly clicks. The bass is kept quiet on purpose: after loudness normalisation a loud bass
     pushes the mids down and on a phone speaker the music disappears.
sfx: pop / whoosh / chime for cards and inserts; whoosh (rising) before a crash zoom, whoosh_out (falling) out of
     a freeze frame, boom under a hook, click per list item, ring under a freeze frame.
mix: the bed --under dB below the voice (25..30 is a good range), fade in 0.6 s, fade out 2 s, result -14 LUFS.
Needs only numpy and scipy.
"""
import argparse, re, subprocess, sys
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt
from common import FF, FP

SR = 48000
MOODS = {   # chord midi notes, bass root
    "hope":  [([57, 60, 64, 67], 45), ([53, 57, 60, 64], 41), ([48, 52, 55, 59], 36), ([55, 59, 62, 66], 43)],  # Am7 Fmaj7 Cmaj7 G
    "calm":  [([50, 53, 57, 60], 38), ([55, 58, 62, 65], 43), ([48, 52, 55, 58], 36), ([53, 57, 60, 64], 41)],  # Dm7 Gm7 C7 Fmaj7
    "drive": [([52, 55, 59, 62], 40), ([48, 52, 55, 59], 36), ([55, 59, 62, 66], 43), ([50, 54, 57, 60], 38)],  # Em7 Cmaj7 G D7
}


def hz(m): return 440.0 * 2 ** ((m - 69) / 12)


def keys(f, dur, vel, rng):
    """sine + fast-decaying overtones, slight detune, slow tremolo"""
    t = np.arange(int(dur * SR)) / SR
    det = 1 + rng.uniform(-0.0015, 0.0015)
    x = np.sin(2 * np.pi * f * det * t) + 0.5 * np.sin(2 * np.pi * f / det * t)
    x += 0.30 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t / 0.3) + 0.10 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t / 0.12)
    env = np.minimum(t / 0.012, 1) * np.exp(-t / 1.8)
    return vel * x * env * (1 + 0.06 * np.sin(2 * np.pi * 3.7 * t))


def kick(rng):
    t = np.arange(int(0.35 * SR)) / SR
    f = 46 + 70 * np.exp(-t / 0.035)
    return 0.9 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12)


def noise_hit(dur, decay, lo, hi, rng):
    n = rng.standard_normal(int(dur * SR))
    sos = butter(2, [lo, hi], btype="band", fs=SR, output="sos")
    t = np.arange(n.size) / SR
    return sosfilt(sos, n) * np.exp(-t / decay)


def tail(x, sec=0.06):
    """soft fade at the end of a note so the cut-off does not click"""
    n = min(int(sec * SR), x.size); x = x.copy(); x[-n:] *= np.linspace(1, 0, n); return x


def place(buf, x, at):
    x = tail(x)
    i = int(at * SR)
    if i >= buf.size: return
    n = min(x.size, buf.size - i)
    buf[i:i + n] += x[:n]


def make_bed(dur, bpm, mood, seed):
    rng = np.random.default_rng(seed)
    beat = 60 / bpm; bar = 4 * beat
    total = dur + 2.0
    L = np.zeros(int(total * SR)); R = np.zeros_like(L)
    prog = MOODS[mood]
    for b in range(int(np.ceil(total / bar))):
        t0 = b * bar
        chord, root = prog[b % len(prog)]
        for k, m in enumerate(chord):          # chord notes slightly spread, like a played chord
            v = keys(hz(m), bar + 1.5, 0.16, rng)
            pan = 0.35 + 0.1 * k
            place(L, v * (1 - pan), t0 + 0.012 * k); place(R, v * pan, t0 + 0.012 * k)
        re_hit = keys(hz(chord[-1] + 12), beat * 1.5, 0.07, rng)   # quiet repeat on the "and" of beat 3
        place(L, re_hit * 0.6, t0 + 2.5 * beat); place(R, re_hit * 0.4, t0 + 2.5 * beat)
        for d in (0, 2):                       # bass on 1 and 3
            t = np.arange(int(beat * 2 * SR)) / SR
            bs = 0.16 * np.sin(2 * np.pi * hz(root) * t) * np.minimum(t / 0.01, 1) * np.exp(-t / 0.9)
            place(L, bs, t0 + d * beat); place(R, bs, t0 + d * beat)
        if b == 0:                             # first bar without drums: a soft entry
            continue
        for d in (0, 2.5):
            k_ = kick(rng) * 0.35; place(L, k_, t0 + d * beat); place(R, k_, t0 + d * beat)
        for d in (1, 3):
            s = noise_hit(0.25, 0.07, 1200, 5000, rng) * 0.22
            place(L, s, t0 + d * beat); place(R, s, t0 + d * beat)
        for e in range(8):                     # swung eighth hats
            at = t0 + e * beat / 2 + (0.06 * beat if e % 2 else 0)
            h = noise_hit(0.06, 0.018, 6000, 11000, rng) * (0.07 if e % 2 else 0.1) * rng.uniform(0.8, 1.1)
            place(L, h * 0.4, at); place(R, h * 0.6, at)
    out = np.stack([L, R], 1)
    t = np.arange(out.shape[0]) / SR             # tape wobble: slow delay modulation
    idx = np.clip(t * SR - (0.0015 * SR) * (1 + np.sin(2 * np.pi * 0.35 * t)), 0, out.shape[0] - 1)
    out = np.stack([np.interp(idx, np.arange(out.shape[0]), out[:, c]) for c in range(2)], 1)
    out = sosfilt(butter(2, 5000, fs=SR, output="sos"), out, axis=0)
    out = sosfilt(butter(2, 70, btype="high", fs=SR, output="sos"), out, axis=0)
    out = out[: int(dur * SR)]
    fade = min(int(1.5 * SR), out.shape[0]); out[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return out / np.abs(out).max() * 10 ** (-3 / 20)


def svf(x, fc, q=0.7):
    """state-variable band-pass with a per-sample centre frequency"""
    lp = bp = 0.0; y = np.zeros_like(x)
    for i in range(len(x)):
        f = 2 * np.sin(np.pi * fc[i] / SR)
        hp = x[i] - lp - q * bp; bp += f * hp; lp += f * bp; y[i] = bp
    return y


def make_sfx(kind, seed=1):
    rng = np.random.default_rng(seed)
    T = lambda d: np.arange(int(d * SR)) / SR
    if kind == "pop":
        t = T(0.12); f = 900 * np.exp(-t / 0.03) + 380
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.03)
    elif kind == "whoosh":                     # noise band sweeping up, lands at the end (crash zoom, whip)
        t = T(0.34); k = t / t[-1]
        env = np.sin(np.pi * np.clip(k, 0, 1) ** 1.6) ** 1.5
        x = svf(rng.standard_normal(len(t)), 350 * (9 ** k ** 1.4)) * env
    elif kind == "whoosh_out":                 # sweeping down, for leaving a freeze frame
        t = T(0.34); k = t / t[-1]
        env = (np.sin(np.pi * np.clip(k, 0, 1) ** 1.6) ** 1.5)[::-1]
        x = svf(rng.standard_normal(len(t)), 3000 / (8 ** k)) * env
    elif kind == "boom":                       # soft boom for a hook: falling sine + short transient
        t = T(0.7); ph = 2 * np.pi * np.cumsum(90 * (0.5 ** (t / 0.25))) / SR
        x = np.sin(ph) * np.exp(-t / 0.22) + 0.25 * rng.standard_normal(len(t)) * np.exp(-t / 0.008)
    elif kind == "click":
        t = T(0.06)
        x = np.sin(2 * np.pi * 2600 * t) * np.exp(-t / 0.007) + 0.4 * rng.standard_normal(len(t)) * np.exp(-t / 0.002)
    elif kind == "ring":                       # high bell for a freeze frame
        t = T(1.0)
        x = ((np.sin(2 * np.pi * 1760 * t) + 0.35 * np.sin(2 * np.pi * 2640 * t) + 0.15 * np.sin(2 * np.pi * 3520 * t))
             * np.exp(-t / 0.35) * np.minimum(1, t / 0.004))
    elif kind == "chime":
        t = T(1.2)
        x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t / dcy) for f, a, dcy in
                ((1318.5, 1, 0.5), (1975.5, 0.5, 0.35), (2637, 0.25, 0.2)))
    else:
        sys.exit(f"unknown sound {kind}")
    x = tail(np.asarray(x, float), 0.01)
    x = np.stack([x, x], 1)
    return x / (np.abs(x).max() + 1e-9) * 10 ** (-3 / 20)


def save(path, x):
    wavfile.write(path, SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))


def lufs(path):
    r = subprocess.run([FF, "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])


def mix(video, bed, out, under):
    dur = float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout)
    gain = (lufs(video) - under) - lufs(bed)
    fc = (f"[1:a]atrim=0:{dur},volume={gain:.2f}dB,afade=t=in:d=0.6,afade=t=out:st={max(0, dur - 2):.2f}:d=2[m];"
          f"[0:a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1:LRA=11[a]")
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-i", bed,
                    "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out], check=True)
    print(f"{out}: bed {gain:+.1f} dB, {under} dB under the voice, result {lufs(out):.1f} LUFS")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["bed", "sfx", "mix"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("--dur", type=float, default=30)
    ap.add_argument("--bpm", type=float, default=80)
    ap.add_argument("--mood", default="hope", choices=list(MOODS))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--kind", default="pop")
    ap.add_argument("--under", type=float, default=27)
    a = ap.parse_args()
    if a.cmd == "bed":
        save(a.args[0], make_bed(a.dur, a.bpm, a.mood, a.seed)); print(a.args[0], f"{a.dur:g} s, {a.mood}")
    elif a.cmd == "sfx":
        save(a.args[0], make_sfx(a.kind, a.seed)); print(a.args[0], a.kind)
    else:
        if len(a.args) < 3: sys.exit("mix needs: video.mp4 bed.wav out.mp4")
        mix(*a.args[:3], a.under)


if __name__ == "__main__":
    main()
