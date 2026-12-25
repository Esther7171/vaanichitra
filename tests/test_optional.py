"""Parts that may or may not be there. Each test skips until its file exists. Only loose facts are checked."""
import importlib

import pytest

np = pytest.importorskip("numpy")
skia = pytest.importorskip("skia")


@pytest.mark.parametrize("name", ["reelkit.music", "reelkit.scenes_extra", "reelkit.scenes_study", "reelkit.scenes_film", "reelkit.clips",
                                  "cutout", "brandkit"])
def test_imports(name):
    pytest.importorskip(name)


@pytest.mark.parametrize("name", ["reelkit.scenes_extra", "reelkit.scenes_study", "reelkit.scenes_film"])
def test_extra_scenes_register(name):
    pytest.importorskip(name)
    scenes = importlib.import_module("reelkit.scenes")
    assert len(scenes.SCENES) > 7
    assert set(scenes.SCENES) == set(scenes.MIN_LENGTH) and scenes.DARK <= set(scenes.SCENES)


def scene_types():
    try:
        return sorted(importlib.import_module("reelkit.scenes").SCENES)
    except Exception:                                    # reported by the tests below, not while collecting
        return ["hook", "fan", "strips", "card", "grid", "brand", "cta"]


@pytest.mark.parametrize("kind", scene_types())
def test_scene_draws(kind, pictures):
    core = importlib.import_module("reelkit.core")
    scenes = importlib.import_module("reelkit.scenes")
    scene = {"type": kind, "headline": "A short headline", "images": list(pictures)}
    spec = {"brand": "BRAND", "scenes": [scene], "fps": 15,
            "colors": {"paper": "#F4F1EA", "ink": "#14213D", "accent": "#B8935A"}}
    surface = skia.Surface(core.W, core.H)
    for t in (0.0, 1.0, 3.0):
        surface.getCanvas().clear(skia.ColorTRANSPARENT)
        scenes.SCENES[kind](surface.getCanvas(), scene, t, spec)
    assert surface.toarray()[..., 3].min() == 255         # the whole frame is covered
    assert len(np.unique(surface.toarray()[::20, ::20].reshape(-1, 4), axis=0)) > 1


def test_music_bed():
    music = pytest.importorskip("reelkit.music")
    rate = importlib.import_module("reelkit.core").RATE
    sound = np.asarray(music.bed(6.0))
    assert abs(sound.shape[0] - 6.0 * rate) <= rate * 0.05
    assert np.isfinite(sound).all() and 0 < np.abs(sound).max() <= 1.0
