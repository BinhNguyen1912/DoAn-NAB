"""Bốn góc webcam phải theo tâm hiện tại và không che cảnh báo mất dấu."""
import numpy as np
import pytest

from src.box_smoother import BoxSmoother
from src.tracker_engine import TrackingResult
from src.visualizer import Visualizer


def test_pen_focus_damps_width_without_delaying_fast_pan():
    pen = BoxSmoother(tau_ms=95)
    raw, shown = [], []
    for cx, width in zip((110, 190, 280, 205, 120), (56, 32, 56, 32, 56)):
        box = cx-width//2, 100, cx+width//2, 320
        x, y, u, v = pen.pen_focus(box, (480, 640), 1/30)
        assert x+u == 2*cx and y+v == 420
        assert max(abs(x-box[0]), abs(u-box[2])) <= 8
        raw.append(width)
        shown.append(u-x)
    assert abs(np.diff(shown)).max() < abs(np.diff(raw)).max()


@pytest.mark.parametrize("box", [(0, 0, 0, 0), (0, 100, 20, 280), (560, 100, 640, 300),
                                 (80, 0, 105, 180), (55, 320, 85, 480)])
def test_edge_or_loss_resets_focus(box):
    pen = BoxSmoother()
    pen.pen_focus((60, 90, 120, 310), (480, 640), .03)
    assert pen.pen_focus(box, (480, 640), .03) == box
    assert pen.o_dang_ve is None
    new = (40, 80, 80, 300)
    assert pen.pen_focus(new, (480, 640), .03) == new


def test_rotation_and_long_pause_follow_current_size():
    pen = BoxSmoother()
    pen.pen_focus((125, 50, 150, 260), (480, 640), .03)
    horizontal = (70, 100, 280, 126)
    assert pen.pen_focus(horizontal, (480, 640), .03) == horizontal
    after_pause = (70, 100, 265, 145)
    assert pen.pen_focus(after_pause, (480, 640), .2) == after_pause


def test_motion_corners_stay_constant_but_ordinary_hud_keeps_heartbeat(monkeypatch):
    viz = Visualizer()
    frame = np.zeros((240, 320, 3), np.uint8)
    mask = np.zeros(frame.shape[:2], bool)
    mask[30:200, 105:145] = True
    result = TrackingResult(0, mask, (105, 30, 145, 200), 4., 100.)
    calls = []
    monkeypatch.setattr("src.visualizer.hud_style.ve_nhip_bam", lambda *args: calls.append(1))
    for _ in range(3):
        viz.consume(result)
        viz.render(frame, result, motion_confirmed=True)
        assert viz.o_da_ve
    assert not calls
    viz.render(frame, result)
    assert calls == [1]
    viz.render(frame, result, motion_confirmed=True, bam_mat=True)
    assert not viz.o_da_ve


def test_webcam_only_filters_verified_pen_before_render(tmp_path, write_video, monkeypatch):
    from dataclasses import replace
    from src.motion_overlay import MotionOverlay
    from src.prompt_selector import PromptSelector
    from src.smooth_display import run_smooth_display

    frame = np.full((120, 200, 3), 80, np.uint8)
    path = write_video(tmp_path / "pen.avi", np.stack([frame]*12), fps=30)
    mask = np.zeros(frame.shape[:2], bool)
    mask[10:110, 90:110] = True
    narrow, wide = (90, 10, 110, 110), (80, 10, 120, 110)
    source = TrackingResult(0, mask, narrow, 5., 10.)

    class Engine:
        def start(self, frame, bbox):
            return source

        def process(self, frame):
            return source

        def reset(self):
            pass

    rendered = []

    def project(self, stamp, frame, **kwargs):
        i = len(rendered)
        self.reason = "capped_off_face" if i == 2 else "capped_match"
        return replace(source, bbox=(narrow, wide, narrow, wide)[i])

    def render(frame, result, **kwargs):
        rendered.append(result)
        return Visualizer.render(viz, frame, result, **kwargs)

    viz = Visualizer()
    monkeypatch.setattr(MotionOverlay, "project", project)
    monkeypatch.setattr(viz, "render", render)
    # Giữ nhịp thử cố định ngay cả khi máy kiểm thử bận.
    apply_size = BoxSmoother.pen_focus
    monkeypatch.setattr(BoxSmoother, "pen_focus", lambda self, box, shape, dt: apply_size(self, box, shape, 1/30))
    run_smooth_display(str(path), Engine(), PromptSelector(frame_shape=frame.shape),
                       lambda img, mode: 27 if len(rendered) >= 4 else -1,
                       preselect_bbox=narrow, visualizer=viz, motion_box=True, max_frames=50)
    assert rendered[0].bbox == narrow
    assert wide[0] < rendered[1].bbox[0] < narrow[0]
    assert rendered[2].bbox == narrow and rendered[3].bbox == wide
    assert source.bbox == narrow and all(item.mask is mask for item in rendered)
