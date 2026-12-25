"""Use a real song as the music of a video: fetch it, find its best part, trim it.

    python scripts/song.py SOURCE --seconds 15 --out song.wav
    python scripts/song.py SOURCE --seconds 15 --start 62.5 --out song.wav
    python scripts/song.py SOURCE --list                      (show the strongest parts, cut nothing)

SOURCE is a sound or video file on this computer, or a web address that yt-dlp can read
(pip install yt-dlp). With no --start, the most energetic stretch of the song is used, which is
usually the chorus or the drop, and the cut is moved onto a beat.

In a reel spec the same thing is: "music_file": "song.mp3" (or a web address), and optionally
"music_start": 62.5. The music is faded in and out and turned down while the voice speaks.

You are responsible for having the right to use the song where you post the video. Most
commercial songs are copyrighted: a platform may mute or remove a video that uses them.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile

import numpy as np

import quick_video

RATE = 48000


def is_link(source):
    return source.lower().startswith(("http://", "https://"))


def fetch(link, folder=None):
    """Download the sound of a web video with yt-dlp. Kept in a cache folder, so it is fetched once."""
    folder = folder or os.path.join(tempfile.gettempdir(), "vaanichitra-songs")
    os.makedirs(folder, exist_ok=True)
    stem = os.path.join(folder, hashlib.sha1(link.encode()).hexdigest()[:16])
    for name in os.listdir(folder):
        if name.startswith(os.path.basename(stem) + "."):
            return os.path.join(folder, name)
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        sys.exit("Fetching a song from a web address needs yt-dlp. Run: pip install yt-dlp")
    done = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-playlist", "-f", "bestaudio/best", "--quiet",
                           "--no-warnings", "-o", stem + ".%(ext)s", link])
    for name in os.listdir(folder):
        if name.startswith(os.path.basename(stem) + ".") and not name.endswith(".part"):
            return os.path.join(folder, name)
    sys.exit(f"The song could not be fetched (yt-dlp exit code {done.returncode}). Check the address.")


def load(source):
    """Any sound or video file (or web address) as stereo float32 at 48 kHz."""
    path = fetch(source) if is_link(source) else source
    if not os.path.isfile(path):
        sys.exit(f"Song not found: {path}")
    raw = subprocess.run([quick_video.find_tool("ffmpeg"), "-v", "error", "-i", path, "-vn", "-f", "f32le",
                          "-ac", "2", "-ar", str(RATE), "-"], capture_output=True)
    if raw.returncode != 0 or not raw.stdout:
        sys.exit(f"ffmpeg could not read the sound in {path}")
    return np.frombuffer(raw.stdout, dtype=np.float32).reshape(-1, 2).copy()


def strongest(sound, seconds, count=1):
    """Start times (seconds) of the most energetic stretches of the given length, best first.

    Energy alone picks the loudest part; adding how much the sound changes from moment to moment
    favours parts with a strong beat over a long held note.
    """
    mono = sound.mean(1)
    hop = RATE // 10                                   # one measurement every tenth of a second
    usable = len(mono) // hop * hop
    if usable == 0:
        return [0.0]
    blocks = mono[:usable].reshape(-1, hop)
    loud = np.sqrt((blocks ** 2).mean(1))
    change = np.abs(np.diff(loud, prepend=loud[0]))
    score = loud / (loud.max() or 1) + 0.6 * change / (change.max() or 1)
    span = int(round(seconds * 10))
    if span >= len(score):
        return [0.0]
    sums = np.convolve(score, np.ones(span), "valid")
    picks = []
    for _ in range(count):
        best = int(sums.argmax())
        if sums[best] <= -1:
            break
        # move the cut back onto the nearest hit, so the music starts on a beat
        lo = max(0, best - 6)
        onset = lo + int(change[lo:best + 4].argmax()) if best + 4 > lo else best
        picks.append(max(0.0, onset / 10 - 0.03))
        sums[max(0, best - span):best + span] = -1     # the next pick must be a different part
    return picks or [0.0]


def cut(sound, seconds, start=None, fade_in=0.25, fade_out=1.2):
    """A piece of the song of exactly this length, faded at both ends and set to a steady level."""
    begin = strongest(sound, seconds)[0] if start is None else float(start)
    first = int(max(0.0, begin) * RATE)
    size = int(seconds * RATE)
    piece = sound[first:first + size]
    if len(piece) < size:                              # song shorter than the video: silence at the end
        piece = np.concatenate([piece, np.zeros((size - len(piece), 2), np.float32)])
    piece = piece.copy()
    peak = float(np.abs(piece).max()) or 1.0
    piece *= 0.8 / peak
    a, b = min(size, int(fade_in * RATE)), min(size, int(fade_out * RATE))
    if a:
        piece[:a] *= np.linspace(0, 1, a, dtype=np.float32)[:, None]
    if b:
        piece[-b:] *= np.linspace(1, 0, b, dtype=np.float32)[:, None]
    return piece, begin


def main():
    p = argparse.ArgumentParser(description="Fetch a song, find its best part and trim it.")
    p.add_argument("source", help="a sound or video file, or a web address yt-dlp can read")
    p.add_argument("--seconds", type=float, default=15.0)
    p.add_argument("--start", type=float, help="second to start from. Left out: the strongest part is found")
    p.add_argument("--list", action="store_true", help="print the five strongest parts and stop")
    p.add_argument("--out", default="song.wav")
    a = p.parse_args()
    sound = load(a.source)
    print(f"song length {len(sound) / RATE:.1f} s")
    if a.list:
        for n, at in enumerate(strongest(sound, a.seconds, 5)):
            print(f"  {n + 1}. starts at {at:.1f} s  ({int(at // 60)}:{at % 60:04.1f})")
        return
    piece, begin = cut(sound, a.seconds, a.start)
    import soundfile as sf
    sf.write(a.out, piece, RATE)
    print(f"saved {a.out}: {a.seconds:.1f} s starting at {begin:.1f} s")


if __name__ == "__main__":
    main()
