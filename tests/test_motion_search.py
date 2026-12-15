"""Tìm lại đúng vật, bỏ qua vật có cùng hình nhưng khác màu."""
import numpy as np

from src.motion_search import MotionSearch


def scene(*positions):
    frame = np.zeros((240, 400, 3), np.uint8)
    for x, color in positions:
        frame[40:160, x:x + 64] = color
        frame[40:66, x:x + 64] = 220
        frame[90:98, x:x + 64] = 150
    return frame


TARGET = (120, 30, 90)
OTHER = (30, 90, 120)


def test_search_requires_three_distinct_frames_and_keeps_reference():
    search = MotionSearch(scene((40, TARGET)), (40, 40, 104, 160))
    for i in range(6):
        assert search.update(scene((40, OTHER)), i, True) is None
    both = scene((40, OTHER), (280, TARGET))
    for i in (6, 6, 7):
        assert search.update(both, i, True) is None
    assert search.update(both, 8, True) == (280, 40, 344, 160)
    assert search.update(both, 9, True) is None


def test_search_ambiguous_or_interrupted():
    search = MotionSearch(scene((40, TARGET)), (40, 40, 104, 160))
    for i in range(4):
        assert search.update(scene((40, TARGET), (280, TARGET)), i, True) is None
    for i, missing in enumerate((True, True, False, True, True), 10):
        assert search.update(scene((40, TARGET)), i, missing) is None
