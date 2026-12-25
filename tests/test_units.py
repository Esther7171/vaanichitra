"""Pure functions: no network, no voice model, no ffmpeg."""
import asyncio
import os
import re
import subprocess
import sys

import note_video
import pytest
import quick_video
import storyboard
import voice
from PIL import Image

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


@pytest.mark.parametrize("module", [quick_video, voice])
@pytest.mark.parametrize("seconds, text", [
    (0, "00:00:00,000"), (-1, "00:00:00,000"), (1.5, "00:00:01,500"),
    (61.0004, "00:01:01,000"), (59.9999, "00:01:00,000"), (3723.045, "01:02:03,045")])
def test_stamp(module, seconds, text):
    assert module.stamp(seconds) == text


def test_resolve_names():
    assert voice.resolve("hindi-female") == "hi-IN-SwaraNeural"
    assert voice.resolve(" Indian Male ") == "en-IN-PrabhatNeural"
    assert voice.resolve("kokoro_british_male") == "kokoro:bm_george:en-gb"
    assert voice.resolve("kokoro:af_heart:en-us") == "kokoro:af_heart:en-us"
    assert voice.resolve("fr-FR-HenriNeural") == "fr-FR-HenriNeural"
    assert voice.DEFAULT in voice.VOICES
    with pytest.raises(SystemExit, match="Unknown voice"):
        voice.resolve("martian")


def test_missing_kokoro_model_says_where_to_get_it(tmp_path, monkeypatch):
    monkeypatch.setenv("VAANICHITRA_MODELS", str(tmp_path / "a"))
    monkeypatch.setattr(voice, "MODELS", str(tmp_path / "b"))
    with pytest.raises(SystemExit) as stop:
        asyncio.run(voice.speak("hi", "kokoro:af_heart:en-us", "+0%", "+0Hz", str(tmp_path / "x.wav"), None))
    for word in ("VAANICHITRA_MODELS", "https://", "kokoro-v1.0.onnx", "voices-v1.0.bin", str(tmp_path / "a")):
        assert word in str(stop.value)


def test_kokoro_model_folder_from_environment(tmp_path, monkeypatch):
    for name in voice.MODEL_FILES:
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setenv("VAANICHITRA_MODELS", str(tmp_path))
    assert voice.kokoro_files() == [str(tmp_path / name) for name in voice.MODEL_FILES]


def test_online_voice_offline_is_a_clear_message(tmp_path, monkeypatch):
    edge_tts = pytest.importorskip("edge_tts")

    async def no_network(self):
        raise OSError("no network")
        yield  # makes this an async generator, like the real one

    monkeypatch.setattr(edge_tts.Communicate, "stream", no_network)
    out = tmp_path / "x.mp3"
    with pytest.raises(SystemExit, match="internet connection"):
        asyncio.run(voice.speak("hi", voice.resolve("indian-male"), "+0%", "+0Hz", str(out), None))
    assert not out.exists()


def test_modes_and_styles():
    assert set(quick_video.MODES) == {"reel", "short", "youtube"}
    for mode in quick_video.MODES.values():
        assert set(mode) == {"name", "vertical", "limit", "best", "lift"}
        assert mode["limit"] is None or mode["best"] <= mode["limit"]
    for style in quick_video.STYLES.values():
        assert 0.5 < style["scale"] < 2
        assert re.findall(r"&H[0-9A-F]{8}(?![0-9A-F])", style["look"])


def test_sentences_and_even_srt(tmp_path):
    lines = quick_video.sentences("One. Two two! भारत। Last")
    assert lines == ["One.", "Two two!", "भारत।", "Last"]
    path = tmp_path / "x.srt"
    quick_video.write_even_srt(path, ["aa", "bbbb"], 0, 6)
    text = path.read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:02,000\naa" in text and "00:00:02,000 --> 00:00:06,000\nbbbb" in text


