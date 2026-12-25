"""Bút bi phản sáng phải còn hai đầu đúng màu và thân nối."""
import cv2
import numpy as np
import pytest

from src.pen_ends import PenEnds


def scene():
    frame = np.full((360, 320, 3), 85, np.uint8)
    frame[40:320, 145:165] = 205
    frame[40:98, 145:165] = (230, 172, 163)
    frame[242:320, 145:165] = (165, 53, 34)
    pen = PenEnds(280, 116, 100, (135, 40, 175, 320))
    pen.cap_color = np.array([140., 160.])
    pen.anchor = np.array([[155., 70.], [155., 280.]])
    pen.strong_at = 1.
    return pen, frame


@pytest.mark.parametrize("rotate", [True, False])
def test_glare_on_one_end(rotate):
    pen, frame = scene()
    box = (135, 40, 175, 320)
    if rotate:
        frame = cv2.transpose(frame)
        pen.anchor = pen.anchor[:, ::-1]
        box = (40, 135, 320, 175)
    assert pen.glare_box(frame, box, 1.1) == box
    assert pen.strong_at == 1.
    assert pen.glare_box(frame, box, 4.) is None


@pytest.mark.parametrize("case", ["lamp", "other", "competing", "blocked", "flat"])
def test_no_false_pen(case):
    pen, frame = scene()
    if case == "lamp":
        frame[40:98, 145:165] = 255
    elif case == "other":
        frame[40:320, 145:165] = (202, 182, 40)
    elif case == "competing":
        frame[40:98, 135:142] = (165, 53, 34)
    elif case == "blocked":
        pen.update(frame, 1.05, True, True)
    else:
        frame[98:242, 145:165] = 85
    assert pen.glare_box(frame, (135, 40, 175, 320), 1.1) is None


def test_sam_switches_to_similar_pen_during_glare():
    pen, frame = scene()
    frame[:, 235:275] = frame[:, 135:175]
    pen.reason = "ends_ambiguous"
    assert pen.glare_box(frame, (235, 40, 275, 320), 1.1) is None
    frame[:, 235:275] = 85
    frame[:, 167:207] = frame[:, 135:175].copy()
    assert pen.glare_box(frame, (167, 40, 207, 320), 1.1) is None
    pen.reason = "ends_confirm"
    assert pen.glare_box(frame, (135, 40, 175, 320), 1.1) is None
