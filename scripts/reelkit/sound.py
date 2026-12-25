"""Sound: decoding the voice, and the whoosh, pop and thump effects."""
import subprocess

from .core import *  # noqa: F401,F403


def decode(ffmpeg, path):
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def whoosh(length=0.5):
    from scipy.signal import butter, lfilter
    n = int(RATE * length)
    noise = np.random.default_rng(7).standard_normal(n).astype(np.float32)
    b, a = butter(2, [500 / (RATE / 2), 5000 / (RATE / 2)], btype="band")
    shape = np.sin(np.linspace(0, math.pi, n)) ** 2
    return (lfilter(b, a, noise) * shape * 0.16).astype(np.float32)


def pop(pitch=620.0):
    n = int(RATE * 0.11)
    x = np.arange(n) / RATE
    return (np.sin(2 * math.pi * pitch * x * (1 - x * 2.2)) * np.exp(-x * 42) * 0.14).astype(np.float32)


def thump():
    n = int(RATE * 0.5)
    x = np.arange(n) / RATE
    return (np.sin(2 * math.pi * (95 - 55 * x) * x) * np.exp(-x * 7) * 0.32).astype(np.float32)


def add(track, sound, at):
    start = int(at * RATE)
    if start < 0 or start >= len(track):
        return
    end = min(len(track), start + len(sound))
    track[start:end] += sound[:end - start]
