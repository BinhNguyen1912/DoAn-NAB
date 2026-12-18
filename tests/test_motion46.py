"""Motion 46 — kiểm tra nhận lại sau khi vật rời ảnh và che một phần."""

import cv2
import numpy as np

from src.panel_backlit import CalibratedPanel
from src.panel_tracker import PanelTracker


def remote():
    patch = np.full((240, 80, 3), 220, np.uint8)
    patch[18:69, 12:68] = 110
    patch[80:96, 30:50] = (100, 105, 210)
    for y in range(85, 210, 18):
        for x in (16, 40, 64):
            if x != 40 or y > 100:
                cv2.circle(patch, (x, y), 6, (135, 135, 135), -1)
    return patch


def setup_remote():
    patch = remote()
    tracker = PanelTracker.create(patch)
    wrapper = CalibratedPanel(tracker, (0, 0, 0), 1.0)
    frame = np.full((320, 480, 3), 75, np.uint8)
    frame[40:280, 150:230] = patch
    corners = np.float32([[150, 40], [230, 40], [230, 280], [150, 280]])
    return wrapper, frame, corners


def test_reject_case_and_off_image_rows():
    panel, frame, corners = setup_remote()
    sample = cv2.resize(remote(), (40, 120), interpolation=cv2.INTER_AREA)
    t = panel.tracker
    assert t.check_return and t._whole_panel(sample)
    assert t._can_restart((0, corners, False, sample, False), False, frame)
    assert not t._can_restart((0, corners, False, sample, True), False, frame)
    assert not t._can_restart(
        (0, corners - [190, 0], False, sample, False), False, frame
    )
    sample[54:] = 220
    assert not t._whole_panel(sample)


def test_no_shortcut_through_shell_after_long_absence(monkeypatch):
    panel, frame, corners = setup_remote()
    panel.tracker.full_at = 0.1
    hit = (150, 40, 230, 130), np.ones(frame.shape[:2], bool)
    monkeypatch.setattr(panel, "_track", lambda *_: hit)
    assert panel.update(frame, 2.0, True, False) is None
    assert panel.update(frame, 2.04, False, False) is None


def test_restore_body_requires_live_rows_and_recent_anchor():
    panel, frame, corners = setup_remote()
    t = panel.tracker
    t.anchor = 1.0, corners, None, 0, 0
    head = corners.copy()
    head[2:, 1] = 150
    assert np.allclose(t._restore_body(frame, head, 1.04), corners)
    assert t._restore_body(frame, head, 1.25) is None
    frame[154:280, 150:230] = (85, 115, 152)
    assert t._restore_body(frame, head, 1.04) is None


def test_partial_before_timeout_cannot_confirm_first_full_frame():
    panel, frame, corners = setup_remote()
    t = panel.tracker
    t.full_at = 0.0
    t.last = t.pending = (1.15, corners.mean(axis=0))
    assert panel.update(frame, 1.25, True, False) is None
    assert panel.update(frame, 1.27, False, False) is None
    assert panel.update(frame, 1.30, True, False) is not None
    assert t.full_at == 1.30


def test_waiting_for_initial_confirmation_expires_even_without_anchor():
    panel, frame, _ = setup_remote()
    blank = np.full_like(frame, 100)
    assert panel.update(blank, 0.0, True, False) is None
    assert panel.update(blank, 1.25, True, False) is None
    assert panel.tracker.needs_confirmation(1.25)
    assert panel.update(frame, 1.30, True, False) is None
    assert panel.update(blank, 1.34, True, False) is None
    assert panel.update(frame, 1.38, True, False) is None
    assert panel.update(frame, 1.42, True, False) is not None


def test_face_block_discards_pending_confirmation():
    panel, frame, _ = setup_remote()
    panel.tracker.full_at = 0.0
    assert panel.update(frame, 2.0, True, False) is None
    assert panel.update(frame, 2.03, True, True) is None
    assert panel.update(frame, 2.06, True, False) is None
    assert panel.update(frame, 2.10, True, False) is not None


def test_continuous_partial_is_bounded_and_never_unlocks_after_gap():
    panel, frame, _ = setup_remote()
    t = panel.tracker
    t.full_at = 0.0
    t.continuous_at = 1.25
    assert not t.needs_confirmation(1.30)
    assert t.needs_confirmation(1.50)
    t.continuous_at = 2.59
    assert t.needs_confirmation(2.65)
    panel.update(frame, 2.66, True, True)
    assert t.continuous_at is None


def test_smooths_axes_around_current_center_without_lag():
    panel, frame, corners = setup_remote()
    t = panel.tracker
    t._steady_body(frame, corners, 0.0)
    moved = corners * 1.1 + 5
    pose = t._steady_body(frame, moved, 0.035)
    assert np.allclose(pose.mean(0), moved.mean(0))
    assert 240 < np.linalg.norm(pose[3] - pose[0]) < 264
    assert np.allclose(t._steady_body(frame, corners, 0.5), corners)


def test_overlong_contour_must_match_trimmed_keys():
    panel, frame, corners = setup_remote()
    t = panel.tracker
    t._steady_body(frame, corners, 0.0)
    stretched = corners.copy()
    stretched[2:, 1] += 110
    assert np.allclose(t._steady_body(frame, stretched, 0.04), corners)
    frame[:] = 128
    assert np.allclose(t._steady_body(frame, stretched, 0.08), stretched)


def test_tail_needs_lcd_and_cannot_extend_anchor():
    panel, frame, corners = setup_remote()
    tracker = panel.tracker
    tracker.anchor = 1., corners.copy(), None, 0, 0
    tail = corners.copy()
    tail[:2, 1] += 68
    assert np.allclose(tracker._restore_body(frame, tail, 1.2, tail=True), corners)
    assert tracker._restore_body(frame, tail, 1.26, tail=True) is None
    frame[40:110, 150:230] = 220
    assert tracker._restore_body(frame, tail, 1.2, tail=True) is None
    assert tracker.anchor[0] == 1.


def test_late_shell_cannot_restart_continuous_chain(monkeypatch):
    panel, frame, _ = setup_remote()
    panel.tracker.full_at = panel.tracker.continuous_at = 0.
    partial = (150, 40, 230, 130), np.ones(frame.shape[:2], bool)
    monkeypatch.setattr(panel, "_track", lambda *_: partial)
    panel.update(frame, 1.1, True, False)
    panel.update(frame, 1.16, True, False)
    assert panel.update(frame, 1.21, True, False) is None
    assert panel.tracker.continuous_at == 0.
