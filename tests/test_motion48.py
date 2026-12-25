"""Motion 48 — ánh sáng thay đổi không được làm mất mẫu nhận dạng."""

import cv2
import numpy as np
import pytest

from test_motion46 import remote, setup_remote


def test_cool_cast_requires_both_rims_and_screen():
    wrapper, frame, corners = setup_remote()
    t = wrapper.tracker
    panel = cv2.resize(remote(), (40, 120), interpolation=cv2.INTER_AREA)
    panel[:, :, 0] += 22
    before = panel.copy()
    hit = (0, corners, False, panel, False)
    assert t._can_restart(hit, False, frame)
    assert np.array_equal(panel, before)
    panel[10:35] = 245
    assert t._whole_panel(panel)
    assert not t._can_restart(hit, False, frame)
    panel[:] = before
    panel[:, 33:, 0] -= 22
    assert not t._whole_panel(panel)


def test_no_warm_or_extreme_compensation():
    wrapper, _, _ = setup_remote()
    t = wrapper.tracker
    for color in [(160, 170, 185), (220, 162, 170), (90, 74, 70)]:
        assert not t._body_color_matches(np.full((120, 40, 3), color, np.uint8))


def test_glare_cannot_refresh_anchor(monkeypatch):
    wrapper, frame, pts = setup_remote()
    t = wrapper.tracker
    t.anchor = 1., pts, None, 0, 0
    t.last = 1., pts.mean(0)
    t.full_at = 1.
    panel = cv2.resize(remote(), (40, 120), interpolation=cv2.INTER_AREA)
    panel[4:35] = 245
    monkeypatch.setattr(t, "_best", lambda *_: (1., pts, False, panel, False))
    for now in np.arange(1.1, 1.8, .1):
        assert t.update(frame, now, True, False) is not None
        assert t.full_at == t.anchor[0] == 1.
        assert not t.independent
    assert t.update(frame, 1.85, True, False) is None
    assert t.update(frame, 3., True, False) is None


@pytest.mark.parametrize("width", [89, 100])
def test_clipped_fit_cannot_use_padded_edges(monkeypatch, width):
    wrapper, frame, pts = setup_remote()
    t = wrapper.tracker
    def reject_padding(_):
        raise AssertionError("Không dùng viền đen để xác minh phím")

    monkeypatch.setattr(t, "_whole_panel", reject_padding)
    for direction in (np.float32([0, 1]), np.float32([1, 0])):
        start = np.float32([400, 220])
        across = direction[::-1] * width
        along = direction * 325
        expanded = start + np.float32([[0, 0], across, across+along, along])
        t.body_size = (1., 80., 240.)
        assert np.allclose(t._steady_body(frame, expanded, 1.05), expanded)


@pytest.mark.parametrize("clipped", [True, False])
def test_only_intact_anchor_can_reject_reversed_pose(monkeypatch, clipped):
    from src import panel_tracker as pt

    wrapper, frame, pts = setup_remote()
    t = wrapper.tracker
    sample = cv2.resize(remote(), (40, 120), interpolation=cv2.INTER_AREA)
    old = np.roll(pts, 2, axis=0)
    if clipped:
        old[:, 1] += 40
    t.anchor = 1., old, None, 0, 0
    t.last = 1., old.mean(0)
    t.full_at = 1.
    monkeypatch.setattr(pt, "_panels", lambda *_args, **_kwargs: iter(()))
    monkeypatch.setattr(pt, "rotated_panels", lambda *_: iter([(pts, sample, False, False)]))
    monkeypatch.setattr(pt, "locate_screen", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(t, "_bridge", lambda *_: None)
    monkeypatch.setattr(pt, "locate_part", lambda *_: None)
    monkeypatch.setattr(pt, "track_margin", lambda *_: None)
    monkeypatch.setattr(pt, "follow_motion", lambda *_: None)
    assert (t.update(frame, 1.04, True, False) is not None) == clipped
