"""Speak text with a chosen accent or language. Part of the vaanichitra skill.

Usage:
  python voice.py --list
  python voice.py --voice hindi-female --text "नमस्ते" --out line.mp3
  python voice.py --voice british-male --file script.txt --out narration.mp3 --srt narration.srt
  python voice.py --voice indian-male --rate=-10% --text "Hello" --out slow.mp3

Needs: pip install edge-tts. The text is sent to Microsoft to be spoken.
Names starting with kokoro- run on this PC instead and send nothing out. Their two model
files are looked for in the folder named by VAANICHITRA_MODELS, then in ../models.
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
    "kokoro-british-male-2": ("bm_lewis", "en-gb"),
    # Naturally low voices. Add --deep (or "voice_fx": "deep" in a reel) for a heavier, storyteller sound.
    "kokoro-deep-male": ("am_onyx", "en-us"),
    "kokoro-deep-male-2": ("am_fenrir", "en-us"),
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
MODEL_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
MODEL_LINK = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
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


def utf8_output():
    """Print any script safely, even where the terminal's own encoding cannot hold it."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def kokoro_files():
    """The two Kokoro model files, or a clear message saying where to get them."""
    own = os.environ.get("VAANICHITRA_MODELS")
    folders = [os.path.expanduser(own)] if own else []
    folders.append(MODELS)
    for folder in folders:
        paths = [os.path.join(folder, name) for name in MODEL_FILES]
        if all(os.path.isfile(p) for p in paths):
            return paths
    sys.exit("Kokoro model files are missing. Looked in:\n  " + "\n  ".join(folders)
             + "\nDownload both files into one of those folders, or set VAANICHITRA_MODELS to the folder they are in:\n  "
             + "\n  ".join(MODEL_LINK + name for name in MODEL_FILES))


def speak_kokoro(text, voice, rate, out, srt):
    """Speak on this PC. Each sentence is made on its own, so its caption time is exact."""
    model, voices = kokoro_files()
    try:
        import numpy as np
        import soundfile as sf
        from kokoro_onnx import Kokoro
    except ImportError as err:
        sys.exit(f"The Kokoro voices need a package that is not installed ({err}). "
                 "Run: pip install kokoro-onnx soundfile")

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


def deepen(path, drop=0.91, hall=True):
    """Make a finished voice file lower and heavier without changing its speed, with a soft hall around it.
    drop is the pitch factor: 0.91 is about one and a half notes down. The file is replaced."""
    import subprocess
    import quick_video
    ffmpeg = quick_video.find_tool("ffmpeg")
    rate = int(subprocess.run([quick_video.find_tool("ffprobe"), "-v", "error", "-select_streams", "a:0",
                               "-show_entries", "stream=sample_rate", "-of", "csv=p=0", path],
                              capture_output=True, text=True, check=True).stdout.strip() or 24000)
    chain = [f"asetrate={rate}*{drop}", "aresample=48000", f"atempo={1 / drop:.4f}",
             "bass=g=5:f=110", "highshelf=g=-2:f=7000"]
    if hall:
        chain.append("aecho=0.8:0.5:60|140:0.18|0.10")
    chain.append("alimiter=limit=0.9")
    root, ext = os.path.splitext(path)
    made = root + ".deep" + ext
    subprocess.run([ffmpeg, "-y", "-v", "error", "-i", path, "-af", ",".join(chain), made], check=True)
    os.replace(made, path)


async def speak(text, voice, rate, pitch, out, srt):
    if voice.startswith("kokoro:"):
        return speak_kokoro(text, voice, rate, out, srt)
    try:
        import aiohttp
        import edge_tts
        from edge_tts.exceptions import EdgeTTSException
    except ImportError as err:
        sys.exit(f"The online voices need a package that is not installed ({err}). Run: pip install edge-tts")

    try:
        talk = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    except (TypeError, ValueError) as err:
        sys.exit(f"The voice settings were not accepted: {err}")
    subs = edge_tts.SubMaker()
    spoken = bytearray()                               # written only when complete, so a failure leaves no half file
    try:
        async for chunk in talk.stream():
            if chunk["type"] == "audio":
                spoken += chunk["data"]
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                subs.feed(chunk)
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, EdgeTTSException) as err:
        sys.exit(f"The online voice service could not be used ({type(err).__name__}: {err}).\n"
                 "Check the internet connection, or use a voice that runs on this PC, such as kokoro-american-female.")
    with open(out, "wb") as audio:
        audio.write(spoken)
    if srt:
        with open(srt, "w", encoding="utf-8") as f:
            f.write(subs.get_srt())


def main():
    utf8_output()
    p = argparse.ArgumentParser(description="Speak text in a chosen accent or language.")
    p.add_argument("--list", action="store_true", help="show the voice names")
    p.add_argument("--voice", default=DEFAULT)
    p.add_argument("--text")
    p.add_argument("--file", help="UTF-8 text file to read instead of --text")
    p.add_argument("--out", default="voice.mp3")
    p.add_argument("--srt", help="also write subtitles to this .srt file")
    p.add_argument("--rate", default="+0%", help="speed, written as --rate=-10%% or --rate=+15%%")
    p.add_argument("--pitch", default="+0Hz", help="pitch, written as --pitch=-2Hz or --pitch=+3Hz")
    p.add_argument("--deep", action="store_true", help="lower, heavier voice with a soft hall (good for stories)")
    a = p.parse_args()

    if a.list:
        for short, full in VOICES.items():
            print(f"{short:26} {full}")
        for short, (name, lang) in KOKORO.items():
            print(f"{short:26} {name} ({lang}, on this PC)")
        return
    text = a.text
    if a.file:
        with open(a.file, encoding="utf-8-sig") as f:
            text = f.read()
    if not text or not text.strip():
        sys.exit("Give --text or --file.")
    asyncio.run(speak(text.strip(), resolve(a.voice), a.rate, a.pitch, a.out, a.srt))
    if a.deep:
        deepen(a.out)
    print(f"saved {a.out}" + (f" and {a.srt}" if a.srt else ""))


if __name__ == "__main__":
    main()
