"""Chỉ phục hồi bằng chứng nắp và thân đo trên ảnh mới."""
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.marker_measure import measure_marker
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult


def scene():
    image = np.full((360, 440, 3), 53, np.uint8)
    image[60:130, 190:220] = (200, 65, 25)
    image[130:260, 190:220] = 226
    return image


BOX = (190, 60, 220, 260)


@pytest.mark.parametrize("rotation", range(4))
def test_remeasure_current_marker(rotation):
    f = np.rot90(scene(), rotation).copy()
    pen = CappedPen(200, (113, 200, 200), 226)
    box, mask = measure_marker(f, (110, 100, 285, 290), pen)
    assert mask.dtype == bool and mask.shape == f.shape[:2]
    assert mask[f[:, :, 0] == 200].mean() > .95
    assert mask[f[:, :, 0] == 226].mean() > .82
    assert max(box[2]-box[0], box[3]-box[1]) >= 180


@pytest.mark.parametrize("case", ["blue_only", "white_only", "other_pen", "flat", "conflict", "wrong"])
def test_reject_unverified_marker(case):
    f = scene()
    pen = CappedPen(200, (113, 200, 200), 226)
    if case == "blue_only":
        f[130:] = 55
    if case == "white_only":
        f[:130] = 55
    if case == "other_pen":
        f[:, 235:265] = f[:, 190:220]
    if case == "flat":
        f[130:] = 227
    if case == "conflict":
        pen.conflict = True
    if case == "wrong":
        f[60:130, 190:220] = (12, 120, 35)
    assert measure_marker(f, BOX, pen) is None


def test_current_evidence_required_even_after_success(monkeypatch):
    f = scene()
    m = MotionOverlay(BOX, f)
    m.capped = CappedPen(200, (113, 200, 200), 226)
    m.ends = None
    m.capped.confirmed = .9
    monkeypatch.setattr(m.capped, "update", lambda *args: None)
    result = TrackingResult(0, f[:, :, 0] > 100, BOX, 5., 90)
    stamp = StampedResult(1, result, .9, input_seq=1, input_frame=f)
    m.observe(1, f)
    assert m.project(stamp, f, now=1.).bbox[2] > 0
    blank = np.zeros_like(f)
    m.observe(2, blank)
    assert m.project(stamp, blank, now=1.03).bbox == (0, 0, 0, 0)
    m.observe(3, f)
    assert m.project(stamp, f, now=1.06, blocked=True).bbox == (0, 0, 0, 0)


def test_disjoint_marker_is_not_the_current_model_target():
    f = np.roll(scene(), 100, axis=1)
    pen = CappedPen(200, (113, 200, 200), 226)
    assert measure_marker(f, BOX, pen) is None


def test_isolated_white_patch_is_not_tail():
    f = scene()
    f[205:250] = 53
    pen = CappedPen(200, (113, 200, 200), 226)
    found = measure_marker(f, BOX, pen)
    assert found is None or found[0][3] < 250
