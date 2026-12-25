"""Motion 49 — kiểm tra hướng theo phím và tuổi gợi ý SAM2."""

from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from src.motion_overlay import MotionOverlay
from test_motion46 import remote, setup_remote


def test_recent_model_uses_inference_start(monkeypatch):
    monkeypatch.setattr("src.motion_overlay.time.perf_counter", lambda: 10.)
    stamp = SimpleNamespace(computed_at=9.99, started_at_ms=9760)
    assert not MotionOverlay._recent_model(stamp, 10.)
    stamp.started_at_ms = 9910
    assert MotionOverlay._recent_model(stamp, 10.)
    stamp.started_at_ms = None
    assert MotionOverlay._recent_model(stamp, 10.)
    assert not MotionOverlay._recent_model(stamp, 10.3)


def test_lamp_far_away_cannot_veto_rotation():
    wrapper, _, pts = setup_remote()
    t = wrapper.tracker
    t.hint = (390, 5, 430, 130)
    assert not t._crosses_model(pts[:, ::-1])
    t.hint = (125, 60, 200, 300)
    assert t._crosses_model(pts[:, ::-1])


def test_weak_selection_requires_consecutive_fresh_images(monkeypatch):
    wrapper, frame, pts = setup_remote()
    t = wrapper.tracker
    t.has_cluster = t.check_return = False
    t.selection_at = 0.
    t.model_hint = (150, 40, 230, 280)
    panel = cv2.resize(remote(), (40, 120), interpolation=cv2.INTER_AREA)
    hit = (1., pts, False, panel, False)
    responses = iter([hit, None, hit, hit])
    monkeypatch.setattr("src.panel_tracker.locate_screen", lambda *_: next(responses))
    for now in (.01, .04, .08):
        t._confirm_cluster(frame, now)
        assert not t.has_cluster
    t._confirm_cluster(frame, .12)
    assert t.has_cluster and t.check_return


@pytest.mark.parametrize("flip", [False, True])
def test_fit_uses_current_keys_not_model_location(flip):
    wrapper, frame, pts = setup_remote()
    t = wrapper.tracker
    if flip:
        frame = frame[::-1].copy()
        pts = np.roll(pts, 2, axis=0)
    t.hint = (163, 45, 243, 285)
    head = pts.copy()
    head[2:] = head[[1, 0]] + .48 * (head[2:] - head[[1, 0]])
    result = t._align_body(frame, head, True)
    assert result is not None
    assert abs(result[1][:, 0].mean() - 190) < 1
    assert np.linalg.norm(result[1][3] - result[1][0]) > 210
    frame[:] = 220
    assert t._align_body(frame, head, True) is None


@pytest.mark.parametrize("hint", [None, (380, 10, 420, 144)])
def test_turn_allowed_when_model_missing_or_far(monkeypatch, hint):
    from src import panel_tracker as pt

    wrapper, frame, pts = setup_remote()
    t = wrapper.tracker
    center = pts.mean(0)
    t.model_hint = hint
    t.anchor = 1., pts, None, 0, 0
    t.last = 1., center
    t.full_at = 1.
    rotated = np.float32((pts-center) @ [[0, 1], [-1, 0]] + center)
    sample = cv2.resize(remote(), (40, 120), interpolation=cv2.INTER_AREA)
    monkeypatch.setattr(pt, "_panels", lambda *_a, **_kw: iter(()))
    monkeypatch.setattr(pt, "rotated_panels", lambda *_: iter([(rotated, sample, False, False)]))
    monkeypatch.setattr(pt, "locate_screen", lambda *_a, **_kw: None)
    result = t.update(frame, 1.04, True, False)
    assert result is not None
    x, y, r, b = result[0]
    assert r-x > 2*(b-y)


def test_model_crop_cannot_show_blank_lamp():
    wrapper, frame, _ = setup_remote()
    t = wrapper.tracker
    t.hint = (150, 40, 230, 280)
    assert t._verify_crop(frame) is not None
    frame[40:280, 150:230] = 240
    assert t._verify_crop(frame) is None
