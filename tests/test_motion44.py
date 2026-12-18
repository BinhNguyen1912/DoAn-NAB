"""Motion 44 — đổi sáng, xoay điều khiển và từ chối tay."""
from types import SimpleNamespace

import numpy as np

import src.panel_backlit as pb
from src.adaptive_panel import AdaptivePanel
from src.panel_edge import _button_shell


def test_moderate_exposure_needs_seed_without_rewriting_image(monkeypatch):
    frame = np.full((240, 320, 3), 84, np.uint8)
    box = (60, 20, 120, 200)
    patch = frame[20:200, 60:120]
    seen = []

    def create(sample, selection):
        seen.append(sample.mean())
        return AdaptivePanel(selection)

    monkeypatch.setattr(AdaptivePanel, "create", create)
    monkeypatch.setattr(AdaptivePanel, "seed", lambda self, image: None)
    assert AdaptivePanel.probe_selection(frame, patch, box) is None
    monkeypatch.setattr(AdaptivePanel, "seed", lambda self, image: setattr(self, "initial", image))
    panel = AdaptivePanel.probe_selection(frame, patch, box)
    assert panel is not None and not panel.retry_dark
    assert 100 < seen[0] < 110 and np.all(frame == 84)


def test_red_key_cannot_be_a_strip_of_skin():
    patch = np.full((120, 40, 3), 125, np.uint8)
    patch[39:53, 13:27] = (80, 90, 155)
    assert _button_shell(patch)
    patch[39:53, :12] = (78, 86, 109)
    assert not _button_shell(patch)


def panel_for_turn():
    tracker = SimpleNamespace(has_cluster=True, pending=None, independent=False)
    panel = pb.CalibratedPanel(tracker, (-12., 0., 10.), 1.)
    panel.turn_anchor = (0., np.float32([150, 100]), 200.)
    panel.shape = (240, 320, 3)
    return panel


def test_turn_cannot_follow_ambiguous_keys_or_expire_late(monkeypatch):
    panel = panel_for_turn()
    panel.turn_pose = (0., np.float32([150, 100]), np.zeros((4, 2)))
    panel.turn_size = (0., 200.)
    frame = np.zeros(panel.shape, np.uint8)
    monkeypatch.setattr(pb, "_keys", lambda *_: [(150, 100, 20, .7)] * 2)
    assert panel._follow_turn(frame, .03) is None
    monkeypatch.setattr(pb, "_keys", lambda *_: [(150, 100, 20, .7)])
    assert panel._follow_turn(frame, .11) is None


def test_turn_does_not_renew_on_duplicates_and_resets_on_block(monkeypatch):
    panel = panel_for_turn()
    frame = np.zeros(panel.shape, np.uint8)
    hand = (20, 40, 120, 239), None
    horizontal = (20, 40, 220, 110), None
    panel.turn_hit = (.1, horizontal)
    panel.turn_size = (.1, 200.)
    monkeypatch.setattr(panel, "_track", lambda f, t, fresh, blocked: None if blocked else hand)
    assert panel.update(frame, .15, False, False) == horizontal
    assert panel.update(frame, .25, False, False) is None
    assert panel.update(frame, .26, True, True) is None
    assert panel.turn_hit is panel.turn_size is panel.turn_anchor is None


def test_turn_rejects_bottom_fragment_and_ambiguous_hand(monkeypatch):
    panel = panel_for_turn()
    frame = np.zeros(panel.shape, np.uint8)
    hand = (10, 100, 80, 220), None
    monkeypatch.setattr(panel, "_track", lambda *_: hand)
    monkeypatch.setattr(panel, "_turn", lambda *_: False)
    assert panel.update(frame, .05, True, False) is None
    pts = np.float32([[40, 206], [40, 260], [220, 260], [220, 206]])
    monkeypatch.setattr(panel, "_turn", lambda *_: (pts, pts.mean(0), 180))
    assert panel.update(frame, .07, True, False) is None
    assert panel.turn_size is panel.turn_pose is None


def test_pending_never_starts_turn_from_old_pose(monkeypatch):
    panel = panel_for_turn()
    panel.turn_size = .08, 180
    panel.tracker.pending = .09, np.float32([25, 170])
    monkeypatch.setattr(panel, "_track", lambda *_: ((12, 40, 120, 190), None))
    assert panel.update(np.zeros(panel.shape, np.uint8), .11, True, False) is None


def test_size_filter_tracks_new_center_and_skips_fast_rotation():
    panel = AdaptivePanel((10, 10, 70, 190))
    old = np.float32([[10, 10], [70, 10], [70, 190], [10, 190]])
    panel.corners = old
    hit = (old - old.mean(0)) * 1.2 + old.mean(0) + 12
    shown = panel._steady(hit, .04)
    assert np.allclose(shown.mean(0), hit.mean(0))
    assert 180 < np.ptp(shown[:, 1]) < 216
    assert np.array_equal(panel._steady(hit[:, ::-1], .04), hit[:, ::-1])
    assert np.array_equal(panel._steady(hit, .3), hit)


def test_relit_pose_rejects_ambiguous_keys_and_keeps_deadline(monkeypatch):
    import src.adaptive_panel as ap
    panel = AdaptivePanel((10, 10, 70, 190))
    points = np.float32([[10, 10], [70, 10], [70, 190], [10, 190]])
    panel.corners = points
    panel.template = np.zeros((38, 26), np.uint8)
    frame = np.zeros((200, 250, 3), np.uint8)
    found = [(points, frame, None)]
    monkeypatch.setattr(ap, "_find", lambda *_: found)
    monkeypatch.setattr(ap, "_consistent", lambda *_: True)
    monkeypatch.setattr(ap, "_key_cluster", lambda *_: True)
    monkeypatch.setattr(ap, "_plain_rows", lambda *_: False)
    monkeypatch.setattr(panel, "_similarity", lambda *_: .55)
    assert panel._relit_pose(frame, .08) is points
    assert panel.confirmed_at is None
    assert panel._relit_pose(frame, .15) is None
    found.append(found[0])
    assert panel._relit_pose(frame, .04) is False
    panel.confirmed_at = 0.
    monkeypatch.setattr(pb.BacklitPanel, "update", lambda *_: None)
    monkeypatch.setattr(panel, "_edge", lambda *_: points)
    assert panel.update(frame, .04, True, False) is None
    assert panel.confirmed_at is panel.corners is None
