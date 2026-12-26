---
name: vaanichitra
description: Vaanichitra (voice plus picture), one entry point for every video job. Use first whenever the user wants to make a video, an animated ad or reel, an explainer from notes, a narrated film or story over paintings and photos, a gaming montage or clip edit, a motion edit, shorts or reels, subtitles, voiceover, or to cut, join, convert or compress video. It picks the right installed tool, plans the script, splits work across agents, and keeps renders fast.
---

# Vaanichitra

Load this once. It decides which tool does the job, so the user never has to name one.

## 1. Pick the route

The scripts in this skill cover quick clips, notes and animated reels. The other skills named in the table are separate projects and optional. If one is not installed, say so and use the closest script here.

| The user wants | Use | Notes |
| --- | --- | --- |
| **Any ad, promo, reel or short (default style for all new videos)** | `scripts/reel.py` (section 11) | Fully animated, with music. Use this by default. |
| Lesson or explainer from notes: flowcharts, tables, timelines, a cartoon teacher | `scripts/reel.py` study scenes (section 11) | Use `format: wide` for YouTube. |
| A story, quote, myth or history piece over paintings or photos | `scripts/reel.py` film scenes (section 12) | Moving camera, particles, light, deep voice. |
| A line or two spoken over one picture, any voice or Hindi | `scripts/quick_video.py` (section 7) | Seconds to make. |
| Explainer built as a web page | `hyperframes` (HTML to video) | Separate skill, optional. |
| Documentary style film, one moving camera over photos and maps | `cinematic-film` | Looks rich but renders slowly. Draft at 720p. |
| Gaming montage, frag movie, beat sync, velocity edit, speed ramps | `editing-gameplay-montages` | Needs its Python setup (see section 5). |
| Cut, trim, clean up, subtitle or grade real footage by talking | `video-use` | Cloud transcription only if an ElevenLabs key is set. Prefer local whisper. |
| Join, convert, compress, resize, GIF, extract audio | `ffmpeg` | No other skill needed. |
| Charts and numbers as video | `chart-animation` | |
| Icons and stats infographic | `animated-infographic` | |
| Name straps and overlays with transparent background | `lower-thirds` | |
| Talking head plus graphics on top | `talking-head-b-roll` | |
| Launch video for a code repo | `repo-launch-video` | |
| React based video | `remotion-video` | Remotion is free only for individuals and teams up to 3. |
| Motion feels stiff, pick easing and timing | `animation-principles`, `motion-art-direction` | Read before building motion. |

If two routes fit, pick the one that renders faster and say which one was picked in one line.

## 2. Work order for any new video

1. **Brief.** One line each: topic, length, shape (16:9 or 9:16), voice or no voice, subtitles or not. Guess sensible defaults, ask only if the topic itself is unclear.
2. **Script.** Write the narration first. About 150 words per minute. One idea per line. Short spoken sentences.
3. **Shot list.** For each script line: what is on screen and what moves.
4. **Draft render.** 720p, 30 fps, first 10 to 15 seconds only. Look at real frames before going further.
5. **Full render.** Only after the draft looks right. Tell the user the honest time estimate first.
6. **Check.** Pull 4 or more frames from the final file and look at them. Confirm duration, resolution and that an audio stream exists.
7. **Deliver.** Say where the file is. Offer subtitles file (.srt) alongside.

For a gaming edit, the order is: list the clips, find the kills or highlights, choose the song, mark the beats, cut to the beats, add effects, render a short draft, then the full edit.

## 3. Split the work across agents

Use agents only when the video has 3 or more scenes. For small jobs, do it alone.

| Agent | Job | Gets | Returns |
| --- | --- | --- | --- |
| Writer | Script and shot list | Topic and source notes | Script as JSON lines |
| Asset finder | Photos, icons, music with free licences | Shot list | File paths and credit lines |
| Scene builders (one per scene, in parallel) | Build one scene | That scene's lines only, plus the style sheet | Path to the scene file |
| Reviewer | Looks at draft frames | Frame images | List of fixes |

Rules that save tokens:
- Give each agent only its own scene, never the whole project.
- Agents return file paths and a short summary, never file contents.
- Keep one small style sheet (colours, fonts, sizes) that every scene builder reads, so scenes match.
- Do not re-read files that were just written.

