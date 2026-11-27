"""faster-whisper backend (alternative to whisper.cpp). Called by words.py / common.whisper_text when
VR_ASR=faster-whisper; runs inside the python that has faster-whisper installed (VR_FW_PYTHON).

usage: <python with faster-whisper> -I fw_words.py in.wav out.json [--lang ru] [--model large-v3-turbo] [--text]

out.json: {"text": "...", "words": [{"word", "start", "end"}]}. No VAD filter: VAD silently drops phrases.
Note: this backend was written against the faster-whisper API but is not exercised by the repo's own test run
(the reference machine uses whisper.cpp).
"""
import sys, json, os

wav, out = sys.argv[1], sys.argv[2]
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
lang = arg('--lang', 'auto')
model_name = arg('--model', os.environ.get('VR_FW_MODEL', 'large-v3-turbo'))

from faster_whisper import WhisperModel

m = WhisperModel(model_name, device='auto', compute_type='int8')
segs, _ = m.transcribe(wav, language=None if lang == 'auto' else lang, word_timestamps='--text' not in sys.argv,
                       vad_filter=False, beam_size=5)
text, words = [], []
for s in segs:
    text.append(s.text.strip())
    for w in (s.words or []):
        if w.word.strip():
            words.append({'word': w.word.strip(), 'start': round(w.start, 3), 'end': round(w.end, 3)})
with open(out, 'w', encoding='utf-8') as f:
    json.dump({'text': ' '.join(text), 'words': words}, f, ensure_ascii=False)