@pytest.mark.parametrize("system, english, hindi, tamil", [
    ("win32", "Segoe UI", "Nirmala UI", "Nirmala UI"),
    ("darwin", "Helvetica Neue", "Kohinoor Devanagari", "Tamil MN"),
    ("linux", "Noto Sans", "Noto Sans Devanagari", "Noto Sans Tamil")])
def test_caption_font_per_system(monkeypatch, system, english, hindi, tamil):
    monkeypatch.setattr(sys, "platform", system)
    assert quick_video.caption_font("Hello") == english
    assert quick_video.caption_font("नमस्ते।") == hindi
    assert quick_video.caption_font("வணக்கம்") == tamil


@pytest.mark.parametrize("system, hint", [("win32", "winget"), ("darwin", "brew"), ("linux", "apt")])
def test_find_tool(monkeypatch, tmp_path, system, hint):
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(quick_video.shutil, "which", lambda name: "/on/path/" + name)
    assert quick_video.find_tool("ffmpeg") == "/on/path/ffmpeg"
    monkeypatch.setattr(quick_video.shutil, "which", lambda name: None)
    assert quick_video.tool_places()
    monkeypatch.setattr(quick_video, "tool_places", lambda: [str(tmp_path / "*")])
    with pytest.raises(SystemExit, match=hint):
        quick_video.find_tool("ffmpeg")
    (tmp_path / "bin").mkdir()
    tool = tmp_path / "bin" / ("ffmpeg.exe" if system == "win32" else "ffmpeg")
    tool.write_bytes(b"")
    assert quick_video.find_tool("ffmpeg") == str(tool)


def test_extract_topic():
    got = note_video.extract(os.path.join(DATA, "note.md"), "overview")
    assert got["topic"] == "1. Overview"
    assert got["diagrams_skipped"] == 1
    assert [s["heading"] for s in got["sections"]] == ["1. Overview", "Detail"]
    first = got["sections"][0]["text"].splitlines()
    assert first == ["This is bold and a link and web.", "First point", "Done point", "Term | Meaning", "Act | A law"]
    assert "भारत का संविधान।" in got["sections"][1]["text"]
    assert "Not part" not in str(got["sections"]) and "#tag" not in str(got["sections"])
    # The note says PIC.png and the file is pic.png, which must also work where file names are case-sensitive.
    assert [p["under"] for p in got["pictures"]] == ["1. Overview"]
    assert os.path.isfile(got["pictures"][0]["path"])


def test_extract_whole_note_and_unknown_topic():
    note = os.path.join(DATA, "note.md")
    got = note_video.extract(note, None)
    assert got["topic"] == "note" and "tags" not in str(got["sections"])
    with pytest.raises(SystemExit, match="Overview"):
        note_video.extract(note, "cooking")


def test_extract_command_prints_hindi():
    """The terminal's own encoding must not matter."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
    env["PYTHONIOENCODING"] = "ascii"
    done = subprocess.run([sys.executable, note_video.__file__, "extract", "--note", os.path.join(DATA, "note.md")],
                          capture_output=True, env=env)
    assert done.returncode == 0, done.stderr
    assert "संविधान" in done.stdout.decode("utf-8")


def test_shift_srt(tmp_path):
    path = tmp_path / "x.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,500\nनमस्ते\n\n", encoding="utf-8")
    assert note_video.shift_srt(path, 60, 7) == ["7\n00:01:01,000 --> 00:01:02,500\nनमस्ते"]


def test_storyboard(pictures, tmp_path):
    out = tmp_path / "sheet.png"
    storyboard.build(pictures[:1] * 5, out)              # tall pictures: 4 in a row, 640 high
    assert Image.open(out).size == (24 + 4 * (427 + 24), 24 + 2 * (640 + 24))
    storyboard.build(pictures[1:2] * 2, out)             # wide pictures: up to 3 in a row, 360 high
    assert Image.open(out).size == (24 + 2 * (540 + 24), 24 + 360 + 24)
    with pytest.raises(SystemExit):
        storyboard.build([], out)