## 4. Speed rules

- Draft at 720p, final at 1080p. 60 fps doubles render time and rarely helps explainers. Use 60 fps for gaming edits only.
- Render scenes as separate files in parallel, then join them with ffmpeg without re-encoding.
- Re-render only the scene that changed.
- Use the GPU encoder when present (`h264_nvenc`, `h264_qsv` or `h264_amf`), else `libx264 -preset veryfast` for drafts.
- Burned-in subtitles need a re-encode, so add them in the same pass as the final encode.

## 5. Setup notes

- ffmpeg must be installed. The scripts look on PATH first, then in the usual install folders. Section 13 has the install command for each system.
- On Windows, keep video projects out of synced folders such as OneDrive, and set `PYTHONUTF8=1` before running the scripts.
- Known bug: ffmpeg 9.1 can hang when encoding mono AAC at 192k on long audio. The scripts use stereo.
- The online voices come from `edge-tts`. Text goes to Microsoft to be spoken, so do not voice private text with them. The Kokoro voices run on the PC and send nothing out.
- Kokoro needs two model files in the `models` folder. The README has the download commands.

## 6. Voice, accents and Hindi

Use `scripts/voice.py` in this skill's folder for all narration.

| Short name | Sounds like |
| --- | --- |
| `indian-male`, `indian-female` | Indian English (default: `indian-male`) |
| `british-male`, `british-female` | British English |
| `american-male`, `american-female` | American English |
| `australian-male`, `australian-female` | Australian English |
| `irish-male`, `irish-female` | Irish English |
| `hindi-male`, `hindi-female` | Hindi |

```
python scripts/voice.py --list
python scripts/voice.py --voice hindi-female --file script.txt --out narration.mp3 --srt narration.srt
python scripts/voice.py --voice british-male --rate=-10% --text "Hello" --out line.mp3
```

- Pick the voice from the user's words ("Hindi", "British lady", "American guy"). If they say nothing, use `indian-male`.
- Speed and pitch need the equals sign: `--rate=-10%`, `--pitch=+2Hz`. Use `--rate=-10%` for study videos.
- `--srt` writes subtitles timed to the voice, in the same language as the text.
- Any other edge-tts voice id (for example `ta-IN-PallaviNeural`) also works in `--voice`.

**Kokoro voices (preferred).** Kokoro runs on the PC, sends nothing out, and takes about 5 seconds per 10 seconds of speech. Use it first:

| Short name | Notes |
| --- | --- |
| `kokoro-hindi-female`, `kokoro-hindi-male` (also `-female-2`, `-male-2`) | Default for Hindi |
| `kokoro-american-female`, `kokoro-american-male` | Default for English |
| `kokoro-british-female`, `kokoro-british-male` (also `-male-2`) | British English |
| `kokoro-deep-male`, `kokoro-deep-male-2` | Low American voices for stories. Add `--deep` (or `"voice_fx": "deep"` in a reel) for a heavier sound. |
| `kokoro-bengali-*`, `kokoro-marathi-*`, `kokoro-gujarati-*`, `kokoro-tamil-*` (`-female` or `-male`) | Experimental: a Hindi voice reading that language. Check by ear. |

Use the Microsoft names in the table above only for an Indian English accent, for Telugu, Kannada, Malayalam and Urdu, or if Kokoro fails. Kokoro captions are timed per sentence. `--pitch` has no effect on Kokoro.

Hindi rules:
- Write the Hindi script in Devanagari, not in Roman letters. A Hindi voice reads "kanoon" badly and "कानून" well.
- Translate for the ear, in simple spoken Hindi, not word by word. Keep legal and technical names that people really say in English (FIR, High Court, IT Act) in English.
- Write numbers and years as Hindi words (उन्नीस सौ पचास) so they are read correctly.
- For an English and a Hindi version of one video, keep the same scenes and re-time each scene to the new voice length. Hindi lines often run longer.
- On-screen Hindi text needs a Devanagari font (Nirmala UI is on Windows; Noto Sans Devanagari is free).
- Never give an English accent voice Hindi text, or a Hindi voice a long English paragraph.

## 7. Quick video (text in, MP4 out)

