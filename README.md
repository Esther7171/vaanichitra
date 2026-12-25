# Vaanichitra

**Vaani** (voice) + **chitra** (picture). A Claude Code skill that turns text, notes and product photos into narrated, animated videos.

You describe the video in plain words. Claude writes the script, shows you a storyboard, then renders the MP4 on your own computer.

## What it makes

| You ask for | You get |
| --- | --- |
| "Make an ad reel from this catalog" | A 20 to 30 second animated vertical reel: cards that pop and fan out, headlines that rise in word by word, wipes between scenes, sound effects, a brand card and a contact button |
| "Make a video of this note" | A narrated video built from one topic of a Markdown or Obsidian note, using the pictures the note embeds |
| "Make a clip saying this, in Hindi" | A short clip with voice, one picture and timed captions, in seconds |

## Features

- **Animated reel engine.** Every frame is drawn in code, 1080x1920 at up to 60 fps. No templates and no video editor needed.
- **Storyboard first.** One picture per scene before any slow render, so you approve the look early.
- **Voices that run on your PC.** Kokoro voices for English and Hindi send nothing to the internet.
- **Many languages.** English accents (Indian, British, American, Australian, Irish), Hindi, Marathi, Gujarati, Bengali, Tamil, Telugu, Kannada, Malayalam, Urdu and Russian through online voices.
- **Captions.** Timed to the voice, in five styles, in the spoken language or a different one. A `.srt` file is saved next to each video.
- **Three targets.** Instagram Reel, YouTube Short and YouTube video, each with the right shape and safe areas.
- **Note to video.** Reads a topic out of a note, cleans the Markdown and finds the embedded pictures.

## Install

You need Python 3.10 or newer and [ffmpeg](https://ffmpeg.org/).

```
git clone https://github.com/Esther7171/vaanichitra.git
pip install -r vaanichitra/requirements.txt
```

Copy the folder into your Claude Code skills folder:

- Windows: `%USERPROFILE%\.claude\skills\vaanichitra`
- macOS and Linux: `~/.claude/skills/vaanichitra`

For the offline Kokoro voices, download two model files (about 350 MB) into a `models` folder inside the skill:

```
cd vaanichitra
mkdir models
curl -L -o models/kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx
curl -L -o models/voices-v1.0.bin https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin
```

Start a new Claude Code session and ask for a video.

## Use it without Claude

The scripts also work on their own.

```
# List the voices
python scripts/voice.py --list

# A quick clip: text, one picture, captions
python scripts/quick_video.py --text "Hello from Vaanichitra." --voice kokoro-british-female --image photo.jpg --mode reel --out clip.mp4

# An animated reel from a spec file: storyboard first, then the video
python scripts/reel.py --spec examples/ad.json --stills storyboard.png
python scripts/reel.py --spec examples/ad.json --out ad.mp4

# A topic from a note
python scripts/note_video.py extract --note "My Note.md" --topic "Overview" --out topic.json
python scripts/note_video.py build --scenes scenes.json --out topic.mp4
```

`examples/ad.json` shows every scene type. Put your own photo paths in it.

## Reel scene types

| Type | What happens |
| --- | --- |
| `hook` | Fast cuts through several pictures, then lands on the last one |
| `fan` | Three cards spread out like a hand of cards |
| `strips` | Three tall pictures slide in from top and bottom |
| `card` | One large picture swings in from the side |
| `grid` | Four pictures pop in one by one |
| `brand` | The brand name appears letter by letter over a line that draws itself |
| `cta` | A row of products glides past above a headline and a pulsing button |

## Limits

- A 30 second reel at 60 fps takes about 8 to 11 minutes to render on a laptop.
- The reel engine does not yet join the letters of Hindi and other Indian scripts correctly. The quick clip and note scripts do. English and Russian work everywhere.
- Reels are vertical only.
- No music is added. Add a track in the app you post from.
- The online voices send your text to Microsoft's speech service. Use the Kokoro voices for private text.
- Kokoro has no Russian and no Indian languages other than Hindi. The Bengali, Marathi, Gujarati and Tamil Kokoro names are an experiment that reads those languages with a Hindi voice.
- Tested on Windows 11 only so far.

## Built with

Vaanichitra is original code. It depends on these projects, which keep their own licences:

| Project | Used for | Licence |
| --- | --- | --- |
| [ffmpeg](https://ffmpeg.org/) | Encoding video and audio | LGPL or GPL |
| [skia-python](https://github.com/kyamagu/skia-python) | Drawing the frames | BSD 3-Clause |
| [Pillow](https://python-pillow.org/) | Loading pictures and text | MIT-CMU |
| [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) and [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) | Offline voices | MIT and Apache-2.0 |
| [edge-tts](https://github.com/rany2/edge-tts) | Online voices | LGPL-3.0 |
| [Playfair Display](https://github.com/clauseggers/Playfair) | Headline font, included in `assets/fonts` | SIL Open Font License 1.1 |

## Licence

AGPL-3.0-only. See [LICENSE](LICENSE).
