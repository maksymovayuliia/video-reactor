# Video Reactor

A Claude Code plugin that edits talking-head videos on your own machine. Drop a raw take into a folder,
say "edit my video", and Claude reads the transcript, picks the best takes, cuts pauses, slips, doubles
and "umm" sounds, joins everything without clicks or jumps, re-listens to every seam, levels the voice to
-14 LUFS, optionally adds a music bed and captions, and puts the result into `Готове/` ("Ready").
Nothing is ever published: you upload it yourself.

This is the system I edit my own videos with (vertical reels, several reels from one long take, YouTube
monologues, screen demos), generalised and stripped of my paths and branding. The skill instructions and
reference notes are in Russian; the scripts and their `--help` are in English.

## What it does
- **Word timings that hold at a seam:** whisper text (whisper.cpp or faster-whisper), parakeet word starts
  on Apple Silicon, word ends re-measured from the audio level. Plain whisper timings drift and clip words.
- **Cutting by meaning:** Claude reads an indexed transcript and writes a cut plan (passages, dropped words,
  caption fixes); pauses are cut from word timings with air pads, tiny pauses are left alone.
- **Hesitations found by sound:** ASR never writes "umm", so a steady, pitched, unchanging vowel is detected
  acoustically and trimmed without touching word onsets.
- **Frame-exact, click-free seams:** keeps snapped to the frame grid, audio cut at 1 ms, a 6 ms dip at every
  seam, and the webcam audio/video start offset (often ~0.2 s) applied.
- **Every seam re-transcribed** in a short window; a seam is flagged when an edge word is missing or doubled.
- **Separate clean voice** (lavalier, recorder) synced to the camera by cross-correlation, clock drift checked.
- **Voice levelling** and two-pass loudness normalisation to -14 LUFS.
- **Synthesized music bed and sound effects** (no samples, no licences), colour options as stills before
  rendering, .srt and burned-in captions, freeze frame, YouTube end screen, contact sheet and a final
  technical check.

## Install
```
/plugin marketplace add maksymovayuliia/video-reactor
/plugin install video-reactor@juliareactor
```
A local path also works:
`/plugin marketplace add ./video-reactor`.

Requirements: ffmpeg + ffprobe (libass for burned captions), Python 3 with numpy, scipy and Pillow, and
whisper.cpp (`whisper-cli` + a ggml model such as `ggml-large-v3-turbo-q5_0.bin`) or faster-whisper.
Optional on Apple Silicon: parakeet-mlx in its own venv. On first use Claude runs `check_env.py`, tells you
what is missing and asks before installing anything. Paths go in `VR_WHISPER_MODEL` and `VR_PARAKEET_PYTHON`.

## Use
Open Claude Code in the folder for your videos and say "let's set up video editing": Claude creates
`Сирі відео/` (raw), `Референси/` (references) and `Готове/` (ready) and builds `style.md` with you from
3-5 reference videos (techniques, not their look). Then put a take into `Сирі відео/` and ask, for example,
"edit take01 into a one-minute reel", "make three reels from this long take", "YouTube video plus three
shorts", "just remove the pauses and umms", "level the sound in this video".

Claude cannot hear: it works from transcripts and level plots, and its report lists the seams and words
you should listen to.

## Not included
My animated titles and overlays are built in a separate Remotion project tied to my brand and are not part
of this kit; neither are face-following crops, teeth whitening, voice cloning or thumbnails. Everything runs
locally; no video leaves your machine.

Plugin layout follows [claude-easy-video-skills](https://github.com/uvallie/claude-easy-video-skills)
by Alina Uvarova. MIT licence, © 2026 Yulia Maksymova.