For a short clip of one to five sentences, skip every other tool and use `scripts/quick_video.py`. It speaks the text, shows one picture with a slow zoom and burns in captions timed to the voice. It takes a few seconds.

```
python scripts/quick_video.py --text "भारत का संविधान ..." --voice hindi-female --image page.jpg --out sample.mp4
python scripts/quick_video.py --file script.txt --voice british-male --out clip.mp4
python scripts/quick_video.py --text "Hello" --vertical --out short.mp4
```

- `--image` is optional. Without it the words sit in the middle of a plain dark background.
- `--vertical` makes 1080x1920 for Shorts and Reels.
- `--no-captions` leaves the words off.
- Use it when the user says "make a video saying this", "quick clip", "sample", or gives only a line or two.
- For anything longer than about 30 seconds, or with several scenes, use the routes in section 1.

## 8. Storyboard preview (optional, before any render)

A picture of every scene, shown to the user before the slow render starts. Nothing is rendered until they say yes.

Turn it on when the user says "preview first", "show me the scenes", "storyboard", or when the full render will take more than about 5 minutes. Leave it off for quick clips unless asked.

How it runs:
1. Each scene builder agent builds its scene, then saves **one still** of it at the scene's busiest moment as `stills/scene01.png`, `scene02.png` and so on. It returns only the file path.
   - `hyperframes`: `npx hyperframes snapshot --at <seconds>`
   - `cinematic-film`: its probe still for that take
   - Remotion: `npx remotion still`
   - quick video: `python scripts/quick_video.py ... --preview storyboard.png` does all of steps 1 and 2 by itself, with no voice call
2. Join them: `python scripts/storyboard.py --out storyboard.png stills/*.png`. Each scene gets its number in the corner.
3. Look at the sheet yourself first. Fix anything clearly broken (text cut off, empty scene, wrong font) before showing it.
4. Open the sheet for the user and stop. Ask which scene numbers to change.
5. Rebuild only the scenes they name, make the sheet again, and repeat until they say it is fine.
6. Only then make the voice and render.

A still shows layout, text and colours. It does not show motion or timing, so say that when showing the sheet.

## 9. Modes: Instagram Reel, YouTube Short, YouTube video

Always know the mode before building. If the user did not say, ask once, or make `all`.

| Mode | Shape | Size | Length | Style |
| --- | --- | --- | --- | --- |
| `reel` (Instagram Reel) | Vertical 9:16 | 1080x1920 | Best under 90 s, limit 3 min | Hook in the first 2 seconds, big text, fast cuts |
| `short` (YouTube Short) | Vertical 9:16 | 1080x1920 | Best under 60 s, limit 3 min | One idea only, loop the ending into the start |
| `youtube` (YouTube video) | Wide 16:9 | 1920x1080 | Any length | Intro, chapters, slower pace, room for diagrams |

Rules for every tool, not only the quick script:
- **Vertical safe area:** keep text and faces out of the top 12% and bottom 20% of the frame, and off the right edge. The app's buttons and caption sit there.
- **Captions:** always on for `reel` and `short`, because most people watch muted. Two short lines at most.
- **One script, three cuts:** write the `youtube` script first. For `reel` and `short`, do not just crop it. Pick the single strongest point, rewrite it as a 30 to 60 second script with a hook line first, and rebuild the layout for a tall frame.
- **Sound:** export stereo AAC, 30 fps, H.264. All three platforms accept it.
- **Extras:** `youtube` also gets a 1280x720 thumbnail and a chapter list for the description. `reel` and `short` get a short caption and 3 to 5 hashtags for the post.

Quick script:

```
python scripts/quick_video.py --text "..." --mode reel --out reel.mp4
python scripts/quick_video.py --text "..." --mode all --out law.mp4
```

`--mode all` writes `law-youtube.mp4`, `law-short.mp4` and `law-reel.mp4`. The script warns if a reel or short is too long.

## 10. Note to video

Turns one topic of a Markdown or Obsidian note into a narrated video with a picture per scene. Use it when the user says "make a video of this note", "video on the Overview topic", or names a note.

1. **Extract.** `python scripts/note_video.py extract --note "<note>.md" --topic "<heading words>" --out topic.json`
   Gives the clean text by sub-heading, the pictures the note embeds (with full paths), the word count and how long it would take to read aloud. Tables come out as rows, diagrams are skipped and counted.
