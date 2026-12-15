"""Kiểm riêng hình học ô, mất LCD và đồng hồ video của upload."""

from dataclasses import replace

import cv2
import numpy as np

from src import panel_tracker
from src.live_pipeline import UploadMotion
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult


BOX = (20, 40, 100, 280)


def scene():
    frame = np.full((400, 640, 3), 70, np.uint8)
    remote = frame[40:280, 20:100]
    remote[:] = 228
    remote[18:69, 12:68] = 100
    remote[80:96, 30:50] = (115, 120, 218)
    for y in range(88, 210, 17):
        for x in (16, 40, 64):
            if y != 88 or x != 40:
                cv2.circle(remote, (x, y), 7, (155, 155, 155), -1)
    return frame


def test_partial_screen_cannot_become_a_face_sized_box(monkeypatch):
    img = scene()
    p = panel_tracker.PanelTracker.create(img[40:280, 20:100])
    blank = np.zeros_like(img)
    corners = np.float32([[120, 90], [350, 90], [350, 410], [120, 410]])
    patch = cv2.resize(img[40:280, 20:100], (40, 120))
    monkeypatch.setattr(
        panel_tracker, "locate_screen", lambda *args: (1, corners, False, patch, True)
    )
    for i in range(5):
        assert p.update(blank, i / 30, True, False) is None
    assert p.pending is None


def test_visible_keys_require_recent_anchor_and_current_texture():
    img = scene()
    p = panel_tracker.PanelTracker.create(img[40:280, 20:100])
    p.tail = 0, np.float32([60, 128]), np.float32([80, 0])
    img[:116] = 70
    hit = p._visible_keys(img, 0.05)
    assert hit is not None and hit[:, 1].min() >= 108
    assert p._visible_keys(np.zeros_like(img), 0.1) is None
    assert p._visible_keys(img, 1.0) is None
    assert p.update(img, 1.1, True, True) is None
    assert p.tail is p.key_patch is None


def test_upload_matches_camera_without_borrowing_a_distractor():
    img = scene()
    upload = UploadMotion(img, BOX, 25)
    motion = MotionOverlay(BOX, img)
    mask = np.zeros(img.shape[:2], bool)
    mask[40:280, 390:470] = True
    wrong = TrackingResult(0, mask, (390, 40, 470, 280), 5, 90)
    for i in range(5):
        frame = img.copy()
        frame[0, 0] = i
        if i == 4:
            frame[:] = 80
        motion.observe(i, frame)
        result = replace(wrong, frame_idx=i)
        stamp = StampedResult(i, result, i / 25, input_seq=i, input_frame=frame)
        actual = upload.project(frame, result, i)
        assert actual.bbox == motion.project(stamp, frame, now=i / 25).bbox
        if i in (1, 2, 3):
            assert actual.bbox[2] < 150 and actual.mask.any()
        if i == 4:
            assert not actual.mask.any()
    assert upload.overlay.rates.samples[-1][0] == 4 / 25
    assert wrong.mask.sum() == 80 * 240


def test_tail_rejects_other_key_and_expires_even_with_matching_frames():
    img = scene()
    p = panel_tracker.PanelTracker.create(img[40:280, 20:100])
    p.tail = 0, np.float32([60, 128]), np.float32([80, 0])
    img[:116] = 70
    assert p._visible_keys(img, 0.05) is not None
    orange = img.copy()
    orange[120:136, 50:70] = (65, 160, 215)
    assert p._visible_keys(orange, 0.10) is None
    blank = img.copy()
    blank[195:280, 20:100] = 228
    assert p._visible_keys(blank, 0.15) is None
    single = img.copy()
    single[140:280, 20:45] = single[140:280, 75:100] = 228
    assert p._visible_keys(single, 0.20) is None
    for i in range(1, 6):
        assert p._visible_keys(img, i / 2) is not None
    assert p._visible_keys(img, 2.7) is None


def test_motion_cannot_restore_a_different_key_layout():
    for single_column in (True, False):
        frame = scene()
        p = panel_tracker.PanelTracker.create(frame[40:280, 20:100])
        for i in range(3):
            hit = p.update(frame, i / 10, True, False)
        assert hit is not None
        frame[:116] = 70
        if single_column:
            frame[140:280, 20:45] = frame[140:280, 75:100] = 228
        else:
            frame[195:280, 20:100] = 228
        for i in range(3, 15):
            assert p.update(frame, i / 10, True, False) is None
