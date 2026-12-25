"""Phối hợp với SAM2 nhưng vẫn đo nắp và thân trên ảnh hiện tại."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult

BOX = (100, 50, 130, 290)


def scene(level=150, background=95, paint=False):
    frame = np.full((360, 480, 3), background, np.uint8)
    hsv = np.uint8([[[115, 180, 140], [105, 95, 155]]])
    cap, wall = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0]
    frame[50:140, 100:130] = cap
    frame[140:290, 100:130] = level
    if paint:
        frame[70:128, 130:182] = wall
    return frame


def test_dim_body_needs_aligned_hint_and_contrast():
    pen = CappedPen.create(scene()[50:290, 100:130], BOX)
    pen.update(scene(), 0, True, False)
    assert pen.update(scene(), .04, True, False)
    hsv = cv2.cvtColor(scene(94, 155), cv2.COLOR_BGR2HSV)
    args = np.array([115, 95]), np.array([0., 1.]), 90, 30
    for hint in (None, (1, 1, 400, 300), (300, 50, 330, 290)):
        pen.model_hint = hint
        assert pen._shaft(hsv, *args) is None
    pen.model_hint = BOX
    assert pen._shaft(hsv, *args)[1] > 1.65
    pen.conflict = object()
    assert pen._shaft(hsv, *args) is None


@pytest.mark.parametrize("veto", ["none", "face", "blocked", "stale", "score"])
def test_live_projection(veto):
    overlay = MotionOverlay(BOX, scene())
    mask = np.zeros((360, 480), bool)
    mask[50:290, 100:130] = True
    for i in range(5):
        frame = scene(paint=True) if i < 2 else scene(94, 155, True)
        if i == 4:
            frame[:] = 120
        frame[0, 0] = i
        overlay.observe(i, frame)
        score = 0 if i >= 2 and veto == "score" else 5
        result = TrackingResult(i, mask, BOX, score, 90)
        now = .05*i if i < 2 else .5+.05*i
        stamp = StampedResult(i, result, now-(.5 if i >= 2 and veto == "stale" else 0),
                              input_seq=i, input_frame=frame, bam_mat=i >= 2 and veto == "face")
        out = overlay.project(stamp, frame, blocked=i >= 2 and veto == "blocked", now=now)
        if i == 1 or (i == 3 and veto == "none"):
            assert out.bbox[3]-out.bbox[1] > 200
        if i == 4 or (i == 3 and veto != "none"):
            assert out.bbox == (0, 0, 0, 0)



@pytest.mark.parametrize("stripe", [True, False])
def test_faded_cap_and_second_pen_do_not_switch(stripe):
    pen = CappedPen.create(scene()[50:290, 100:130], BOX)
    pen.update(scene(), 0, True, False)
    assert pen.update(scene(), .04, True, False)
    both = scene()
    both[:, 310:340] = both[:, 100:130]
    both[50:140, 100:130] = cv2.cvtColor(
        np.uint8([[[105, 105, 140]]]), cv2.COLOR_HSV2BGR)[0, 0]
    if stripe:
        both[90:100, 100:130] = scene()[90:100, 100:130]
    pen.model_hint = (310, 50, 340, 290)
    for t in (.08, .12, .16, .20):
        assert pen.update(both, t, True, False) is None
        assert pen.conflict is not None
