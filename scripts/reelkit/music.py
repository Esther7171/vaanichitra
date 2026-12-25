"""Background music for reels, made entirely in code. No samples, no downloads, no existing songs.

Every sound is built here from sine waves, saws and shaped noise, and every tune is picked by a
seeded random generator from simple rules, so the result carries no licence.

    bed(20, "luxury")            a finished stereo track, exactly 20 seconds long
    beats(20, "luxury")          the beat times of that same track, for snapping scene cuts
    duck(bed, voice)             turns the track down while the voice is speaking
    mixdown(voice, bed)          voice plus music, never clipping

Listen to a style (run from the scripts folder):
    python -m reelkit.music --style luxury --seconds 20 --out x.wav
"""
import math

import numpy as np
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import butter, lfilter, oaconvolve, sosfilt

from .core import RATE

# Each mood: its natural speed, how long the reverb rings, and a line for the help text.
STYLES = {
    "upbeat":    {"bpm": 116, "room": 1.3, "about": "bright and bouncy, for adverts"},
    "luxury":    {"bpm": 84,  "room": 2.6, "about": "slow and elegant, for fashion and jewellery"},
    "lofi":      {"bpm": 78,  "room": 1.1, "about": "soft and sleepy, for study videos"},
    "cinematic": {"bpm": 84,  "room": 3.2, "about": "starts small and builds to a big last hit"},
    "festive":   {"bpm": 108, "room": 1.5, "about": "Indian festive feel, hand drums over a drone"},
    "none":      {"bpm": 100, "room": 0.0, "about": "silence"},
}
LOUDNESS = -16.0      # every finished bed is brought to about this loudness (LUFS)
CEILING = 0.89        # and never peaks above this (about -1 dB)

MAJOR5, MINOR5 = (0, 2, 4, 7, 9), (0, 3, 5, 7, 10)     # five-note scales: no clashing notes
CHORDS = {"maj": (0, 4, 7), "min": (0, 3, 7), "add9": (0, 4, 7, 14), "madd9": (0, 3, 7, 14),
          "sus": (0, 5, 7), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10), "dom9": (0, 4, 10, 14),
          "maj9": (0, 4, 7, 11, 14), "m9": (0, 3, 7, 10, 14)}


# ---- timing ------------------------------------------------------------------------------------

def _grid(seconds, style, bpm=None):
    """(bpm, bars, time of the last hit). The music is whole bars, one last hit, then a fading tail."""
    if style not in STYLES:
        raise ValueError(f"unknown music style '{style}'. Use one of: {', '.join(STYLES)}")
    if not seconds > 0:
        raise ValueError("music length must be more than 0 seconds")
    if bpm is not None and not 40 <= bpm <= 220:
        raise ValueError("bpm must be between 40 and 220")
    shortest = min(1.2, seconds * 0.25)
    if bpm is not None:
        bars = int((seconds - shortest) * bpm / 240)
        return float(bpm), bars, bars * 240 / bpm
    # No speed asked for: nudge the natural speed by up to 6 percent so the last bar ends in the right
    # place, preferring an even number of bars and a tail of about two seconds.
    best = None
    for k in range(-12, 13):
        tempo = STYLES[style]["bpm"] * (1 + k * 0.005)
        most = int((seconds - shortest) * tempo / 240)
        for bars in range(max(0, most - 1), most + 1):
            tail = seconds - bars * 240 / tempo
            cost = abs(k) * 0.03 + abs(tail - 2.0) * 0.5 + (0.0, 0.5, 0.15, 0.5)[bars % 4]
            if best is None or cost < best[0]:
                best = (cost, tempo, bars)
    return best[1], best[2], best[2] * 240 / best[1]


def beats(seconds, style="upbeat", bpm=None):
    """Beat times in seconds for bed() with the same arguments. Four to a bar, so [::4] gives the bar
    starts. The last one is the closing hit, a good place for the logo or final card."""
    tempo, bars, _ = _grid(seconds, style, bpm)
    return [] if style == "none" else [k * 60 / tempo for k in range(bars * 4 + 1)]


# ---- small tools -------------------------------------------------------------------------------

def _time(seconds):
    return np.arange(max(1, int(seconds * RATE)), dtype=np.float64) / RATE


def _hz(note):
    return 440.0 * 2 ** ((note - 69) / 12)


def _low(x, hz, order=2):
    return sosfilt(butter(order, hz, "low", fs=RATE, output="sos"), x, axis=0)


def _high(x, hz, order=2):
    return sosfilt(butter(order, hz, "high", fs=RATE, output="sos"), x, axis=0)


def _band(x, lo, hi):
    return sosfilt(butter(2, (lo, hi), "band", fs=RATE, output="sos"), x, axis=0)


def _unit(x):
    return x / (np.abs(x).max() + 1e-9)


def _sine(turns):
    """Sine of a number of full turns. Dropping the whole turns first lets the fast short-number sine do
    the work with no loss you could hear."""
    return np.sin(((turns - np.floor(turns)) * (2 * math.pi)).astype(np.float32))


def _fade(t, speed):
    return np.exp((t * -speed).astype(np.float32))


def _edges(x, attack, release):
    """Smooth start and end, so a note never clicks."""
    a, r = min(len(x), int(attack * RATE)), min(len(x), int(release * RATE))
    if a:
        x[:a] *= 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, a))
    if r:
        x[-r:] *= 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, r))
    return x


def _sweep(x, amount, cutoffs=(350, 900, 2200, 5000)):
    """A low-pass filter that opens and closes: amount runs 0 (dark) to 1 (bright) over time."""
    place = np.clip(np.broadcast_to(amount, len(x)), 0, 1) * (len(cutoffs) - 1)
    out = np.zeros_like(x)
    for k, hz in enumerate(cutoffs):
        weight = np.clip(1 - np.abs(place - k), 0, 1)
        weight = weight.astype(x.dtype)
        out += _low(x, hz) * (weight[:, None] if x.ndim == 2 else weight)
    return out


def _loudness(x):
    """Loudness the way ears hear it (LUFS weighting), taken from the busier parts of the sound."""
    y = sosfilt([[1.53512485958697, -2.69169619938640, 1.19839281085285, 1, -1.69065929318241, 0.73248077421585],
                 [1, -2, 1, 1, -1.99004745483398, 0.99007225036621]], x, axis=0)
    power = (y ** 2).sum(axis=1) if y.ndim == 2 else 2 * y ** 2
    block = min(len(power), int(0.4 * RATE))
    return -0.691 + 10 * math.log10(_busy(power, block) + 1e-12)