2. **Write the scenes.** Read `topic.json` and write `scenes.json` yourself. Do not read the note aloud word for word.
   - One scene is one or two short spoken sentences, about 5 seconds.
   - Pick each scene's picture from `pictures`, matching the sub-heading it sits under. A scene with no picture shows its words on a plain background.
   - Fit the mode: a `reel` or `short` covers one point, a `youtube` video can cover the whole topic.
   - Turn table rows into sentences. Say what a skipped diagram showed in one line.
3. **Preview (optional).** `python scripts/note_video.py build --scenes scenes.json --preview storyboard.png`
4. **Build.** `python scripts/note_video.py build --scenes scenes.json --out topic.mp4`
   Scenes render four at a time and are joined without re-encoding. A matching `.srt` is saved next to the video.

```json
{
  "voice": "hindi-female",
  "mode": "youtube",
  "caption_style": "clean",
  "scenes": [
    {"text": "भारत का संविधान ...", "image": "C:/.../constitution.jpg"},
    {"text": "सुप्रीम कोर्ट ...", "caption": "The Supreme Court ...", "image": "C:/.../supreme-court.jpg"}
  ]
}
```

**Languages:** English accents (Indian, British, American, Australian, Irish), Hindi, Marathi, Gujarati, Bengali, Tamil, Telugu, Kannada, Malayalam, Urdu. Each has `-male` and `-female`. Write each language in its own script.

**Caption styles** (`caption_style`):

| Style | Look | Good for |
| --- | --- | --- |
| `clean` | White with a thin black edge | Default |
| `box` | White on a dark see-through box | Busy or bright pictures |
| `yellow` | Bold yellow | Reels and Shorts |
| `big` | Large white | Phone viewing, few words |
| `soft` | Smaller, light grey | Long YouTube lessons |

**Captions in another language:** add `"caption"` to a scene to show different words from the spoken ones, for example an English line under a Hindi voice. They are timed by sentence length, not word by word.

Keep captions to two lines. `big` and long Tamil or Malayalam lines can run to three and touch the picture, so shorten the sentence or use `clean`.

Measured on a laptop: a 10 second, two scene 1080p video builds in about 10 seconds.

## 11. The reel engine (the default look)

Every new video is animated unless the user asks for something plain. A still picture with a voice is not a video.

`scripts/reel.py` draws every frame itself. One spec file (JSON) describes the whole video: voice, music, colours and a list of scenes.

```
python scripts/reel.py --spec video.json --stills storyboard.png   (one frame per scene, takes seconds)
python scripts/reel.py --spec video.json --draft --out draft.mp4   (half size, quick, to judge motion)
python scripts/reel.py --spec video.json --out video.mp4
```

**Whole-video keys**

| Key | Meaning |
| --- | --- |
| `format` | `tall` (1080x1920, reels and shorts, default), `wide` (1920x1080, YouTube), `square`, `portrait` (1080x1350) or a size such as `1280x720`. Also `--format wide` on the command line. |
| `fps` | 60 by default. 30 is fine for study videos and halves the render time. |
| `voice`, `rate` | A voice name from section 6 and a speed such as `-10%`. |
| `voice_fx` | `"deep"` makes the voice lower and heavier with a soft hall. Good for stories with `kokoro-deep-male`. |
| `say_as` | Fix a name the voice reads wrongly: `{"Icarus": "Ikkerus"}` changes what is spoken, not what is shown. Offline voices read "Icarus" as "eye-car-us"; "Ikkerus" gives the right "ik-er-us". |
| `narration`, `narration_at` | One voice line that runs across several scenes (see section 12). |
| `music` | `upbeat`, `luxury`, `lofi`, `cinematic`, `festive` or `none` (default). Made in code, so there is no copyright to worry about. |
| `music_file`, `music_start` | A real song instead: a sound file next to the spec, or a web address (needs `pip install yt-dlp`). Without `music_start` the strongest part of the song is found and used. `python scripts/song.py SONG --seconds 15 --list` shows the five strongest parts so the user can pick. The user chooses the song and is responsible for the right to post it: say once that copyrighted songs can get a post muted, then do what they ask. |
| `music_level`, `music_seed`, `music_bpm` | Loudness under the voice (default 0.3), a different tune for each seed, and tempo. The music drops by itself while the voice speaks. |
| `colors` | `paper` (light background), `ink` (dark text and dark cards), `accent`. |
| `transition` | `auto` (bar sweeps and pushes) or `fade` (soft dissolve). Film scenes fade by default. Can also be set on one scene. |

