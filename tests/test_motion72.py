"""Hai bút xanh khác thân, thử lúc thu nhỏ và lia nhanh."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.pen_ends import PenEnds
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult


def ink(sat):
    return cv2.cvtColor(np.uint8([[[113, sat, 170]]]), cv2.COLOR_HSV2BGR)[0, 0]


def far_pen():
    f = np.full((320, 320, 3), 92, np.uint8)
    f[140:156, 153:166] = ink(155)
    f[156:204, 154:165] = 215
    f[170:185, 142:176] = (80, 110, 160)
    return f


def white_tracker():
    p = CappedPen(235, (113, 185, 143), 170)
    p.scale_delta = 32.
    p.profile = np.arange(7)*6.+150
    p.confirmed = .1
    p.pose = 23., np.array([0., 1.]), np.array([160., 150.])
    p.far_ready = True
    return p


@pytest.mark.parametrize('angle', range(0, 360, 45))
def test_far_turn_after_partial_cover(angle):
    p = white_tracker()
    mat = cv2.getRotationMatrix2D((160, 148), angle, 1.)
    f = cv2.warpAffine(far_pen(), mat, (320, 320))
    hit = p.update(f, .16, True, False)
    tail = np.rint(mat @ [159, 198, 1]).astype(int)
    assert hit and hit[1][tail[1], tail[0]]
    assert p.bridged and p.confirmed == .1
    assert p.update(f, .30, False, False) is None


@pytest.mark.parametrize('case', ['stale', 'conflict', 'two_pens', 'ballpoint', 'dark',
                                  'no_cap', 'skin', 'blocked', 'no_lock', 'only_blue'])
def test_no_false_far_recovery(case):
    p, f = white_tracker(), far_pen()
    if case == 'conflict':
        p.conflict = p.pose[2], 23., []
    elif case == 'two_pens':
        f[:, 200:225] = f[:, 145:170]
    elif case == 'ballpoint':
        f[204:225, 154:165] = ink(69)
    elif case == 'dark':
        f[156:, :] = 78
    elif case == 'no_cap':
        f[140:156] = 92
    elif case == 'skin':
        f[156:205, 154:165] = (110, 145, 185)
    elif case == 'blocked':
        assert p.update(f, .14, True, True) is None
    elif case == 'no_lock':
        p.far_ready = False
    elif case == 'only_blue':
        f[156:] = ink(100)
    assert p.update(f, 1.3 if case == 'stale' else .16, True, False) is None


def ball(x=160, faded=False):
    f = np.full((360, 480, 3), 109, np.uint8)
    f[75:275, x-7:x+7] = 174
    f[75:119, x-7:x+7] = ink(74 if faded else 173)
    f[119:232, x-3:x+3] = ink(37 if faded else 48)
    f[232:275, x-7:x+7] = ink(80 if faded else 170)
    return f


def locked_pair():
    f = ball()
    p = PenEnds.create(f[75:275, 142:178], (142, 75, 178, 275))
    assert p.ink_core
    for i in range(4):
        assert p.update(f, i*.04, True, False)
    return p


@pytest.mark.parametrize('x', [65, 119, 240])
def test_rapid_pair_measures_both_tips(x):
    p = locked_pair()
    original = p.anchor.copy()
    f = ball(x, True)
    points = p._rapid_pair(f, cv2.cvtColor(f, cv2.COLOR_BGR2HSV), .19)
    assert points is not None and abs(points[:, 0].mean()-x) < 3
    assert np.array_equal(p.anchor, original)
    assert p.strong_at == .12


@pytest.mark.parametrize('case', ['second', 'white', 'no_core', 'no_lock', 'one',
                                  'expired', 'blocked', 'no_tips'])
def test_rapid_pair_cannot_confirm_other_object(case):
    p, f = locked_pair(), ball(174, True)
    if case == 'second':
        f[:, 220:] = ball(250, True)[:, 220:]
    elif case == 'white':
        f[119:232, 167:181] = 235
    elif case == 'no_core':
        f[119:232] = 109
    elif case == 'no_lock':
        p.ink_core = False
    elif case == 'one':
        f[232:] = 109
    elif case == 'blocked':
        p.update(f, .15, True, True)
    elif case == 'no_tips':
        f.fill(109)
    now = 1.4 if case == 'expired' else .19
    assert p._rapid_pair(f, cv2.cvtColor(f, cv2.COLOR_BGR2HSV), now) is None


def test_warning_cannot_persist_without_new_evidence():
    p, f = locked_pair(), ball(192, True)
    p.during_switch(f, .18, True)
    assert p.switch_box(f, .18, True)
    assert not p.switch_box(f, .31, False)
    f.fill(90)
    p.during_switch(f, .32, True)
    assert p.switch_box(f, .32, True) is None


@pytest.mark.parametrize('color', [(92, 92, 92), (64, 76, 92)])
def test_reject_split_shaft_with_background_gap(color):
    p, f = white_tracker(), far_pen()
    f[170:185] = 92
    f[np.all(f == 92, axis=2)] = color
    for t in (.16, .55, 1.05):
        assert p.update(f, t, True, False) is None


@pytest.mark.parametrize('x', [250, 300])
def test_switch_cannot_jump_to_distant_pair(x):
    p, f = locked_pair(), ball(x, True)
    p.during_switch(f, .18, True)
    assert not p.switch_box(f, .18, True)


@pytest.mark.parametrize('blocked,face', [(False, True), (True, False), (False, False)])
def test_switch_veto_in_overlay(blocked, face):
    f = ball(192, True)
    overlay = MotionOverlay((142, 75, 178, 275), ball())
    overlay.ends = locked_pair()
    overlay.observe(1, f)
    result = TrackingResult(1, np.zeros(f.shape[:2], bool), (0, 0, 0, 0), -2, 100)
    stamp = StampedResult(1, result, .18, input_seq=1, input_frame=f, bam_mat=face)
    out = overlay.project(stamp, f, now=.18, blocked=blocked, model_switch=True)
    if blocked or face:
        assert out.mask is None and not any(out.bbox)
    else:
        assert overlay.reason == 'pen_warning' and out.mask.any()
    assert not result.mask.any()


def test_new_blank_frame_cannot_reuse_same_timestamp():
    p = locked_pair()
    p.rapid = .18, p.anchor.copy()
    assert p.update(np.full_like(ball(), 109), .18, True, False) is None
    assert p.update(np.full_like(ball(), 109), .19, False, False) is None


def test_rapid_waits_for_real_pair_after_ambiguity(monkeypatch):
    p, f = locked_pair(), ball(175, True)
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    with monkeypatch.context() as m:
        m.setattr(p, '_measure', lambda *args: (None, 'ends_ambiguous'))
        assert p.update(f, .14, True, False) is None
        m.setattr(p, '_measure', lambda *args: (None, 'ends_missing'))
        p.update(f, .16, True, False)
        assert p._rapid_pair(f, hsv, .17) is None
    for t in [.18, .21, .24]:
        p.update(ball(), t, True, False)
    assert p._rapid_pair(f, hsv, .26) is not None