def _busy(power, block):
    """Average power of the moments that matter: quiet gaps (10 dB under the loudest) do not count, so a
    track with four claps in it measures the same as one full of them."""
    blocks = power[:len(power) // block * block].reshape(-1, block).mean(axis=1)
    return float(blocks[blocks >= blocks.max() * 0.1].mean())


def _limit(x, ceiling=CEILING, reach=0.005):
    """Turn down just before a peak arrives and back up after it. The output never passes the ceiling."""
    peak = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    if peak.max() <= ceiling:
        return x
    size = 2 * int(reach * RATE) + 1
    gain = np.minimum(1.0, ceiling / np.maximum(peak, 1e-9))
    gain = uniform_filter1d(minimum_filter1d(gain, size), size)
    y = x * (gain[:, None] if x.ndim == 2 else gain)
    return np.clip(y, -ceiling, ceiling)


# ---- instruments: each returns one mono note ---------------------------------------------------

def _saw(hz, t, phase, wobble=None):
    """A sawtooth with its corner rounded off, so it stays smooth instead of gritty."""
    step = hz / RATE
    p = phase + hz * t
    if wobble is not None:
        p = p + wobble * hz
    p = (p - np.floor(p)).astype(np.float32)
    y = 2 * p - 1
    near = p < step
    q = p[near] / step
    y[near] -= 2 * q - q * q - 1
    near = p > 1 - step
    q = (p[near] - 1) / step
    y[near] -= q * q + 2 * q + 1
    return y


def _piano(hz, length, rng, soft=1.7):
    t = _time(length)
    y = np.zeros_like(t)
    for k in range(1, min(22, int(7000 / hz)) + 1):
        partial = k * hz * math.sqrt(1 + 0.0004 * k * k)          # real strings run slightly sharp
        size = k ** -soft * (0.2 + abs(math.sin(math.pi * k / 7.3)))
        fade = _fade(t, (0.7 + 0.32 * k) * (hz / 260) ** 0.5)
        y += size * fade * (_sine(partial * t) + 0.6 * _sine(partial * 1.0005 * t + k / 6))    # two strings beating
    hammer = _low(rng.standard_normal(len(t)), 1400) * np.exp(-t * 120)
    return _edges(_unit(y) + 0.10 * hammer, 0.003, 0.12)


def _keys(hz, length, rng):
    """Soft electric piano: one sine bending another."""
    t = _time(length)
    turn = 2 * math.pi * hz * t
    y = np.sin(turn + (0.9 * np.exp(-t * 3.5) + 0.12) * np.sin(turn)) * np.exp(-t * 1.5)
    y += 0.10 * np.sin(turn * 7.0) * np.exp(-t * 16) + 0.18 * np.sin(turn * 1.002) * np.exp(-t * 1.1)
    return _edges(_unit(y), 0.004, 0.10)


def _mallet(hz, length, rng):
    """Marimba-like: round body, a short woody knock on top."""
    t = _time(length)
    turn = 2 * math.pi * hz * t
    y = np.sin(turn) * np.exp(-t * 6) + 0.28 * np.sin(turn * 3.98) * np.exp(-t * 18)
    y += 0.10 * np.sin(turn * 2.0) * np.exp(-t * 9)
    y += 0.12 * _band(rng.standard_normal(len(t)), 700, 2600) * np.exp(-t * 150)
    return _edges(_unit(y), 0.0015, 0.05)


def _bell(hz, length, rng):
    t = _time(length)
    y = np.zeros_like(t)
    for ratio, size, fade in ((1, 1, 2.4), (2.0, 0.45, 3.6), (3.01, 0.22, 5.5), (4.17, 0.13, 9), (5.43, 0.07, 14)):
        if hz * ratio < 9000:
            y += size * _sine(hz * ratio * t) * _fade(t, fade)
    return _edges(_unit(y), 0.002, 0.15)


def _string(hz, length, rng, ring=0.996, bright=0.5):
    """A plucked string: a burst of noise going round a loop one wave long, losing its edge each time."""
    t = _time(length)
    loop = RATE / hz - (1 - bright)
    whole = int(loop)
    part = loop - whole
    burst = np.zeros(len(t))
    n = min(whole, len(t))
    burst[:n] = _low(rng.standard_normal(whole), 3800)[:n]
    burst[:n] -= burst[:n].mean()
    away = max(1, whole // 5)                                       # plucked a fifth of the way along
    burst[away:] -= 0.8 * burst[:-away].copy()
    feedback = ring * np.convolve((bright, 1 - bright), (1 - part, part))
    y = lfilter([1.0], np.concatenate(([1.0], np.zeros(whole - 1), -feedback)), burst)
    return _edges(_unit(y), 0.002, 0.08)


def _sitar(hz, length, rng, slide=0.0):
    """Buzzing string for the drone and the festive tune: the bright part drifts down through the
    overtones, which gives the shimmer of a tanpura."""
    t = _time(length)
    turn = hz * (t + slide * (np.exp(-t * 28) - 1) / 28)
    peak = 3 + 9 * _fade(t, 2.2)
    y = np.zeros_like(t)
    for k in range(1, min(26, int(6500 / hz)) + 1):
        glow = 0.25 + np.exp(-((k - peak) / 3.5) ** 2)
        y += k ** -0.75 * glow * _fade(t, 0.9 + 0.13 * k) * _sine(turn * k + k * k * 0.11)
    return _edges(_unit(y), 0.004, 0.15)


def _bass(hz, length, rng, bite=0.5):
    """Deep sine plus overtones that fade first. The overtones are what a phone speaker can play."""
    t = _time(length)
    y = _sine(hz * t).astype(np.float64)
    for k in range(2, 11):
        y += bite * k ** -0.9 * _sine(hz * k * t) * _fade(t, 1.5 + 1.6 * k)
    y = np.tanh(1.5 * y) * np.exp(-t * 0.9)
    return _edges(_low(_unit(y), 1800), 0.006, 0.05)


def _pad(hz, length, rng, attack=0.25, vibrato=0.0, voices=5):
    """A small crowd of slightly out of tune saws, spread left to right. Returns stereo."""
    t = _time(length)
    out = np.zeros((2, len(t)), dtype=np.float32)
    for k in range(voices):
        cents = (k - (voices - 1) / 2) * 5.0
        rate, start = 4.6 + 0.5 * rng.random(), rng.random()
        wobble = None
        if vibrato:
            wobble = vibrato * np.minimum(1, t / 0.8) * np.sin(2 * math.pi * (rate * t + start)) / (2 * math.pi * rate)
        y = _saw(hz * 2 ** (cents / 1200), t, rng.random(), wobble)
        side = k / (voices - 1)
        out[0] += y * math.cos(side * math.pi / 2)
        out[1] += y * math.sin(side * math.pi / 2)
    return _edges(out[0], attack, 0.35), _edges(out[1], attack, 0.35)


# ---- drums: shaped noise and falling sines -----------------------------------------------------

def _drop(t, start, end, speed):
    """A sine that falls quickly from one pitch to another: the body of every drum."""
    return np.sin(2 * math.pi * (end * t + (start - end) * (1 - np.exp(-t * speed)) / speed))


def _drum(name, rng):
    noise = rng.standard_normal
    if name == "kick":
        t = _time(0.42)
        y = np.tanh(1.8 * _drop(t, 190, 49, 32) * np.exp(-t * 8.5))
        y += 0.16 * _low(noise(len(t)), 3500) * np.exp(-t * 260)
    elif name == "softkick":
        t = _time(0.6)
        y = np.tanh(1.4 * _drop(t, 120, 44, 24) * np.exp(-t * 6))
        y += 0.05 * _low(noise(len(t)), 1500) * np.exp(-t * 180)
    elif name == "clap":
        t = _time(0.35)
        shape = 0.55 * np.exp(-t * 17)
        for at, size in ((0, 0.8), (0.010, 0.7), (0.021, 1.0)):    # several hands, not quite together
            shape += np.where(t >= at, size * np.exp(-(t - at) * 170), 0)
        y = (_band(noise(len(t)), 900, 2400) + 0.35 * _band(noise(len(t)), 2400, 7000)) * shape
    elif name == "snare":
        t = _time(0.32)
        y = 0.55 * _drop(t, 290, 182, 45) * np.exp(-t * 19)
        y += 0.42 * _band(noise(len(t)), 1100, 6500) * np.exp(-t * 17)
    elif name == "snap":
        t = _time(0.18)
        y = _band(noise(len(t)), 1500, 3300) * (np.exp(-t * 60) + 0.5 * np.exp(-np.abs(t - 0.012) * 350))
        y += 0.3 * np.sin(2 * math.pi * 1850 * t) * np.exp(-t * 90)
    elif name in ("hat", "openhat"):
        t = _time(0.32 if name == "openhat" else 0.09)
        metal = sum(np.sign(np.sin(2 * math.pi * hz * t + hz)) for hz in (3150, 4270, 5390, 6130, 7710))
        y = _low(_high(0.18 * metal + noise(len(t)), 6500), 12500)
        y *= np.exp(-t * (13 if name == "openhat" else 62))
    elif name == "shaker":
        t = _time(0.11)
        y = _band(noise(len(t)), 4200, 10500) * np.sin(np.pi * np.minimum(1, t / 0.075)) ** 1.5
    elif name == "cymbal":
        t = _time(2.4)
        metal = sum(np.sin(2 * math.pi * hz * t + hz) for hz in (2210, 2930, 3570, 4410, 5230, 6890, 8350))
        y = _band(noise(len(t)) + 0.12 * metal, 2600, 11000) * (np.exp(-t * 2.4) + 0.5 * np.exp(-t * 22))
    elif name == "taiko":
        t = _time(1.3)
        y = _drop(t, 105, 60, 18) * np.exp(-t * 4.2)
        for ratio, size, fade in ((1.59, 0.5, 8), (2.14, 0.32, 11), (2.92, 0.2, 16)):
            y += size * _drop(t, 105 * ratio, 62 * ratio, 18) * np.exp(-t * fade)
        y = np.tanh(1.5 * y) + 0.5 * _low(noise(len(t)), 900) * np.exp(-t * 38)
    elif name == "tom":
        t = _time(0.6)
        y = np.tanh(1.3 * _drop(t, 210, 104, 20) * np.exp(-t * 8)) + 0.2 * _low(noise(len(t)), 1800) * np.exp(-t * 70)
    elif name == "dhol":                                            # the deep side, a heavy bent stick
        t = _time(0.45)
        y = np.tanh(2.0 * _drop(t, 175, 76, 26) * np.exp(-t * 9)) + 0.25 * _drop(t, 420, 212, 40) * np.exp(-t * 22)
        y += 0.22 * _low(noise(len(t)), 2200) * np.exp(-t * 90)
    elif name == "stick":                                           # the high side, a thin cane
        t = _time(0.16)
        y = _band(noise(len(t)), 1400, 5200) * np.exp(-t * 55) + 0.5 * _drop(t, 620, 455, 60) * np.exp(-t * 34)
    elif name == "ge":                                              # tabla bass drum, pitch pushed up by the palm
        t = _time(0.6)
        turn = 2 * math.pi * (128 * t - 46 * (1 - np.exp(-t * 11)) / 11)
        y = (np.sin(turn) + 0.32 * np.sin(2 * turn) + 0.1 * np.sin(3 * turn)) * np.exp(-t * 6.5)
        y += 0.18 * _low(noise(len(t)), 900) * np.exp(-t * 75)
    elif name == "te":                                              # tabla, closed flat stroke
        t = _time(0.12)
        y = _band(noise(len(t)), 500, 2300) * np.exp(-t * 75) + 0.4 * _drop(t, 380, 300, 50) * np.exp(-t * 60)
    elif name == "jingle":                                          # small hand cymbals and ankle bells
        t = _time(0.7)
        y = np.zeros_like(t)
        for hz, fade in ((2870, 7), (4190, 8), (5310, 10), (6470, 12), (7920, 15)):
            y += np.sin(2 * math.pi * hz * (1 + 0.012 * noise()) * t) * np.exp(-t * fade)
        y += 0.8 * _high(noise(len(t)), 6000) * np.exp(-t * 45)
    else:
        raise KeyError(name)
    return _edges(_unit(y), 0.0006, 0.02)


def _tabla(hz, open_ring):
    """Tabla treble drum. Its loaded skin rings in whole-number overtones, so it sounds like a note."""
    t = _time(0.55)
    sizes = (1.0, 0.35, 0.14, 0.05) if open_ring else (0.28, 1.0, 0.55, 0.28)
    y = sum(size * np.sin(2 * math.pi * hz * (k + 1) * 1.004 ** k * t) * np.exp(-t * (7 + 5 * k))
            for k, size in enumerate(sizes))
    knock = _band(np.random.default_rng(3).standard_normal(len(t)), 1200, 4800) * np.exp(-t * 210)
    return _edges(_unit(y + 0.35 * knock), 0.0006, 0.03)


# ---- the song: tracks, notes and the final mix -------------------------------------------------

class _Song:
    def __init__(self, seconds, style, seed, bpm):
        self.n = max(1, int(round(seconds * RATE)))
        self.tempo, self.bars, self.end = _grid(seconds, style, bpm)
        self.beat = 60 / self.tempo
        self.tail = seconds - self.end
        self.rng = np.random.default_rng([int(seed) & 0xFFFFFFFF, sorted(STYLES).index(style)])
        self.noise = np.random.default_rng([int(seed) & 0xFFFFFFFF, 99])
        self.swing = 0.0
        self.tracks, self.kicks, self.made = {}, [], {}
        self.progression, self.key = [(0, "maj")], 48

    def pick(self, options):
        return options[int(self.rng.integers(len(options)))]

    def at(self, bar, step=0):
        """Time of a sixteenth-note step in a bar. Swing pushes every second step later."""
        return (bar * 4 + (step + (self.swing if step % 2 else 0)) / 4) * self.beat

    def put(self, track, sound, when, level=1.0, pan=0.0):
        """Add a mono sound (or a left and right pair) to a track. pan: -1 left, 1 right."""
        room = self.tracks.get(track)
        if room is None:
            room = self.tracks[track] = np.zeros((self.n, 2), dtype=np.float32)
        start = max(0, int(round(when * RATE)))
        if start >= self.n:
            return
        pair = isinstance(sound, tuple)
        turn = (pan + 1) * math.pi / 4
        for side, share in enumerate((1, 1) if pair else (math.cos(turn), math.sin(turn))):
            y = (sound[side] if pair else sound)[:self.n - start]
            room[start:start + len(y), side] += y * (level * share)

    def note(self, track, maker, pitch, when, length, level=1.0, pan=0.0, **how):
        """Play a pitched instrument. Notes that repeat are made once and reused."""
        length = round(length, 3)
        key = (maker.__name__, pitch, length, tuple(sorted(how.items())))
        if key not in self.made:
            self.made[key] = maker(_hz(pitch), length, self.noise, **how)
        self.put(track, self.made[key], when, level, pan)

    def hit(self, name, bar, step=0, level=1.0, pan=0.0, track="drums"):
        """Play a drum. Three versions of each take turns and the strength varies, like a real player."""
        key = (name, int(self.rng.integers(3)))
        if key not in self.made:
            self.made[key] = _drum(name, self.noise)
        when = self.at(bar, step)
        if name in ("kick", "softkick", "dhol", "taiko"):
            self.kicks.append(when)
        elif step % 4:
            when += self.rng.uniform(-0.003, 0.004)
        self.put(track, self.made[key], when, level * self.rng.uniform(0.88, 1.0), pan)

    def chord(self, bar):
        """(bass note, chord notes) for a bar. The closing hit always lands on the home chord."""
        if bar >= self.bars:
            root, kind = self.home
        elif bar == self.bars - 1 and self.bars > 2:
            root, kind = self.turn
        else:
            root, kind = self.progression[bar % len(self.progression)]
        return self.key + root, [self.key + root + x for x in CHORDS[kind]]

    def voicing(self, bar, low):
        """The chord's notes folded into one octave from low up, so chords move smoothly. In seventh
        chords the root is left to the bass, which keeps the middle open and warm."""
        _, notes = self.chord(bar)
        if len(notes) > 3 and (notes[3] - notes[0]) % 12 in (10, 11):
            notes = notes[1:]
        folded = {low + (x - low) % 12 for x in notes}
        # Two notes right next to each other would grate: lift the lower one an octave.
        return sorted(x + 12 if x + 1 in folded else x for x in folded)

    def tune(self, rhythms, scale, low, middle=6):
        """Make up a tune: two short phrases on one rhythm, laid out A A B A, following the chords."""
        rhythm = self.pick(rhythms)
        phrases = []
        for _ in range(2):
            place, phrase = middle + int(self.rng.integers(-1, 2)), []
            for _ in rhythm:
                phrase.append(place)
                place += int(self.rng.choice((-2, -1, -1, 1, 1, 2)))
                place = min(middle + 3, max(middle - 3, place))
            phrases.append(phrase)
        tune = {}
        for bar in range(self.bars):
            phrase = phrases[1] if bar // 2 % 4 == 2 else phrases[0]
            notes = {x % 12 for x in self.chord(bar)[1]}
            for (where, length), place in zip(rhythm, phrase):
                if where // 16 != bar % 2:
                    continue
                pitch = low + scale[place % len(scale)] + 12 * (place // len(scale))
                if where % 4 == 0 or length >= 4:                   # long and on-beat notes fit the chord
                    pitch = min((pitch + d for d in (0, -1, 1, -2, 2, -3, 3) if (pitch + d) % 12 in notes),
                                key=lambda x: abs(x - pitch), default=pitch)
                tune.setdefault(bar, []).append((where % 16, pitch, length))
        return tune

    def plan(self, intro):
        """How busy each bar is: 1 light, 2 full, 0 a short breath before the last part."""
        energy = [2] * self.bars
        for bar in range(min(intro, self.bars - 1)):
            energy[bar] = 1
        if self.bars >= 12:
            energy[4 * round(self.bars * 0.62 / 4) - 1] = 0
        return energy

    def rise(self, bar, level=1.0):
        """Noise that swells through a bar and lifts into the next one."""
        t = _time(self.beat * 4)
        x = t / t[-1]
        for side in (0, 1):
            y = _sweep(self.noise.standard_normal(len(t)), x, (500, 1200, 2800, 6000)) * x ** 2.5
            self.put("fx", _edges(_high(y, 300), 0.01, 0.02), self.at(bar), level, side * 1.6 - 0.8)

    def echo(self, track, steps=3, level=0.32, times=4):
        """Repeats that bounce from side to side."""
        room = self.tracks.get(track)
        if room is None:
            return
        dry, gap = room.copy(), int(steps * self.beat / 4 * RATE)
        for k in range(1, times + 1):
            if gap * k >= self.n:
                break
            dry = _low(dry, 3800, 1)
            y = dry[:self.n - gap * k] * level ** k
            room[gap * k:] += np.stack((y[:, 0] * 1.3, y[:, 1] * 0.5) if k % 2 else (y[:, 0] * 0.5, y[:, 1] * 1.3), axis=1)

    def pump(self, depth, length=0.30):
        """Dip on every kick, so the drum has room and the music breathes with the beat."""
        gain = np.ones(self.n)
        n = int(length * RATE)
        x = np.arange(n) / n
        shape = 1 - depth * np.minimum(1, x * 40) * (0.5 + 0.5 * np.cos(math.pi * x))
        for when in sorted(set(self.kicks)):
            start = int(when * RATE)
            part = gain[start:start + n]
            np.minimum(part, shape[:len(part)], out=part)
        return gain[:, None]

    def reverb(self, x, seconds):
        """A made-up room: noise dying away, high notes first, different in each ear."""
        t = _time(seconds)
        rng = np.random.default_rng(11)
        out = np.zeros_like(x)
        for side in (0, 1):
            raw = rng.standard_normal(len(t))
            room = _low(raw, 700) * np.exp(-t * 5.5 / seconds) * 1.2
            room += _band(raw, 700, 3000) * np.exp(-t * 6.9 / seconds)
            room += _band(raw, 3000, 8000) * np.exp(-t * 13 / seconds) * 0.7
            room *= np.minimum(1, t / 0.02)
            for _ in range(7):                                      # first few bounces off the walls
                room[int(rng.uniform(0.008, 0.06) * RATE)] += rng.uniform(-4, 4)
            room = np.concatenate((np.zeros(int(0.018 * RATE)), room / math.sqrt((room ** 2).sum())))
            out[:, side] = oaconvolve(_high(x[:, side], 180), room)[:self.n]
        return out

    def finish(self, mix, room, depth, fade_in, top=15000):
        """Balance the tracks and master them. mix: track -> (loudness in dB, reverb share, pump 0..1).
        Tracks are balanced by measured loudness, so no style depends on lucky level numbers."""
        gain = (1 - self.pump(depth)).astype(np.float32)
        dry, wet = np.zeros((self.n, 2)), np.zeros((self.n, 2), dtype=np.float32)
        for name, (level, send, dip) in mix.items():
            x = self.tracks.get(name)
            if x is None or not np.abs(x).max() > 0:
                continue
            # Ears hardly hear the deepest notes, but the speaker still has to move. Count them too, or a
            # track holding only a deep drum would be turned up far too much.
            deep = _low(x, 120)
            deep = 10 * math.log10(_busy((deep ** 2).sum(axis=1), min(self.n, int(0.4 * RATE))) + 1e-12) - 3
            x = x * 10 ** ((level - max(_loudness(x), deep)) / 20)
            if dip:
                x *= 1 - dip * gain
            dry += x
            wet += x * send
        x = _low(_high(dry + self.reverb(wet, room), 30), top)
        # Master: match the target loudness, round off the peaks, then limit.
        for _ in range(2):
            x = x * 10 ** ((LOUDNESS - _loudness(x)) / 20)
            loud = np.abs(x) > 0.5
            x[loud] = np.sign(x[loud]) * (0.5 + 0.45 * np.tanh((np.abs(x[loud]) - 0.5) / 0.45))
            x = _limit(x)
        t = np.arange(self.n) / RATE
        if fade_in:
            x *= np.sin(np.clip(t / fade_in, 0, 1) * math.pi / 2)[:, None]
        hold = self.end + 0.2 * self.tail                           # the last hit speaks, then fades away
        left = np.clip((t[-1] - t) / max(1e-3, t[-1] - hold), 0, 1)
        x *= ((0.5 - 0.5 * np.cos(math.pi * left)) ** 1.3)[:, None]
        return x.astype(np.float32)


# ---- the styles --------------------------------------------------------------------------------

def _upbeat(s):
    s.key = 48 + s.pick((0, 2, 3, 5, -2))
    s.progression = s.pick((((0, "add9"), (7, "maj"), (9, "m7"), (5, "add9")),
                            ((5, "maj7"), (7, "maj"), (9, "m7"), (0, "add9")),
                            ((0, "add9"), (9, "m7"), (5, "maj7"), (7, "sus"))))
    s.home, s.turn = (0, "add9"), (7, "sus")
    energy = s.plan(2 if s.bars >= 8 else 1)
    line = s.pick((((0, 3), (3, 2), (6, 2), (8, 3), (11, 2), (14, 2)), ((0, 2), (3, 3), (8, 2), (10, 1), (11, 3), (14, 2))))
    stabs = s.pick(((0, 3, 6, 10, 13), (0, 3, 8, 11, 14), (2, 6, 8, 11, 14)))
    tune = s.tune((((0, 2), (3, 2), (6, 4), (12, 2), (14, 2), (16, 2), (19, 2), (22, 6)),
                   ((0, 3), (3, 3), (6, 2), (10, 2), (12, 4), (18, 2), (20, 2), (22, 2), (24, 6)),
                   ((2, 2), (4, 2), (7, 3), (12, 4), (16, 2), (18, 2), (20, 4), (26, 4))), MAJOR5, s.key + 12)
    for bar in range(s.bars + 1):
        root, _ = s.chord(bar)
        low = root - 12 if root - 12 >= 38 else root
        last = bar == s.bars
        length = s.tail if last else s.beat * 4 + 0.2
        for pitch in s.voicing(bar, 55):
            s.note("pad", _pad, pitch, s.at(bar), length, 1.6 if last else 1, attack=0.02 if last else 0.12)
        if last:
            s.note("bass", _bass, low, s.at(bar), min(1.8, length), 1.25)
            for k, pitch in enumerate(s.voicing(bar, 60)):
                s.note("stabs", _mallet, pitch, s.at(bar) + k * 0.012, 0.8, 1.2, (k - 1) * 0.3)
            s.note("tune", _mallet, s.key + 24, s.at(bar), 0.8)
            s.note("bells", _bell, s.key + 36, s.at(bar), 1.6)
            s.hit("kick", bar)
            s.hit("clap", bar, 0, 0.7, track="claps")
            s.hit("cymbal", bar, 0, 0.5, track="fx")
            break
        busy = energy[bar]
        for step, long in line if busy == 2 else ((0, 6), (8, 6)) if busy else ((0, 14),):
            jump = 12 if step == 14 else 7 if step == 11 and bar % 2 else 0
            s.note("bass", _bass, low + jump, s.at(bar, step), long * s.beat / 4 * 0.92, 0.8 if jump else 1)
        for step in stabs if busy else (0,):
            for k, pitch in enumerate(s.voicing(bar, 60)):
                s.note("stabs", _mallet, pitch, s.at(bar, step), 0.5, 0.75 + 0.25 * (step % 4 == 0), (k - 1) * 0.35)
        for step, pitch, long in tune.get(bar, ()):
            if busy or step < 8:
                s.note("tune", _mallet, pitch, s.at(bar, step), 0.7, s.rng.uniform(0.8, 1), 0.12)
                if bar >= s.bars // 2:
                    s.note("bells", _bell, pitch + 12, s.at(bar, step), 0.9, 0.8, -0.3)
        for step in ((0, 4, 8, 12) if busy == 2 else (0, 8) if busy else (0,)):
            s.hit("kick", bar, step)
        if busy == 2:
            for step in (4, 12):
                s.hit("clap", bar, step, 0.9, track="claps")
                s.hit("snare", bar, step, 0.35, track="claps")
            for step in range(16):
                s.hit("shaker", bar, step, (0.30, 0.12, 0.2, 0.14)[step % 4], 0.35, "hats")
            for step in (2, 6, 10, 14):
                s.hit("openhat", bar, step, 0.30, -0.2, "hats")
        elif busy:
            for step in (4, 12):
                s.hit("snap", bar, step, 0.7, track="claps")
            for step in (2, 6, 10, 14):
                s.hit("hat", bar, step, 0.25, -0.2, "hats")
        if bar + 1 < s.bars and energy[bar + 1] == 2 and busy < 2:
            s.rise(bar)
            s.hit("cymbal", bar + 1, 0, 0.7, track="fx")
        elif bar == s.bars - 1 or bar % 8 == 7:                     # a small fill into the next part
            for step, size in ((10, 0.35), (13, 0.4), (14, 0.5), (15, 0.6)):
                s.hit("snare", bar, step, size, track="claps")
    s.tracks["pad"] = _sweep(s.tracks["pad"], _slow(s, 8, 0.4, 0.8))
    s.echo("tune")
    return s.finish({"drums": (-21, 0.04, 0), "claps": (-22.5, 0.14, 0), "hats": (-27, 0.08, 0.3), "bass": (-22.5, 0, 0.8),
                     "pad": (-24.5, 0.25, 1), "stabs": (-24, 0.22, 0.5), "tune": (-21, 0.28, 0.3),
                     "bells": (-29, 0.5, 0.2), "fx": (-26, 0.3, 0)}, 1.3, 0.45, 0.01)


def _slow(s, bars, low, high):
    """A slow wave between two values, one full turn every so many bars: used to move filters."""
    t = np.arange(s.n) / RATE
    return low + (high - low) * (0.5 - 0.5 * np.cos(2 * math.pi * t / (bars * 4 * s.beat)))


def _luxury(s):
    s.key = 48 + s.pick((0, 1, 3, -2, -3))
    minor = s.rng.random() < 0.5
    if minor:
        s.progression = s.pick((((0, "m9"), (8, "maj7"), (3, "maj7"), (10, "add9")),
                                ((0, "madd9"), (5, "m7"), (8, "maj7"), (10, "sus"))))
        s.home, s.turn = (0, "madd9"), (10, "sus")
    else:
        s.progression = s.pick((((0, "maj9"), (9, "m9"), (5, "maj9"), (7, "sus")),
                                ((5, "maj9"), (4, "m7"), (9, "m9"), (0, "add9"))))
        s.home, s.turn = (0, "add9"), (7, "sus")
    scale = MINOR5 if minor else MAJOR5
    energy = s.plan(2 if s.bars >= 6 else 1)
    order = s.pick(((0, 1, 2, 3, 4, 3, 2, 1), (0, 2, 1, 3, 2, 4, 3, 1), (0, 1, 3, 2, 4, 2, 3, 1)))
    tune = s.tune((((0, 6), (6, 2), (8, 8), (22, 2), (24, 8)), ((4, 4), (8, 6), (14, 2), (16, 10)),
                   ((0, 8), (10, 2), (12, 4), (16, 6), (24, 6))), scale, s.key + 12, 4)
    for bar in range(s.bars + 1):
        root, _ = s.chord(bar)
        low = root - 12 if root - 12 >= 36 else root
        last = bar == s.bars
        length = s.tail if last else s.beat * 4 + 0.35
        for pitch in s.voicing(bar, 53):
            s.note("pad", _pad, pitch, s.at(bar), length, attack=0.05 if last else 0.4, vibrato=0.0015)
        notes = s.voicing(bar, 55)
        ladder = [root] + notes + [x + 12 for x in notes]
        if last:
            for k, pitch in enumerate(ladder[:6]):                  # a slow rolled chord to close
                s.note("piano", _piano, pitch, s.at(bar) + k * 0.035, max(0.3, length - 0.2), 0.8, (k - 3) * 0.12, soft=1.45)
            s.note("bass", _bass, low, s.at(bar), length, bite=0.25)
            s.note("tune", _bell, s.key + 36, s.at(bar) + 0.2, 1.6, 0.6)
            s.hit("softkick", bar)
            s.hit("cymbal", bar, 0, 0.4, track="fx")
            break
        busy = energy[bar]
        for k, rung in enumerate(order):
            if busy or k % 2 == 0:
                s.note("piano", _piano, ladder[rung], s.at(bar, k * 2) + s.rng.uniform(0, 0.008), s.beat * 2.5,
                       (1.0 if k == 0 else 0.68) * s.rng.uniform(0.85, 1), (rung - 2) * 0.15, soft=1.45)
        for step, long in ((0, 7), (7, 3), (10, 6)) if busy == 2 else ((0, 15),):
            s.note("bass", _bass, low + (7 if step == 10 and bar % 4 == 3 else 0), s.at(bar, step),
                   long * s.beat / 4 * 0.95, bite=0.25)
        for step, pitch, long in tune.get(bar, ()):
            if bar >= 1 or s.bars < 4:
                s.note("tune", _string, pitch + 12, s.at(bar, step), 1.6, s.rng.uniform(0.75, 1), 0.25, ring=0.995)
                if bar >= s.bars // 2:
                    s.note("bells", _bell, pitch + 24, s.at(bar, step), 1.5, 0.7, -0.35)
        if busy:
            s.hit("softkick", bar, 0)
        if busy == 2:
            for step, size in ((7, 0.55), (10, 0.8)):
                s.hit("softkick", bar, step, size)
            for step in (4, 12):
                s.hit("snap", bar, step, 0.55, 0.1, "claps")
                s.hit("clap", bar, step, 0.22, -0.1, "claps")
            for step in range(0, 16):
                s.hit("shaker", bar, step, (0.28, 0.1, 0.2, 0.12)[step % 4], -0.4, "hats")
        if bar + 1 < s.bars and energy[bar + 1] == 2 and busy < 2:
            s.rise(bar, 0.6)
            s.hit("cymbal", bar + 1, 0, 0.5, track="fx")
    s.tracks["pad"] = _sweep(s.tracks["pad"], _slow(s, 8, 0.3, 0.7))
    s.echo("tune", 6, 0.3, 3)
    return s.finish({"drums": (-22, 0.06, 0), "claps": (-26, 0.4, 0), "hats": (-32, 0.12, 0.2), "bass": (-24, 0, 0.7),
                     "pad": (-24, 0.35, 0.8), "piano": (-20, 0.28, 0.25), "tune": (-22, 0.45, 0.2),
                     "bells": (-30, 0.7, 0.2), "fx": (-31, 0.4, 0)}, 2.6, 0.35, 0.35, 13500)


def _lofi(s):
    s.key, s.swing = 48 + s.pick((0, 1, 3, 5, -2)), 0.28
    s.progression = s.pick((((2, "m9"), (7, "dom9"), (0, "maj9"), (9, "m9")),
                            ((5, "maj9"), (4, "m7"), (2, "m9"), (0, "maj9")),
                            ((0, "maj9"), (9, "m7"), (2, "m9"), (7, "dom9"))))
    s.home, s.turn = (0, "maj9"), (7, "dom9")
    energy = s.plan(1)
    kicks = s.pick(((0, 7, 10), (0, 3, 10), (0, 10, 11)))
    tune = s.tune((((4, 2), (6, 2), (8, 6), (20, 2), (23, 2), (26, 6)), ((2, 2), (4, 4), (11, 2), (12, 4), (24, 8)),
                   ((6, 2), (8, 3), (11, 5), (22, 2), (24, 6))), MAJOR5, s.key + 12, 5)
    for bar in range(s.bars + 1):
        root, _ = s.chord(bar)
        low = root - 12 if root - 12 >= 38 else root
        last = bar == s.bars
        notes = s.voicing(bar, 55)
        for pitch in notes:
            s.note("pad", _pad, pitch, s.at(bar), s.tail if last else s.beat * 4 + 0.3, attack=0.05 if last else 0.3, voices=3)
        if last:
            for k, pitch in enumerate(notes + [notes[0] + 12]):
                s.note("keys", _keys, pitch, s.at(bar) + k * 0.03, max(0.3, s.tail - 0.15), 0.8, (k - 1.5) * 0.2)
            s.note("bass", _bass, low, s.at(bar), min(2.0, s.tail), bite=0.3)
            s.hit("softkick", bar)
            break
        busy = energy[bar]
        for step, long, size in ((0, 6, 1), (6, 3, 0.55), (10, 5, 0.75)) if bar % 2 else ((0, 9, 1), (10, 5, 0.7)):
            for k, pitch in enumerate(notes):                       # chords rolled slightly, as fingers do
                s.note("keys", _keys, pitch, s.at(bar, step) + k * 0.009, long * s.beat / 4, size, (k - 1.5) * 0.25)
        for step, long in ((0, 6), (7, 2), (10, 5)) if busy else ((0, 14),):
            s.note("bass", _bass, low + (7 if step == 7 else 0), s.at(bar, step), long * s.beat / 4 * 0.9, bite=0.3)
        for step, pitch, long in tune.get(bar, ()):
            if bar >= 1 and bar // 4 % 2 == 0 or bar % 4 == 3:
                s.note("tune", _string, pitch, s.at(bar, step) + 0.01, 1.2, s.rng.uniform(0.7, 1), 0.25, bright=0.6)
        if busy:
            for step in kicks:
                s.hit("softkick", bar, step, 1 if step == 0 else 0.7)
            for step in (4, 12):
                s.hit("snare", bar, step, 0.8, track="claps")
                s.hit("snap", bar, step, 0.3, track="claps")
            for step in range(0, 16, 2):
                s.hit("hat", bar, step, 0.3 if step % 4 else 0.2, 0.2, "hats")
            for step in (7, 15):
                if s.rng.random() < 0.5:
                    s.hit("hat", bar, step, 0.12, 0.2, "hats")
    # Old record: soft hiss and a few dull clicks, and the pitch drifting a tiny bit.
    rng, dust = s.noise, np.zeros((s.n, 2))
    where = rng.integers(0, s.n, max(1, int(s.n / RATE * 9)))
    dust[where, rng.integers(0, 2, len(where))] = rng.uniform(-1, 1, len(where)) ** 3 * 40
    s.tracks["dust"] = _band(dust + 0.12 * _low(rng.standard_normal((s.n, 2)), 2500), 500, 4500)
    t = np.arange(s.n) / RATE
    drift = np.arange(s.n) - RATE * (0.0011 * (1 - np.cos(2 * math.pi * 0.55 * t)) + 0.00008 * np.sin(2 * math.pi * 5.1 * t))
    for name in ("keys", "tune"):
        if name in s.tracks:
            for side in (0, 1):
                s.tracks[name][:, side] = np.interp(drift, np.arange(s.n), s.tracks[name][:, side])
    s.tracks["pad"] = _sweep(s.tracks["pad"], _slow(s, 8, 0.05, 0.35))
    s.echo("tune", 6, 0.3, 3)
    return s.finish({"drums": (-22, 0.05, 0), "claps": (-23.5, 0.15, 0), "hats": (-30, 0.08, 0.2), "bass": (-23, 0, 0.6), "keys": (-19.5, 0.18, 0.6),
                     "pad": (-30, 0.2, 1), "tune": (-25, 0.3, 0.4), "dust": (-41, 0, 0)}, 1.1, 0.35, 0.05, 7000)


def _cinematic(s):
    s.key = 48 + s.pick((0, 2, -1, -3, 3))
    s.progression = s.pick((((0, "madd9"), (8, "maj"), (3, "add9"), (10, "maj")),
                            ((0, "madd9"), (3, "maj"), (8, "maj7"), (10, "sus")),
                            ((0, "min"), (5, "madd9"), (8, "maj"), (10, "maj"))))
    s.home, s.turn = (0, "madd9"), (10, "sus")
    tune = s.tune((((0, 6), (6, 2), (8, 8), (16, 6), (22, 2), (24, 8)), ((0, 8), (8, 4), (12, 4), (16, 12)),
                   ((4, 4), (8, 8), (20, 4), (24, 8))), MINOR5, s.key + 12, 4)
    pulse = s.pick(((0, 1, 2, 1, 0, 1, 2, 1), (0, 0, 1, 0, 2, 0, 1, 0), (0, 1, 0, 2, 0, 1, 0, 2)))
    for bar in range(s.bars + 1):
        root, _ = s.chord(bar)
        low = root - 12 if root - 12 >= 36 else root
        last = bar == s.bars
        far = bar / max(1, s.bars - 1)                              # how far through the build we are
        length = s.tail if last else s.beat * 4 + 0.35
        notes = s.voicing(bar, 55)
        size = 0.55 + 0.45 * min(1, far)
        for pitch in notes + ([x + 12 for x in notes] if far > 0.6 else []):
            s.note("pad", _pad, pitch, s.at(bar), length, size, attack=0.03 if last else 0.45, vibrato=0.0025)
        s.note("low", _pad, low, s.at(bar), length, size, attack=0.02 if last else 0.3, voices=3)
        s.note("bass", _bass, low, s.at(bar), min(length, 3.5), size, bite=0.4)
        if last:
            for k, pitch in enumerate([root] + notes + [s.key + 24]):
                s.note("piano", _piano, pitch, s.at(bar), max(0.3, length), 1, (k - 2) * 0.15)
            s.hit("taiko", bar, 0, 1.25)
            s.hit("kick", bar, 0, 0.7)
            s.hit("cymbal", bar, 0, 0.9, track="fx")
            break
        for step, pitch, long in tune.get(bar, ()):
            s.note("piano", _piano, pitch + 12, s.at(bar, step), min(3.0, long * s.beat / 4 + 1.2), s.rng.uniform(0.8, 1), 0.1)
            if far > 0.6:
                s.note("piano", _piano, pitch, s.at(bar, step), min(3.0, long * s.beat / 4 + 1.2), 0.7, -0.1)
        if far > 0.2:                                               # short bowed notes that keep the time
            for k in range(16 if far > 0.6 else 8):
                step = k if far > 0.6 else k * 2
                s.note("pulse", _pad, (notes + notes)[pulse[k % 8]], s.at(bar, step), 0.2,
                       (1 if step % 4 == 0 else 0.6) * size, attack=0.008, voices=3)
        hits = ((0, 1),) if far < 0.35 else ((0, 1), (6, 0.5), (8, 0.8)) if far < 0.7 else \
            ((0, 1), (3, 0.5), (6, 0.7), (8, 0.9), (11, 0.5), (14, 0.7))
        for step, strong in hits:
            if far > 0.12 or s.bars < 4:
                s.hit("taiko", bar, step, strong * size)
        if far > 0.5:
            for step in range(2, 16, 4):
                s.hit("tom", bar, step, 0.3 * size, 0.35 if step % 8 == 2 else -0.35)
        if bar == s.bars - 1:
            s.rise(bar, 1)
            for step in range(8, 16):                               # a roll into the last hit
                s.hit("tom", bar, step, 0.2 + 0.05 * (step - 8), (step % 2) * 0.6 - 0.3)
        elif bar and bar % 4 == 0:
            s.hit("cymbal", bar, 0, 0.35 + 0.3 * far, track="fx")
    t = np.arange(s.n) / RATE
    build = np.clip(t / max(0.1, s.end), 0, 1)
    s.tracks["pad"] = _sweep(s.tracks["pad"], 0.25 + 0.7 * build)
    s.tracks["low"] = _sweep(s.tracks["low"], 0.05 + 0.45 * build)
    if "pulse" in s.tracks:
        s.tracks["pulse"] = _sweep(s.tracks["pulse"], 0.4 + 0.5 * build)
    s.echo("piano", 6, 0.25, 3)
    out = {"drums": (-19, 0.22, 0), "bass": (-24, 0, 0.4), "low": (-25, 0.15, 0.4), "pad": (-22, 0.4, 0.4),
           "pulse": (-23.5, 0.25, 0.3), "piano": (-21, 0.4, 0.1), "fx": (-25, 0.4, 0)}
    y = s.finish(out, 3.2, 0.3, 0.5, 13500)
    return (y * (0.75 + 0.25 * build)[:, None]).astype(np.float32)


def _festive(s):
    s.key = 48 + s.pick((1, 2, 3, 0))
    scale, home, side = s.pick(((MAJOR5, "maj", (5, "maj")), ((0, 2, 4, 5, 7, 9, 10), "maj", (10, "maj")),
                                ((0, 2, 3, 5, 7, 9, 10), "min", (10, "maj"))))
    s.home, s.turn = (0, home), (7, "sus")
    s.progression = ((0, home), (0, home), side, (0, home))
    energy = s.plan(1)
    sa = s.key + 12                                                 # the home note, which the tabla is tuned to
    tin, na = _tabla(_hz(sa), True), _tabla(_hz(sa), False)
    # Eight-count hand drum grooves written for this file. Each stroke is (step, name, strength).
    groove = s.pick((((0, "dha", 1), (2, "te", .5), (3, "te", .4), (4, "na", .8), (6, "ge", .7), (7, "te", .4),
                      (8, "tin", .9), (10, "te", .5), (11, "na", .5), (12, "dha", .9), (14, "ge", .6), (15, "te", .45)),
                     ((0, "dha", 1), (3, "na", .6), (4, "tin", .7), (6, "dha", .8), (7, "te", .4),
                      (8, "na", .8), (10, "ge", .7), (11, "te", .4), (12, "dha", .9), (13, "te", .4), (14, "na", .6)),
                     ((0, "dha", 1), (2, "na", .5), (3, "ge", .6), (4, "tin", .8), (6, "te", .5), (7, "te", .4),
                      (8, "dha", .8), (10, "na", .6), (11, "te", .4), (12, "ge", .8), (14, "na", .7), (15, "na", .5))))
    dhol = s.pick(((0, 6, 8, 11), (0, 3, 8, 14), (0, 6, 10, 12)))
    sticks = s.pick(((2, 3, 4, 7, 10, 12, 13, 15), (1, 2, 4, 5, 7, 10, 12, 15), (2, 4, 6, 7, 10, 11, 12, 14)))
    tune = s.tune((((0, 2), (2, 2), (4, 3), (7, 1), (8, 4), (12, 2), (14, 2), (16, 3), (19, 1), (20, 4), (24, 6)),
                   ((0, 3), (3, 1), (4, 2), (6, 2), (8, 2), (10, 2), (12, 4), (16, 2), (18, 2), (20, 2), (22, 2), (24, 8)),
                   ((0, 4), (4, 2), (6, 2), (8, 3), (11, 1), (12, 4), (18, 2), (20, 4), (24, 4), (28, 2), (30, 2))),
                  scale, sa, len(scale))

    def stroke(name, bar, step, strong):
        if name in ("dha", "ge"):
            s.hit("ge", bar, step, strong * 0.95, -0.15, "tabla")
        if name in ("dha", "na"):
            s.put("tabla", na, s.at(bar, step), strong * 0.6 * s.rng.uniform(0.85, 1), 0.2)
        if name == "tin":
            s.put("tabla", tin, s.at(bar, step), strong * 0.6, 0.2)
        if name == "te":
            s.hit("te", bar, step, strong * 0.7, 0.2, "tabla")

    for bar in range(s.bars + 1):
        root, _ = s.chord(bar)
        low = root - 12 if root - 12 >= 38 else root
        last = bar == s.bars
        length = s.tail if last else s.beat * 4 + 0.25
        for k, (pitch, step) in enumerate(((s.key + 7, 0), (sa, 4), (sa, 8), (s.key, 12))):    # tanpura: four slow plucks
            if not last or step == 0:
                s.note("drone", _sitar, pitch, s.at(bar, step), 3.2, 0.8, (-0.5, 0.3, 0.5, -0.2)[k])
        for pitch in s.voicing(bar, 57):
            s.note("pad", _pad, pitch, s.at(bar), length, attack=0.03 if last else 0.15, voices=3)
        if last:
            for pitch in (s.key, sa, sa + 12):
                s.note("tune", _sitar, pitch, s.at(bar), 2.0, 0.7)
            s.note("bass", _bass, low, s.at(bar), min(1.8, length))
            s.note("bells", _bell, sa + 24, s.at(bar), 1.6)
            stroke("dha", bar, 0, 1)
            s.hit("dhol", bar, 0, 1)
            s.hit("clap", bar, 0, 0.5)
            s.hit("jingle", bar, 0, 0.8, track="hats")
            break
        busy = energy[bar]
        for step, long in ((0, 5), (6, 2), (8, 4), (12, 4)) if busy == 2 else ((0, 14),):
            s.note("bass", _bass, low + (7 if step == 12 else 0), s.at(bar, step), long * s.beat / 4 * 0.9)
        for step, pitch, long in tune.get(bar, ()):
            if bar >= 1 or s.bars < 4:
                s.note("tune", _sitar, pitch, s.at(bar, step), min(1.6, long * s.beat / 4 + 0.7), s.rng.uniform(0.8, 1), 0.1,
                       slide=0.10 if long >= 3 else 0.0)
                if busy == 2:
                    s.note("bells", _string, pitch + 12, s.at(bar, step), 0.9, s.rng.uniform(0.7, 1), -0.35, bright=0.7)
        for step, name, strong in groove:
            if busy or step >= 8:
                stroke(name, bar, step, strong)
        if busy == 2:
            for step in dhol:
                s.hit("dhol", bar, step, 1 if step == 0 else 0.75)
            for step in sticks:
                s.hit("stick", bar, step, 0.3 if step % 4 else 0.42, 0.15)
            for step in (4, 12):
                s.hit("clap", bar, step, 0.45, -0.1)
        for step in range(0, 16, 2 if busy == 2 else 4):
            s.hit("jingle", bar, step, 0.5 if step % 4 == 0 else 0.25, -0.4, "hats")
        if bar == s.bars - 1 or bar + 1 < s.bars and energy[bar + 1] == 2 and busy < 2:
            for step in (8, 10, 11, 12, 13, 14, 15):                # quick strokes run into the next part
                stroke("na" if step % 2 else "dha", bar, step, 0.4 + 0.07 * (step - 8))
    s.tracks["pad"] = _sweep(s.tracks["pad"], _slow(s, 8, 0.25, 0.5))
    s.echo("tune", 3, 0.25, 3)
    return s.finish({"drums": (-20, 0.08, 0), "tabla": (-20.5, 0.12, 0), "hats": (-34, 0.15, 0), "bass": (-25, 0, 0.7),
                     "drone": (-25, 0.25, 0.3), "pad": (-29, 0.25, 0.7), "tune": (-21.5, 0.25, 0.25),
                     "bells": (-28, 0.35, 0.2)}, 1.5, 0.35, 0.02, 14000)


_MAKERS = {"upbeat": _upbeat, "luxury": _luxury, "lofi": _lofi, "cinematic": _cinematic, "festive": _festive}


# ---- what the renderer calls -------------------------------------------------------------------

def bed(seconds, style="upbeat", seed=0, bpm=None):
    """A finished stereo track, float32 (samples, 2) at RATE, exactly this long. The same arguments
    always give the same music. Another seed gives another key, chords, rhythm and tune."""
    song = _Song(seconds, style, seed, bpm)
    if style == "none":
        return np.zeros((song.n, 2), dtype=np.float32)
    return _MAKERS[style](song)


def duck(bed, voice, amount=0.6, attack=0.05, release=0.35):
    """The bed turned down while the mono voice speaks. amount 0.6 means down to 40 percent. It starts
    moving just before a word, and waits a moment after one, so it does not flutter between words."""
    bed = np.asarray(bed, dtype=np.float32)
    voice = np.asarray(voice, dtype=np.float32)[:len(bed)]
    hop = RATE // 100                                               # work in hundredths of a second
    frames = -(-len(bed) // hop)
    level = np.zeros(frames * hop, dtype=np.float32)
    level[:len(voice)] = voice
    level = np.sqrt((level.reshape(-1, hop) ** 2).mean(axis=1))
    spoken = level[level > 0.003]
    if not len(spoken) or amount <= 0:
        return bed.copy()
    usual = float(np.percentile(spoken, 80))
    speaking = np.clip((level / usual - 0.06) / 0.14, 0, 1)
    ahead, hold = max(1, round(attack * 100)), 20
    held = [speaking[max(0, k - hold):k + ahead + 1].max() for k in range(frames)]
    up, down = (1 - math.exp(-1 / max(1e-3, s * 100 / 2.3)) for s in (attack, release))
    now, curve = held[0], np.empty(frames)
    for k, target in enumerate(held):
        now += (target - now) * (up if target > now else down)
        curve[k] = now
    smooth = np.interp(np.arange(len(bed)), np.arange(frames) * hop, curve)
    gain = (1 - min(1.0, amount) * smooth).astype(np.float32)
    return bed * (gain[:, None] if bed.ndim == 2 else gain)


def mixdown(voice_and_effects_mono, bed_stereo, music_level=0.25):
    """Voice and effects in the middle, music around them, stereo float32 within -1..1. As long as the
    voice track: a shorter bed is followed by silence, a longer one is cut."""
    voice = np.asarray(voice_and_effects_mono, dtype=np.float32)
    out = np.repeat(voice[:, None], 2, axis=1)
    n = min(len(out), len(bed_stereo))
    out[:n] += music_level * np.asarray(bed_stereo[:n], dtype=np.float32)
    return _limit(out, 0.97).astype(np.float32) if len(out) else out


def main():
    import argparse
    import wave
    p = argparse.ArgumentParser(prog="python -m reelkit.music", description="Make a piece of background music as a WAV file.",
                                epilog="Styles: " + "; ".join(f"{k}: {v['about']}" for k, v in STYLES.items()))
    p.add_argument("--style", default="upbeat", choices=list(STYLES))
    p.add_argument("--seconds", type=float, default=20)
    p.add_argument("--seed", type=int, default=0, help="another number gives another tune")
    p.add_argument("--bpm", type=float, help="beats per minute, if the natural speed does not suit")
    p.add_argument("--out", default="music.wav")
    a = p.parse_args()
    try:
        y = bed(a.seconds, a.style, a.seed, a.bpm)
    except ValueError as problem:
        p.error(str(problem))
    with wave.open(a.out, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((y * 32767).astype("<i2").tobytes())
    tempo, bars, end = _grid(a.seconds, a.style, a.bpm)
    print(f"saved {a.out} ({len(y) / RATE:.2f} s, {a.style}, {tempo:.1f} bpm, {bars} bars, last hit at {end:.2f} s)")


if __name__ == "__main__":
    main()
