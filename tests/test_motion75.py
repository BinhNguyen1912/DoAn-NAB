"""Motion 75 — đo lại nắp ngược sáng và kiểm tra khi nhìn dọc bút."""

import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


def frame(level=114, contrast=38, size=1., shift=0):
    image = np.full((480, 640, 3), 173, np.uint8)
    image[120:160, 306:334] = (78, 32, 24)
    image[160:200, 306:334] = (78+contrast, 49, 34)
    image[200:360, 306:334] = level
    matrix = cv2.getRotationMatrix2D((320, 240), 0, size)
    matrix[0, 2] += shift
    return cv2.warpAffine(image, matrix, (640, 480), borderValue=(173,)*3)


def seed():
    f = frame(contrast=15)
    p = CappedPen.probe_selection(f[120:360, 298:342], (298, 120, 342, 360))
    assert p.backlit and p.dim_delta == 15
    return p


def tracked():
    p = seed()
    for i in range(5):
        hit = p.update(frame(), i/30, True, False)
    assert hit and p.dim_delta == 38 and p.calibrated
    return p


@pytest.mark.parametrize('contrast', [0, 12, -28])
def test_no_learning_without_consistent_bands(contrast):
    p = seed()
    for i in range(6):
        p.update(frame(contrast=contrast), i/30, True, False)
    assert p.dim_delta == 15 and not p.calibrated


def test_repeated_or_blocked_image_cannot_teach_contrast():
    p = seed()
    for i in range(3):
        p.update(frame(), i/30, True, False)
    assert p.contrast_sample is not None and not p.calibrated
    p.update(frame(), .1, False, False)
    assert not p.calibrated
    assert not p.update(frame(), .13, True, True)
    assert p.contrast_sample is None
    assert not p.update(frame(), .16, True, False)
    assert not p.calibrated


@pytest.mark.parametrize('level', [76, 93, 111])
def test_distant_pen_reverses_on_dark_shaft(level):
    p = tracked()
    for i, shift in enumerate([0, 0, 16, 38, 56, 34, 5, -12], 6):
        f = frame(level, size=.49, shift=shift)
        hit = p.update(f, i/30, True, False)
        if i > 6:
            assert hit and hit[1][240, 320+shift]
            assert hit[0][3] - hit[0][1] >= 100


def turning():
    p = tracked()
    f = frame()
    f[269:360] = 173
    for t in (.139, .146, .154):
        assert p.update(f, t, True, False)
    assert p.last[4] <= 1.85
    return p


def tip(x=320, y=201):
    f = np.full((480, 640, 3), 181, np.uint8)
    cv2.circle(f, (x, y), 14, (111, 51, 33), -1)
    return f


def test_end_on_is_brief_and_does_not_reset_confirmed():
    p = turning()
    before = p.confirmed
    for t in (.165, .2, .23):
        hit = p.update(tip(), t, True, False)
        assert hit and hit[1][201, 320]
        assert p.bridged and p.confirmed == before
        assert hit[0][3] - hit[0][1] < 53
    assert not p.update(tip(), .30, False, False)
    assert not p.update(tip(), .31, True, False)
    assert not p.update(tip(), .34, True, False)


@pytest.mark.parametrize('x,y', [(120, 201), (320, 90), (391, 201)])
def test_distant_or_wrong_direction_circle_is_not_a_cap(x, y):
    p = turning()
    assert not p.update(tip(x, y), .166, True, False)


def test_no_tip_when_two_blue_objects_or_blocked():
    p = turning()
    f = tip()
    cv2.circle(f, (395, 240), 14, (111, 51, 33), -1)
    assert not p.update(f, .166, True, False)
    p = turning()
    assert p.update(tip(), .166, True, False)
    assert not p.update(tip(), .20, True, True)
    assert p.tip_since is None
    assert not p.update(tip(), .23, True, False)


def test_ballpoint_or_empty_scene_cannot_extend_tip():
    for fault in ('blue', 'empty'):
        p = turning()
        assert p.update(tip(), .166, True, False)
        f = frame()
        if fault == 'blue':
            f[310:360, 306:334] = (139, 72, 51)
        else:
            f[:] = 180
        for t in (.2, .24, .27, .33, .47):
            assert not p.update(f, t, True, False)


def test_disc_cannot_replace_full_length_pen_or_drift_sideways():
    p = tracked()
    assert not p.update(tip(), .166, True, False)
    p = turning()
    assert p.update(tip(), .166, True, False)
    p.update(tip(355), .2, True, False)
    assert not p.update(tip(390), .23, True, False)


@pytest.mark.parametrize('fault', ['reversed', 'pale_tail'])
def test_wrong_pen_cannot_take_over_during_return(fault):
    p = turning()
    assert p.update(tip(), .166, True, False)
    before = p.confirmed
    f = frame(shift=145)
    if fault == 'reversed':
        f[120:200] = f[120:200][::-1]
    else:
        f[310:360, 451:479] = (153, 122, 111)
    for t in (.2, .23, .26, .3):
        assert not p.update(f, t, True, False)
        assert p.confirmed == before