**Every scene** takes `type`, and may take `say` (spoken line, sets the scene's length), `length` (seconds, if longer than the voice needs), `images` (paths next to the spec file; a video file works in card scenes and plays inside the card), `kicker`, `headline`, `marquee`.

**Ad scenes**

| Type | Shows | Extra keys |
| --- | --- | --- |
| `hook` | Fast cuts through many pictures, lands on the last | |
| `fan` | 3 cards spread like a hand of cards | |
| `strips` | 3 tall pictures slide in | |
| `card` | 1 big picture | |
| `grid` | 4 pictures pop in | |
| `compare` | Before and after with a wiping divider | `labels` |
| `price` | Product with a swinging price tag | `price`, `old_price`, `badge` |
| `quote` | Customer review, stars fill in | `quote`, `name`, `role`, `stars` |
| `countdown` | 3, 2, 1 with a draining ring | `count`, `beat`, `after`, or `value` + `of` + `unit` |
| `zoom` | Slow push in on a product with labelled details | `point`, `zoom`, `callouts` |
| `punch` | One short line slammed in, text only | `highlight` |
| `steps` | Up to 4 numbered steps | `steps` |
| `stat` | A big number counting up | `value`, `prefix`, `suffix`, `caption`, `grouping` |
| `brand` | Brand name letter by letter | `name`, `sub`, `line` |
| `cta` | Contact card with a pulsing button | `pill`, `note` |

**Study scenes** (for notes and lessons)

| Type | Shows | Extra keys |
| --- | --- | --- |
| `title` | Chapter card | `number`, `label`, `title`, `sub` |
| `bullets` | Points arriving one at a time | `heading`, `points`, `mark` |
| `flow` | Flowchart: boxes pop in, arrows draw themselves | `heading`, `nodes`, `edges`, `direction` |
| `table` | Rows revealed one by one | `heading`, `columns`, `rows` |
| `timeline` | Dated events along a line | `heading`, `events` |
| `define` | Dictionary card for a term | `term`, `kind`, `meaning`, `example` |
| `teacher` | A cartoon teacher who blinks, talks and points at a board | `heading`, `points`, `images`, `side`, `skin`, `hair`, `shirt` |

Study items appear evenly across the scene. Give `at` (a list of seconds) to land each one on the narrator's word.

**Film scenes** are in section 12.

The full list of keys for each group is at the top of `scripts/reelkit/scenes_extra.py`, `scenes_study.py` and `scenes_film.py`. Read the one you need before writing a spec. `examples/ad.json` and `examples/icarus/icarus.json` are complete working specs.

How to write an ad:
1. Read the source (catalog, note, site). Pull the real pictures out of it. `python scripts/cutout.py photo.jpg --out cut --bg paper --shadow` cleans a product photo on a plain backdrop.
2. `python scripts/brandkit.py catalog.pdf --out brand.json` (or a logo image, or a web address) suggests `colors` that match the brand.
3. Open with a `hook` or `punch` that names what the viewer gains. End with `brand` then `cta`.
4. One short headline per scene, 3 to 7 words. The voice line can be a little longer.
5. Say only what the source says. No invented prices, materials, reviews or claims.
6. Always run `--stills` and look at the sheet before the full render. Then a `--draft` if the motion matters.
7. For another language, copy the spec and translate the words. Keep the pictures and order. Hindi, Bengali, Gujarati, Tamil, Punjabi, Urdu and Russian text draw correctly; ask a native reader to check Telugu, Kannada and Malayalam.

Speed: about 1.5 minutes for a 30 second reel at 1080p and 60 fps on an 8 core laptop. Film scenes are heavier. Tell the user an honest estimate, and use `--draft` first.

## 12. Film scenes (paintings, photos, stories)

For a story, a quote, a history or myth piece, or any video where pictures should feel alive. A slow zoom on a still is not enough: every film scene has layers that move.

| Type | Shows | Keys |
| --- | --- | --- |
| `film` | One picture, full frame, slow camera move, living layers | `from`, `to` (camera: `[x, y, zoom]`), `subject` (oval round the main figure, for depth), `particles` (`feathers`, `embers`, `dust`), `rays` (`[x, y]` of the light), `tint`, `dark` |
| `fall` | A cut-out figure falling through a rushing sky | `images`: `[sky, figure.png]` |
| `endcard` | Dark closing card with a name | `name`, `sub`, `line` |

All three take `caption`: words that appear one by one. Put `*stars*` round the words to colour with the accent. `caption_at` and `caption_span` time them to the voice.

How to make one:
1. **Pictures.** Use the user's own, or works that are free to use: old paintings and photos in the public domain (Wikimedia Commons states the licence for each file). Check the licence of every picture and write the credits in a text file next to the spec. Never use a picture whose licence is unknown.
2. **Look at each picture** before placing the camera. Choose `from` and `to` so the move tells something: start wide and end on the detail that matters.
3. **Lift a figure out** when it should move by itself:
   `python scripts/cutfigure.py grid painting.jpg --out grid.png`, read the grid, then
   `python scripts/cutfigure.py cut painting.jpg --outline "x,y x,y ..." --trim --figure figure.png --background sky.jpg`.
   Look at the result on a coloured background and fix the outline if needed.
4. **Voice.** Put the whole line in `narration`. Run `--stills` once: it prints when the narration ends and where its pauses are. Set each scene's `length` so the cuts fall inside the pauses, and set `caption_at` and `caption_span` to match.
5. **Sound.** `music: "cinematic"` suits most stories. A `fall` scene adds wind by itself.
6. `--stills`, then `--draft`, then the full render.

`examples/icarus/` is a finished film made this way.

**Drawn animation.** When the user wants a real cartoon and not pictures ("animate it", "like a cartoon", "not an image"), nothing in a spec will do it alone: the scenes have to be drawn in code. `scripts/reelkit/scenes_toon.py` is the worked example: four scene types (`toon_fly`, `toon_burn`, `toon_fall`, `toon_sea`) that tell the Icarus story with a figure rig, flapping wings, fire, smoke, clouds and sea, in an engraving look, used by `examples/icarus-toon/icarus.json`. For a new story, read that file, then write a new scene file the same way and add its name to the list at the bottom of `scenes.py`:
- A scene is `draw(canvas, scene, t, spec)` and must depend only on `t`, because frames are drawn in any order by several processes. No random state: use a hash of indexes.
- Build the character as joints whose angles are functions of time, with hair, cloth and feathers that lag behind.
- Draw vector shapes. Full-frame gradient fills, add-blend layers, blurs and large turned bitmaps are slow: cache them as sprites or draw them small and stretch.
- Check contact sheets of many moments, including several frames in a row of each motion, before the full render. Say honestly how close the look is to what the user asked for.
- Expect this to take much longer than a spec-only video. Tell the user so at the start.

## 13. Setting up after a fresh clone

Run these checks the first time, and tell the user what is missing in one short list:

1. `python --version` (3.10 or newer) and `pip install -r requirements.txt`.
2. ffmpeg: `winget install Gyan.FFmpeg` on Windows, `brew install ffmpeg-full` on macOS (the plain `ffmpeg` formula cannot draw captions), `sudo apt install ffmpeg` on Linux. Linux also needs `libegl1 libgl1 libfontconfig1`, and `fonts-noto-core` for Indian scripts.
3. Kokoro voice models (about 350 MB, optional but preferred): ask before downloading. The two links are in the README. Put them in `models/` or point `VAANICHITRA_MODELS` at their folder. Without them, use the online voices.
4. Prove it works: `python scripts/reel.py --spec examples/ad.json --stills test.png`, and look at the sheet.

`python -m pytest` runs the tests (needs `pip install -r requirements-dev.txt`).

## 14. Safety rules

- Never install a new video tool, plugin or model without checking it first and telling the user.
- Never send the user's footage or audio to a cloud service unless they said yes for that service.
- Keep the credit line for every photo, song or clip that needs one.
- Do not use copyrighted music in a video the user plans to post unless they say they have the rights.
