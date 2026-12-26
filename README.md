# Vaanichitra

**Vaani** (voice) + **chitra** (picture). A Claude Code skill that turns text, notes, product photos and old paintings into narrated, animated videos.

You describe the video in plain words. Claude writes the script, shows you a storyboard, then renders the MP4 on your own computer. Nothing is uploaded.

<div align="center">
  <video src="https://github.com/Esther7171/vaanichitra/raw/main/assets/icarus-demo.mp4" width="320" controls muted loop></video>
</div>

<p align="center">
  <a href="https://github.com/Esther7171/vaanichitra/blob/main/assets/icarus-demo.mp4">
    <img src="assets/demo.gif" alt="Demo: Icarus flies toward the sun, his wings burn and he falls" width="300">
  </a>
  <br>
  <b><a href="https://github.com/Esther7171/vaanichitra/blob/main/assets/icarus-demo.mp4">▶ Watch the full video with sound</a></b>
</p>

The demo is `examples/icarus-toon/icarus.json`: a 15 second film where every frame is drawn in code. No photos, no stock footage, no video editor. The narrator and the music are made by the skill too.

## What it makes

| You ask for | You get |
| --- | --- |
| "Make an ad reel from this catalog" | An animated reel: cards that pop and fan out, price tags, reviews, countdowns, headlines that rise in word by word, music, a brand card and a contact button |
| "Make a lesson video from this note" | Flowcharts whose arrows draw themselves, tables, timelines, definition cards and a cartoon teacher who talks and points |
| "Make a short animated film about Icarus" | A drawn cartoon in an old engraving look: he flies, his wings burn, he falls, with a deep narrator and soft music |
| "Make a film from these old paintings" | A moving camera over each painting, a figure lifted out and falling through the sky, feathers, sun rays |
| "Make a clip saying this, in Hindi" | A short clip with voice, one picture and timed captions, in seconds |

## Features

- **Animated engine.** Every frame is drawn in code, up to 60 fps. No templates and no video editor.
- **29 scene types** for ads, lessons, films and drawn animation. The list is below.
- **Any shape.** Tall for Reels and Shorts, wide for YouTube, square, or any size you name.
- **Storyboard first.** One picture per scene before any slow render, so you approve the look early. A half-size draft render shows the motion.
- **Fast.** About a minute and a half for a 30 second, 1080p, 60 fps reel on an 8 core laptop. The frames are drawn by several processes at once.
- **Music with no copyright risk.** Five moods (upbeat, luxury, lofi, cinematic, festive) are made in code, and the music drops by itself while the voice speaks.
- **Or your own song.** Point at a sound file or a web address: the strongest part of the song is found, trimmed to the video's length, faded, and turned down under the voice. You are responsible for the right to use the song where you post.
- **Voices that run on your PC.** Kokoro voices for English and Hindi send nothing to the internet, including low storyteller voices.
- **Many languages.** Hindi, Bengali, Gujarati, Tamil, Punjabi, Urdu, Russian and more draw correctly on screen. Online voices cover English accents (Indian, British, American, Australian, Irish), Hindi, Marathi, Gujarati, Bengali, Tamil, Telugu, Kannada, Malayalam, Urdu and Russian.
- **Helpers.** Clean a product photo's background, lift a figure out of a painting, build brand colours from a catalog PDF, a logo or a website, and play video clips inside cards.
- **Captions.** A `.srt` file is saved next to each video.

## Install

You need Python 3.10 or newer and ffmpeg.

| System | ffmpeg |
| --- | --- |
| Windows | `winget install Gyan.FFmpeg` |
| macOS | `brew install ffmpeg-full` and put it on PATH (the plain `ffmpeg` formula cannot draw captions) |
| Linux | `sudo apt install ffmpeg libegl1 libgl1 libfontconfig1 fonts-noto-core` |

```
git clone https://github.com/Esther7171/vaanichitra.git
pip install -r vaanichitra/requirements.txt
```

Copy the folder into your Claude Code skills folder:

- Windows: `%USERPROFILE%\.claude\skills\vaanichitra`
- macOS and Linux: `~/.claude/skills/vaanichitra`

For the offline Kokoro voices, download two model files (about 350 MB) into a `models` folder inside the skill, or into any folder named by the `VAANICHITRA_MODELS` environment variable:

```
cd vaanichitra
mkdir models
curl -L -o models/kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx
curl -L -o models/voices-v1.0.bin https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin
```

Start a new Claude Code session and ask for a video. You can also just tell Claude: "clone github.com/Esther7171/vaanichitra and set it up". The skill's own instructions tell it what to install and how to test.

## Use it without Claude

The scripts also work on their own.

