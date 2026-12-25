"""Chức năng: kiểm tra nắp nhỏ, ngược sáng và nhận lại sau khoảng vắng.
Input: bút hai tông, thân có biên, bút bi và nền giả lập.
Output: ô đo được hoặc từ chối khi thiếu bằng chứng.
Lưu ý: kiểm cả lượt ảnh lặp và thời điểm cổng an toàn chặn bút.
"""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.marker_return import recover


def scene(large=False):
    frame = np.full((320, 320, 3), 170, np.uint8)
    width = 24 if large else 10
    x = 150
    frame[70:70+width, x:x+width] = (95, 39, 18)
    frame[70+width:70+2*width, x:x+width] = (136, 74, 22)
    frame[70+2*width:70+6*width, x:x+width] = np.linspace(100, 70, width)[None, :, None]
    pen = CappedPen(222 if large else 240, (114, 155, 125), 106)
    pen.backlit = True
    pen.signature = (115, 110)
    pen.confirmed = 1.
    pen.pose = 21., np.array([0., 1.]), np.array([155., 80.])
    pen.model_hint = None if large else (130, 60, 225, 300)
    return pen, frame


@pytest.mark.parametrize("turn", [False, True])
def test_small_cap_needs_white_body_and_keeps_pose(turn):
    pen, frame = scene()
    if turn:
        frame = np.rot90(frame).copy()
        pen.pose = 21., np.array([1., 0.]), np.array([80., 164.])
        pen.model_hint = (60, 130, 300, 225)
    box, mask = pen.update(frame, 1.1, True, False)
    assert pen.rescue and pen.rescue.hit
    assert mask[164, 118] if turn else mask[118, 155]
    assert max(box[2]-box[0], box[3]-box[1]) < 70
    assert pen.confirmed == 1.
    assert pen.update(frame, 1.2, False, False) is None
    assert pen.update(np.full_like(frame, 170), 1.21, True, False) is None


def test_partial_cap_only_with_recent_direction_and_real_body():
    pen, frame = scene()
    frame[70:77] = 170
    assert pen.update(frame, 1.1, True, False)
    assert pen.rescue and pen.rescue.hit
    frame[90:] = 170
    assert pen.update(frame, 1.13, True, False) is None
    pen, frame = scene()
    frame[70:77] = 170
    assert pen.update(frame, 4., True, False) is None


def test_no_shortcut_after_veto_or_duplicate():
    pen, frame = scene()
    assert pen.update(frame, 1.04, True, True) is None
    assert pen.update(frame, 1.07, True, False) is None
    assert pen.update(frame, 1.10, False, False) is None
    assert pen.rescue.time == 1.07
    assert pen.update(np.roll(frame, 2, axis=1), 1.13, True, False)
    assert pen.update(frame, 1.14, False, True) is None
    assert pen.rescue is None


def measure(pen, frame, now):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv, (99, 75, 50), (129, 255, 255))
    contours = cv2.findContours(blue, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    return recover(pen, now, hsv, contours, backlit=True)


def test_large_cap_without_model_requires_two_current_observations():
    pen, frame = scene(True)
    pen.rescue = measure(pen, frame, 5.)
    assert pen.rescue and pen.rescue.hit is None
    assert measure(pen, frame, 5.).hit is None
    assert measure(pen, frame, 5.2).hit is None
    assert measure(pen, np.roll(frame, 90, axis=1), 5.04).hit is None
    assert measure(pen, np.roll(frame, 3, axis=1), 5.04).hit
    assert pen.confirmed == 1.


@pytest.mark.parametrize("case", ["no_hint", "wrong_hint", "tail", "other", "wall", "flat",
                                  "conflict", "other_tip", "no_pose", "no_signature"])
def test_reject_distractors_and_weak_evidence(case):
    pen, frame = scene()
    if case == "no_hint":
        pen.model_hint = None
    elif case == "wrong_hint":
        pen.model_hint = (0, 0, 10, 10)
    elif case == "tail":
        frame[120:136, 151:159] = (112, 60, 10)
    elif case == "other":
        frame[110:143, 95:105] = (112, 60, 10)
    elif case == "wall":
        frame[90:] = 170
    elif case == "flat":
        frame[70:90, 150:160] = (95, 39, 18)
    elif case == "conflict":
        pen.conflict = pen.pose[2], 21., [np.array([80., 55.])]
    elif case == "other_tip":
        pen.other_tip_at = 1.05
    elif case == "no_pose":
        pen.pose = None
    else:
        pen.signature = None
    assert measure(pen, frame, 1.1) is None


@pytest.mark.parametrize("shade", [62, 85])
@pytest.mark.parametrize("guided", [True, False])
def test_detached_cap_on_single_background_edge(shade, guided):
    pen, frame = scene(True)
    pen.value = 127
    if guided:
        pen.model_hint = (140, 62, 194, 219)
    frame[118:] = 170
    frame[118:, :162] = shade
    for i in range(3):
        frame[0, 0] = i
        assert pen.update(frame, 90.+.05*i, True, False) is None
        assert pen.rescue is None


def test_real_shaft_reappears_without_hint():
    pen, frame = scene(True)
    assert pen.update(frame, 90., True, False) is None
    assert pen.update(np.roll(frame, 1, axis=1), 90.05, True, False)


def test_faint_second_end_is_a_veto_not_a_candidate(monkeypatch):
    pen, frame = scene(True)
    frame[213:233, 158:165] = (112, 60, 10)
    calls = []

    def capture(center, axis, size, width, blobs):
        calls.append([area for _, area in blobs])
        return True

    monkeypatch.setattr("src.capped_pen.paired_ends", capture)
    pen._locate(frame, 5.)
    assert len(calls) == 1
    assert min(calls[0]) < .003*pen.length**2 < max(calls[0])


def test_faint_aligned_end_blocks_real_reacquisition():
    pen, frame = scene(True)
    frame[213:233, 158:166] = (112, 60, 10)
    assert pen.update(frame, 5., True, False) is None
    assert pen.other_tip_at == 5.
    assert pen.update(np.roll(frame, 1, axis=1), 5.04, True, False) is None
    assert pen.rescue is None


def test_motion_blur_cannot_halve_cap_in_two_images():
    pen, frame = scene()
    pen.pose = 45., np.array([0., 1.]), np.array([155., 80.])
    assert measure(pen, frame, 1.10) is None
    assert measure(pen, frame, 1.14) is None
    pen.rescue = measure(pen, frame, 1.21)
    assert pen.rescue and pen.rescue.hit is None
    assert measure(pen, frame, 1.25).hit
