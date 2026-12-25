"""Speak text with a chosen accent or language. Part of the vaanichitra skill.

Usage:
  python voice.py --list
  python voice.py --voice hindi-female --text "नमस्ते" --out line.mp3
  python voice.py --voice british-male --file script.txt --out narration.mp3 --srt narration.srt
  python voice.py --voice indian-male --rate=-10% --text "Hello" --out slow.mp3

Needs: pip install edge-tts. The text is sent to Microsoft to be spoken.
Names starting with kokoro- run on this PC instead and send nothing out.
"""
import argparse
import asyncio
import os
import re
import sys

VOICES = {
    "indian-male": "en-IN-PrabhatNeural",
    "indian-female": "en-IN-NeerjaNeural",
    "british-male": "en-GB-OliverNeural",
    "british-female": "en-GB-HollieNeural",
    "american-male": "en-US-GuyNeural",
    "american-female": "en-US-JennyNeural",
    "australian-male": "en-AU-WilliamMultilingualNeural",
    "australian-female": "en-AU-NatashaNeural",
    "irish-male": "en-IE-ConnorNeural",
    "irish-female": "en-IE-EmilyNeural",
    "hindi-male": "hi-IN-MadhurNeural",
    "hindi-female": "hi-IN-SwaraNeural",
    "marathi-male": "mr-IN-ManoharNeural",
    "marathi-female": "mr-IN-AarohiNeural",
    "gujarati-male": "gu-IN-NiranjanNeural",
    "gujarati-female": "gu-IN-DhwaniNeural",
    "bengali-male": "bn-IN-BashkarNeural",
    "bengali-female": "bn-IN-TanishaaNeural",
    "tamil-male": "ta-IN-ValluvarNeural",
    "tamil-female": "ta-IN-PallaviNeural",
    "telugu-male": "te-IN-MohanNeural",
    "telugu-female": "te-IN-ShrutiNeural",
    "kannada-male": "kn-IN-GaganNeural",
    "kannada-female": "kn-IN-SapnaNeural",
    "malayalam-male": "ml-IN-MidhunNeural",
    "malayalam-female": "ml-IN-SobhanaNeural",
    "urdu-male": "ur-IN-SalmanNeural",
    "urdu-female": "ur-IN-GulNeural",
    "russian-male": "ru-RU-DmitryNeural",
    "russian-female": "ru-RU-SvetlanaNeural",
}
DEFAULT = "indian-male"

# Kokoro voices run on this PC, with no internet. Each is (voice, language).
# They need: pip install kokoro-onnx soundfile, and the two model files in ../models.
KOKORO = {
    "kokoro-hindi-female": ("hf_alpha", "hi"),
    "kokoro-hindi-female-2": ("hf_beta", "hi"),
    "kokoro-hindi-male": ("hm_omega", "hi"),
    "kokoro-hindi-male-2": ("hm_psi", "hi"),
    "kokoro-american-female": ("af_heart", "en-us"),
    "kokoro-american-male": ("am_michael", "en-us"),
    "kokoro-british-female": ("bf_emma", "en-gb"),
    "kokoro-british-male": ("bm_george", "en-gb"),
    # Not official Kokoro languages: a Hindi voice reads the language's own sounds. Check by ear.
    "kokoro-bengali-female": ("hf_alpha", "bn"),
    "kokoro-bengali-male": ("hm_omega", "bn"),
    "kokoro-marathi-female": ("hf_alpha", "mr"),
    "kokoro-marathi-male": ("hm_omega", "mr"),
    "kokoro-gujarati-female": ("hf_beta", "gu"),
    "kokoro-gujarati-male": ("hm_psi", "gu"),
    "kokoro-tamil-female": ("hf_beta", "ta"),
    "kokoro-tamil-male": ("hm_psi", "ta"),
}
MODELS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
SENTENCE_END = re.compile(r"(?<=[\u0964.!?])\s+")


def resolve(name):
    """Accept a short name from VOICES or a full edge-tts voice id."""
    key = name.strip().lower().replace(" ", "-").replace("_", "-")
    if key in VOICES:
        return VOICES[key]
    if key in KOKORO:
        return "kokoro:" + ":".join(KOKORO[key])
    if name.startswith("kokoro:"):
        return name
    if name.count("-") >= 2 and name.endswith("Neural"):
        return name
    sys.exit(f"Unknown voice '{name}'. Run with --list to see the choices.")


def stamp(seconds):
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def speak_kokoro(text, voice, rate, out, srt):
    """Speak on this PC. Each sentence is made on its own, so its caption time is exact."""
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    model, voices = os.path.join(MODELS, "kokoro-v1.0.onnx"), os.path.join(MODELS, "voices-v1.0.bin")
    if not (os.path.isfile(model) and os.path.isfile(voices)):
        sys.exit(f"Kokoro model files are missing from {MODELS}.")
    _, name, lang = voice.split(":")
    speed = 1.0 + float(rate.strip("%")) / 100
    engine = Kokoro(model, voices)
    parts, cues, at, rate_hz = [], [], 0.0, 24000
    for line in [x.strip() for x in SENTENCE_END.split(text) if x.strip()]:
        audio, rate_hz = engine.create(line, voice=name, speed=speed, lang=lang)
        gap = np.zeros(int(rate_hz * 0.3), dtype=audio.dtype)
        cues.append((at, at + len(audio) / rate_hz, line))
        parts += [audio, gap]
        at += (len(audio) + len(gap)) / rate_hz
    sf.write(out, np.concatenate(parts), rate_hz)
    if srt:
        with open(srt, "w", encoding="utf-8") as f:
            for i, (start, end, line) in enumerate(cues):
                f.write(f"{i + 1}\n{stamp(start)} --> {stamp(end)}\n{line}\n\n")


async def speak(text, voice, rate, pitch, out, srt):
    if voice.startswith("kokoro:"):
        return speak_kokoro(text, voice, rate, out, srt)
    import edge_tts

    talk = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    subs = edge_tts.SubMaker()
    with open(out, "wb") as audio:
        async for chunk in talk.stream():
            if chunk["type"] == "audio":
                audio.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                subs.feed(chunk)
    if srt:
        with open(srt, "w", encoding="utf-8") as f:
            f.write(subs.get_srt())


def main():
    p = argparse.ArgumentParser(description="Speak text in a chosen accent or language.")
    p.add_argument("--list", action="store_true", help="show the voice names")
    p.add_argument("--voice", default=DEFAULT)
    p.add_argument("--text")
    p.add_argument("--file", help="UTF-8 text file to read instead of --text")
    p.add_argument("--out", default="voice.mp3")
    p.add_argument("--srt", help="also write subtitles to this .srt file")
    p.add_argument("--rate", default="+0%", help="speed, written as --rate=-10%% or --rate=+15%%")
    p.add_argument("--pitch", default="+0Hz", help="pitch, written as --pitch=-2Hz or --pitch=+3Hz")
    a = p.parse_args()

    if a.list:
        for short, full in VOICES.items():
            print(f"{short:26} {full}")
        for short, (name, lang) in KOKORO.items():
            print(f"{short:26} {name} ({lang}, on this PC)")
        return
    text = a.text
    if a.file:
        with open(a.file, encoding="utf-8") as f:
            text = f.read()
    if not text or not text.strip():
        sys.exit("Give --text or --file.")
    asyncio.run(speak(text.strip(), resolve(a.voice), a.rate, a.pitch, a.out, a.srt))
    print(f"saved {a.out}" + (f" and {a.srt}" if a.srt else ""))


if __name__ == "__main__":
    main()
