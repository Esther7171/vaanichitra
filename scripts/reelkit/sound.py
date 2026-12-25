"""Sound: decoding the voice, and the short effects (whoosh, swish, pop, tick, ding, thump, riser)."""
import subprocess

from .core import *  # noqa: F401,F403


def decode(ffmpeg, path):
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def _ready(y, peak):
    """Smooth the first and last moments so nothing clicks, and set the loudest point."""
    n = min(len(y) // 2, int(RATE * 0.004))
    if n:
        y[:n] *= np.linspace(0, 1, n)
        y[-n:] *= np.linspace(1, 0, n)
    return (y * (peak / (np.abs(y).max() + 1e-9))).astype(np.float32)


def _air(length, path, seed):
    """Noise pushed through a moving filter. path gives the pitch of the air in Hz over 0..1."""
    from scipy.signal import butter, sosfilt
    n = max(8, int(RATE * length))
    noise = np.random.default_rng(seed).standard_normal(n)
    centre = np.log2(path(np.linspace(0, 1, n)))
    y = np.zeros(n)
    for octave in np.arange(7.5, 13.6, 0.75):          # fixed bands, faded in and out as the pitch passes
        weight = np.clip(1 - np.abs(centre - octave) / 1.5, 0, 1)
        if weight.any():
            hz = 2 ** octave
            band = butter(1, (hz * 0.7, min(hz * 1.4, RATE * 0.45)), "band", fs=RATE, output="sos")
            y += sosfilt(band, noise) * weight * (1000 / hz) ** 0.5
    return y


def whoosh(length=0.5):
    """Air rushing past, for scene changes: rises to a peak, then falls away."""
    y = _air(length, lambda x: 350 + 2600 * np.sin(math.pi * x ** 0.8) ** 2, 7)
    return _ready(y * np.sin(np.linspace(0, math.pi, len(y))) ** 2, 0.30)


def swish(length=0.22):
    """A quick light flick, for a card or word sliding in."""
    y = _air(length, lambda x: 1500 + 4500 * x, 8)
    x = np.linspace(0, 1, len(y))
    return _ready(y * x ** 1.5 * (1 - x) ** 0.8, 0.16)


def pop(pitch=620.0):
    """A small round bubble, for things that land."""
    x = np.arange(int(RATE * 0.12)) / RATE
    turn = 2 * math.pi * pitch * (x + 0.25 * (1 - np.exp(-x * 70)) / 70)     # starts a little high, settles
    y = np.sin(turn) * np.exp(-x * 42) + 0.18 * np.sin(2 * turn) * np.exp(-x * 80)
    return _ready(y, 0.13)


def thump():
    """A deep soft hit, for the logo. The overtones let a phone speaker play some of it."""
    from scipy.signal import butter, sosfilt
    x = np.arange(int(RATE * 0.6)) / RATE
    turn = 2 * math.pi * (46 * x + 75 * (1 - np.exp(-x * 22)) / 22)
    y = np.tanh(1.8 * np.sin(turn) * np.exp(-x * 6.5))
    air = np.random.default_rng(9).standard_normal(len(x))
    y += 0.35 * sosfilt(butter(2, 900, fs=RATE, output="sos"), air) * np.exp(-x * 45)
    return _ready(y, 0.30)


def tick(high=False):
    """One clock tick, for a countdown. high=True is the brighter one for the last second."""
    x = np.arange(int(RATE * 0.07)) / RATE
    hz = 1900 if high else 1350
    y = np.sin(2 * math.pi * hz * x) * np.exp(-x * 95) + 0.4 * np.sin(2 * math.pi * hz * 2.7 * x) * np.exp(-x * 210)
    return _ready(y, 0.15)


def ding(pitch=1318.5):
    """A clear little bell, for a price or a tick mark."""
    x = np.arange(int(RATE * 1.1)) / RATE
    y = sum(size * np.sin(2 * math.pi * pitch * ratio * x) * np.exp(-x * fade)
            for ratio, size, fade in ((1, 1, 4.5), (1.003, 0.5, 4), (2.0, 0.35, 8), (3.01, 0.16, 13), (4.2, 0.07, 22)))
    return _ready(y, 0.14)


def riser(length=1.5):
    """Tension that climbs and stops dead: start it this many seconds before a reveal."""
    y = _air(length, lambda x: 300 * 2 ** (4.3 * x), 10)
    x = np.linspace(0, 1, len(y))
    y = y / (np.abs(y).max() + 1e-9)
    turn = 2 * math.pi * np.cumsum(180 * 2 ** (1.6 * x)) / RATE
    y += 0.22 * (np.sin(turn) + 0.5 * np.sin(turn * 1.503) + 0.3 * np.sin(turn * 2.004))
    return _ready(y * x ** 2.2, 0.24)


def wind(length=4.0):
    """Rushing air that swells and dies away, for a fall or a fast camera move."""
    from scipy import signal
    n = int(length * RATE)
    noise = np.random.default_rng(4).normal(0, 1, n)
    b, a = signal.butter(2, [180, 900], "band", fs=RATE)
    y = signal.lfilter(b, a, noise)
    x = np.linspace(0, 1, n)
    y *= np.sin(np.pi * x) ** 1.5 * (0.7 + 0.3 * np.sin(x * 40))
    return (y / (np.abs(y).max() or 1) * 0.16).astype(np.float32)


def add(track, sound, at):
    start = int(at * RATE)
    if start < 0 or start >= len(track):
        return
    end = min(len(track), start + len(sound))
    track[start:end] += sound[:end - start]
