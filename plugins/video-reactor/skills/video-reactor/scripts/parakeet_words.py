"""Word timings from NVIDIA parakeet-tdt (MLX build, Apple Silicon only). Called by words.py; runs inside
the python that has parakeet-mlx installed (VR_PARAKEET_PYTHON or --parakeet-python).

usage: <python with parakeet-mlx> -I parakeet_words.py in.wav out.json [--model mlx-community/parakeet-tdt-0.6b-v3]

out.json: [{"word", "start", "end"}]. Only the STARTS are trusted downstream: parakeet word ends stretch to
the next word, and its spelling is worse than whisper's (never use this text for captions).
"""
import sys, json

wav, out = sys.argv[1], sys.argv[2]
model = sys.argv[sys.argv.index('--model') + 1] if '--model' in sys.argv else 'mlx-community/parakeet-tdt-0.6b-v3'

from parakeet_mlx import from_pretrained

m = from_pretrained(model)
r = m.transcribe(wav, chunk_duration=120, overlap_duration=15)
words = []
for s in r.sentences:
    cur = None
    for tk in s.tokens:                    # tokens are word pieces; a leading space starts a new word
        if tk.text.startswith(' ') or cur is None:
            if cur: words.append(cur)
            cur = {'word': tk.text.strip(), 'start': round(tk.start, 3), 'end': round(tk.end, 3)}
        else:
            cur['word'] += tk.text
            cur['end'] = round(tk.end, 3)
    if cur: words.append(cur)
with open(out, 'w', encoding='utf-8') as f:
    json.dump([w for w in words if w['word']], f, ensure_ascii=False)
