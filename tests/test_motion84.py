"""Bút hai đầu phải có bằng chứng ngoài mặt. Thời gian chờ chọn không tính FPS."""
import cv2
import numpy as np
import pytest

from src.ink_pair import InkPair, measure
from src.pen_ends import PenEnds
from src.tracker_engine import TrackingResult
from src.visualizer import Visualizer


def pen_frame(shaft=True):
    hsv = np.full((400, 480, 3), (0, 0, 172), np.uint8)
    if shaft:
        hsv[70:288, 201:206] = (115, 64, 100)
    hsv[60:115, 194:212] = (118, 131, 151)
    hsv[234:290, 194:212] = (115, 150, 156)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


@pytest.mark.parametrize('failure', ['both_inside', 'two', 'no_body', 'empty', 'none'])
def test_independent_pen(failure):
    f = pen_frame(failure != 'no_body')
    faces = ((146, 180, 150, 170),)
    if failure == 'both_inside':
        faces = ((140, 30, 156, 280),)
    if failure == 'two':
        f[:, 340:368] = f[:, 190:218]
    if failure == 'empty':
        f[:] = 132
    assert (measure(f, 118, 250, faces) is not None) == (failure == 'none')


def test_timely_visible_pair():
    ink = InkPair()
    pen = PenEnds(250, 118, 100, (180, 40, 220, 300))
    faces = ((146, 180, 150, 170),)
    f = pen_frame()
    assert ink.recover(pen, f, 1., True, faces) is None
    assert ink.recover(pen, f, 1.02, False, faces) is None
    box, mask = ink.recover(pen, np.roll(f, 1, 1), 1.06, True, faces)
    assert box[1] < 90 and box[3] > 250
    assert mask.any() and not mask[180:350, 146:296].any()
    assert ink.recover(pen, f, 1.07, False, ((120, 20, 151, 360),)) is None
    assert ink.recover(pen, f, 1.18, False, faces) is None
    assert ink.recover(pen, np.zeros_like(f), 1.19, True, faces) is None


def test_clock_excludes_selection(monkeypatch):
    viz = Visualizer()
    clock = [0.]
    monkeypatch.setattr('src.visualizer.time.monotonic', lambda: clock[0])
    result = TrackingResult(0, None, (0, 0, 0, 0), 0., 1.)
    frame = np.zeros((120, 160, 3), np.uint8)
    for start in (0., 18.423):
        for j in range(31):
            clock[0] = start+j/30
            viz.update(frame, result)
        viz.reset()
        clock[0] += 17.423
        stats = viz.phat_stats()
        assert stats['display_fps_mean'] == 30.
        assert stats['wall_s'] == (1. if start == 0 else 2.)
    assert stats['frames_rendered'] == 62


def test_flat_blue_strip_beside_face_rejected():
    frame = np.full((400, 480, 3), 172, np.uint8)
    frame[60:290, 194:212] = (155, 50, 50)
    assert measure(frame, 118, 250, ((40, 130, 120, 160),)) is None


@pytest.mark.parametrize("blocked_by_face", [False, True])
@pytest.mark.parametrize("both_inside", [False, True])
def test_face_geometry_even_without_face_flag(monkeypatch, blocked_by_face, both_inside):
    from src.motion_overlay import MotionOverlay
    from src.smooth_display import StampedResult

    frame = pen_frame()
    bbox = (188, 48, 218, 300)
    overlay = MotionOverlay(bbox, frame)
    assert overlay.ends is not None
    faces = ((142, 30, 155, 300),) if both_inside else ((142, 180, 155, 150),)
    monkeypatch.setattr(overlay.ends, "update", lambda *args, **kw: None)
    overlay.ends.reason = 'ends_missing'
    monkeypatch.setattr(overlay.edge, "check", lambda *args: None)
    monkeypatch.setattr(overlay.ends, "glare_box", lambda *args: None)
    monkeypatch.setattr(overlay.ends, "supported_box", lambda *args: None)
    for i in range(3):
        img = np.roll(frame, i, 1)
        overlay.observe(i, img)
        model = TrackingResult(i, np.zeros(img.shape[:2], bool), (0, 0, 0, 0), -1., 1.)
        stamp = StampedResult(i, model, i/30, input_seq=i, input_frame=img,
                              bam_mat=blocked_by_face, faces=faces, face_seq=i)
        shown = overlay.project(stamp, img, now=i/30)
    assert (shown.bbox[2] > 0) == (not both_inside)
    if not both_inside:
        assert overlay.reason == "ends_independent"
        assert not shown.mask[180:330, 142:297].any()
    assert overlay.project(stamp, img, now=.1, blocked=True).bbox == (0, 0, 0, 0)


def test_blue_cast_on_grey_background():
    hsv = cv2.cvtColor(pen_frame(), cv2.COLOR_BGR2HSV)
    hsv[..., 1] = np.minimum(hsv[..., 1], 36)
    assert measure(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), 118, 250) is None