```
# List the voices
python scripts/voice.py --list

# An animated video from a spec file: storyboard, quick draft, then the real thing
python scripts/reel.py --spec examples/ad.json --stills storyboard.png
python scripts/reel.py --spec examples/ad.json --draft --out draft.mp4
python scripts/reel.py --spec examples/ad.json --out ad.mp4
python scripts/reel.py --spec examples/ad.json --format wide --out ad-wide.mp4

# The Icarus film from the demo, and a second one made from old paintings
python scripts/reel.py --spec examples/icarus-toon/icarus.json --out icarus.mp4
python scripts/reel.py --spec examples/icarus/icarus.json --out paintings.mp4

# A quick clip: text, one picture, captions
python scripts/quick_video.py --text "Hello from Vaanichitra." --voice kokoro-british-female --image photo.jpg --mode reel --out clip.mp4

# A topic from a note
python scripts/note_video.py extract --note "My Note.md" --topic "Overview" --out topic.json
python scripts/note_video.py build --scenes scenes.json --out topic.mp4

# Helpers
python scripts/cutout.py photo.jpg --out cut --bg paper --shadow
python scripts/brandkit.py catalog.pdf --out brand.json
python scripts/cutfigure.py grid painting.jpg --out grid.png
python scripts/song.py song.mp3 --seconds 15 --list
python -m reelkit.music --style luxury --seconds 20 --out music.wav      (run inside scripts)
```

## Scene types

| Group | Types |
| --- | --- |
| Ads | `hook`, `fan`, `strips`, `card`, `grid`, `compare` (before and after), `price`, `quote` (review with stars), `countdown`, `zoom` (product details), `punch` (one line slammed in), `steps`, `stat` (number counting up), `brand`, `cta` |
| Lessons | `title`, `bullets`, `flow` (flowchart), `table`, `timeline`, `define`, `teacher` |
| Films | `film` (moving camera, depth, feathers, embers, dust, light rays), `fall` (a cut-out figure falling), `endcard` |
| Drawn animation | `toon_fly`, `toon_burn`, `toon_fall`, `toon_sea`: a winged figure rig with fire, smoke, clouds and sea, all drawn as shapes |

`SKILL.md` lists the keys of each. `examples/ad.json`, `examples/icarus-toon/icarus.json` and `examples/icarus/icarus.json` are complete working specs.

## Limits

- Film scenes over paintings are heavier to draw than the other scenes, so they render more slowly.
- The drawn animation scenes tell one story (a winged figure that flies, burns and falls). A new story needs new scenes drawn in code, which Claude can do but which takes longer than filling in a spec.
- The music is simple and made by code. Nobody has tuned it by ear on every seed, so listen before you post.
- Telugu, Kannada and Malayalam text is shaped, but has not been checked by a native reader.
- `cutout.py` works on plain backdrops and leaves a busy photo unchanged. `cutfigure.py` needs a rough outline from you or from Claude.
- The online voices send your text to Microsoft's speech service. Use the Kokoro voices for private text.
- Kokoro has no Russian and no Indian languages other than Hindi. The Bengali, Marathi, Gujarati and Tamil Kokoro names are an experiment that reads those languages with a Hindi voice.
- Made and used on Windows 11. The automatic tests also pass on macOS and Linux, but nobody has made a full video with voice on those systems yet.

## Built with

Vaanichitra is original code. It depends on these projects, which keep their own licences:

| Project | Used for | Licence |
| --- | --- | --- |
| [ffmpeg](https://ffmpeg.org/) | Encoding video and audio | LGPL or GPL |
| [skia-python](https://github.com/kyamagu/skia-python) | Drawing the frames and shaping text | BSD 3-Clause |
| [Pillow](https://python-pillow.org/) | Loading pictures | MIT-CMU |
| [NumPy](https://numpy.org/) and [SciPy](https://scipy.org/) | Sound and picture maths | BSD 3-Clause |
| [soundfile](https://github.com/bastibe/python-soundfile) | Reading and writing sound | BSD 3-Clause (bundles libsndfile, LGPL-2.1) |
| [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) and [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) | Offline voices | MIT and Apache-2.0 |
| [phonemizer](https://github.com/bootphon/phonemizer) (comes with kokoro-onnx) | Turning text into sounds | GPL-3.0-or-later |
| [edge-tts](https://github.com/rany2/edge-tts) | Online voices | LGPL-3.0-only (one file MIT) |
| [PyMuPDF](https://pymupdf.readthedocs.io/) (optional) | Reading a catalog PDF for brand colours | AGPL-3.0 |
| [Playfair Display](https://github.com/clauseggers/Playfair) | Headline font, included in `assets/fonts` | SIL Open Font License 1.1 |

The paintings in `examples/icarus/` are in the public domain. Their sources are listed in `examples/icarus/CREDITS.md`.

## Licence

AGPL-3.0-only. See [LICENSE](LICENSE).
