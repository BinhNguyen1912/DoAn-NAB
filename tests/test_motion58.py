"""Nhận lại bút sau khi có vật xanh cạnh tranh."""
import numpy as np

from src.capped_pen import CappedPen


def scene(x=100):
    f = np.full((360, 480, 3), 95, np.uint8)
    f[50:140, x:x+30] = (150, 60, 30)
    f[140:290, x:x+30] = np.linspace(145, 235, 30).astype(np.uint8)[None, :, None]
    return f


def conflict():
    p = CappedPen.create(scene()[50:290, 100:130], (100, 50, 130, 290))
    p.update(scene(), 0, True, False)
    assert p.update(scene(), .05, True, False)
    both = scene()
    both[:, 200:] = scene(240)[:, 200:]
    assert not p.update(both, .1, True, False)
    return p


def test_competitor_at_previous_position():
    p = conflict()
    wrong = scene()
    wrong[140:290, 100:130] = 185
    for t in (.15, .2, .3):
        assert not p.update(wrong, t, True, False)
    assert not p.update(scene(), .35, True, False)
    assert p.update(scene(), .4, True, False)


def test_recover_away_from_both_after_two_fresh_frames():
    p = conflict()
    for t in (.15, .3, .4):
        assert not p.update(scene(240), t, True, False)
    assert not p.update(scene(395), .45, True, False)
    assert not p.update(scene(395), .46, False, False)
    hit = p.update(scene(395), .5, True, False)
    assert hit and hit[1][245, 410]


def test_dim_shaft_against_bright_background():
    f = scene()
    f[f == 95] = 220
    f[140:290, 100:130] = 138
    p = CappedPen.create(f[50:290, 100:130], (100, 50, 130, 290))
    p.update(f, 0, True, False)
    hit = p.update(f, .05, True, False)
    assert hit and hit[1][260, 115]


def test_clipped_blue_patch_next_to_light_strip():
    p = CappedPen.create(scene()[50:290, 100:130], (100, 50, 130, 290))
    p.update(scene(), 0, True, False)
    assert p.update(scene(), .05, True, False)
    f = np.full_like(scene(), 95)
    f[322:, 210:226] = (150, 60, 30)
    f[246:322, 210:226] = 185
    for t in (.4, .5, .6):
        assert not p.update(f, t, True, False)
