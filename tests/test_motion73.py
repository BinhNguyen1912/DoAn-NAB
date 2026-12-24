"""Motion 73 — thay đổi ánh sáng chỉ có ích nếu còn đúng nắp và hai biên thân."""

import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


def scene(level=140, *, angle=0, scale=1., fault=None, ambient=183):
    frame = np.full((480, 640, 3), ambient, np.uint8)
    top, neck = (100, 44, 27), (151, 80, 45)
    if level < 105:
        top, neck = (41, 16, 12), (75, 40, 22)
    if fault == 'reverse':
        top, neck = neck, top
    frame[120:160, 306:334] = top
    frame[160:200, 306:334] = neck
    frame[200:360, 306:334] = level
    if fault == 'other_tip':
        frame[305:360, 306:334] = top
    elif fault == 'second':
        frame[120:200, 130:158] = top
    elif fault == 'gap':
        frame[232:268, 306:334] = ambient
    elif fault == 'hand':
        frame[200:360, 306:334] = (58, 69, 101)
    elif fault == 'wall':
        frame[200:] = level
    elif fault == 'edge':
        frame[200:360, 306:] = level
    mat = cv2.getRotationMatrix2D((320, 240), angle, scale)
    return cv2.warpAffine(frame, mat, (640, 480), borderValue=(ambient,)*3)


def locked(level=140):
    f = scene(level)
    p = CappedPen.create(f[120:360, 298:342], (298, 120, 342, 360))
    assert p and p.dim_delta >= 20
    for i in range(4):
        hit = p.update(f, i/30, True, False)
    assert hit is not None
    return p


@pytest.mark.parametrize('angle', [0, 90, 135, 180, 270])
@pytest.mark.parametrize('scale,level', [(.65, 62), (1., 74), (1.35, 93)])
def test_reacquire_under_changed_light(angle, scale, level):
    p = locked()
    empty = np.full((480, 640, 3), 173, np.uint8)
    assert not p.update(empty, .6, True, False)
    p.model_hint = (10, 0, 639, 479)
    f = scene(level, angle=angle, scale=scale)
    assert p.update(f, .8, True, False) is None
    result = p.update(f, .84, True, False)
    assert result is not None
    (x, y, r, b), mask = result
    assert mask[240, 320]
    theta = np.deg2rad(angle)
    for end in (-1, 1):
        assert x <= 320 + end*scale*110*np.sin(theta) <= r
        assert y <= 240 + end*scale*110*np.cos(theta) <= b
    assert np.hypot(r-x, b-y) < 300*scale
    assert p.brightness == 105


@pytest.mark.parametrize('fault', ['second', 'reverse', 'gap', 'other_tip', 'hand', 'wall', 'edge'])
def test_no_dark_recovery_from_ambiguous_or_incomplete_shaft(fault):
    p = locked()
    f = scene(73, fault=fault)
    assert p._dim_pen(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), .6) is None
    for t in (.7, .74, .78):
        assert p.update(f, t, True, False) is None


def test_no_stale_or_blocked_recovery():
    p, f = locked(), scene(70)
    assert p.update(f, .15, True, False)
    assert not p.update(f, .30, False, False)
    assert not p.update(f, .33, True, True)
    assert not p.update(f, .35, True, False)
    assert p.update(f, .39, True, False)


def test_bright_selection_then_dark_horizontal_return():
    p = locked(205)
    f = scene(70, angle=90)
    assert p.update(f, .7, True, False) is None
    hit = p.update(f, .74, True, False)
    assert hit is not None
    x, y, r, b = hit[0]
    assert x <= 210 and r >= 430 and b-y < 50


def test_gray_background_does_not_join_two_short_segments():
    p = locked()
    f = scene(73)
    f[230:300] = 73
    assert p._dim_pen(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), .15) is None


@pytest.mark.parametrize('level', [73, 140])
def test_dark_distractor_cannot_replace_covered_original(level):
    p = locked()
    f = np.full((480, 640, 3), 100, np.uint8)
    f[120:200, 306:334] = (58, 69, 101)
    f[200:360, 306:334] = 150
    f[:, 373:401] = scene(73, ambient=100)[:, 306:334]
    for t in (.133, .166, .2, .33, .6):
        hit = p.update(f, t, True, False)
        assert not hit or hit[0][2] < 373
    for t in (.7, .74, .78):
        hit = p.update(scene(level), t, True, False)
        if t == .7:
            assert not hit
    assert hit and hit[0][0] <= 320 <= hit[0][2]


@pytest.mark.parametrize('level,stop', [(145, 260), (73, 280)])
def test_blurred_ballpoint_cannot_reappear_as_short_white_pen(level, stop):
    p = locked()
    other = scene(145, fault='other_tip')
    assert p.update(other, .7, True, False) is None
    assert p.other_tip_at == .7
    partial = scene(level)
    partial[stop:360] = 183
    for t in (.74, .78, .82):
        assert p.update(partial, t, True, False) is None
    for t in (.86, .9, .94):
        hit = p.update(scene(), t, True, False)
    assert hit
