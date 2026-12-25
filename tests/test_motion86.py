"""Bút bi xanh trước nền ám xanh và bút trắng có nắp xanh."""
import cv2
import numpy as np
import pytest

from src.ink_pair import measure


def scene():
    hsv = np.full((420, 520, 3), (0, 0, 135), np.uint8)
    # Nền ám xanh nối liền hai đầu ở ngưỡng màu thấp.
    hsv[55:309, 145:205] = (114, 37, 142)
    hsv[60:305, 172:177] = (116, 49, 85)
    hsv[60:134, 165:185] = (118, 147, 150)
    hsv[245:305, 165:185] = (118, 136, 165)
    return hsv


@pytest.mark.parametrize("case", ["pen", "two", "face", "missing", "no_ink", "tinted"])
def test_separate_tips_from_tinted_background(case):
    f = scene()
    faces = ((115, 160, 134, 170),)
    if case == "face":
        faces = ((120, 28, 140, 300),)
    if case == "two":
        f[:, 325:385] = f[:, 145:205]
    if case == "missing":
        f[240:310, 145:205] = (0, 0, 145)
    if case == "tinted":
        f[134:245, 145:205] = (114, 37, 142)
    if case == "no_ink":
        f[134:245, 145:205] = (0, 0, 195)
    found = measure(cv2.cvtColor(f, cv2.COLOR_HSV2BGR), 117, 267, faces)
    assert (found is not None) == (case == "pen")


def test_white_marker_does_not_pair_with_top_shadow():
    f = np.full((480, 640, 3), (0, 0, 155), np.uint8)
    f[:38, 232:258] = (116, 40, 142)
    f[38:114, 234:243] = (116, 34, 121)
    f[114:212, 215:261] = (115, 177, 150)
    f[212:380, 219:258] = (0, 10, 235)
    assert measure(cv2.cvtColor(f, cv2.COLOR_HSV2BGR), 117, 267) is None
