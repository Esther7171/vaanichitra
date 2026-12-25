"""Shared test set-up: put scripts/ on the import path and find ffmpeg."""
import os
import sys

import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
os.environ.pop("REELKIT_SIZE", None)      # tests in this process always use the tall size


@pytest.fixture(scope="session")
def tools():
    """(ffmpeg, ffprobe), or skip the test when they are not installed."""
    import quick_video
    try:
        return quick_video.find_tool("ffmpeg"), quick_video.find_tool("ffprobe")
    except SystemExit:
        pytest.skip("ffmpeg and ffprobe are not installed")


@pytest.fixture
def pictures(tmp_path):
    """Four plain pictures in different colours and shapes."""
    paths = []
    for n, (colour, size) in enumerate([("#b04040", (400, 600)), ("#40b040", (600, 400)),
                                        ("#4040b0", (500, 500)), ("#b0b040", (300, 700))]):
        path = tmp_path / f"pic{n}.png"
        Image.new("RGB", size, colour).save(path)
        paths.append(str(path))
    return paths
