"""Kiểm tra điều khiển tối, chọn lệch, mất dấu và vật thay thế."""

import cv2
import numpy as np
import pytest

from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult
from src.panel_backlit import BacklitPanel


def target_frame(x=100, y=80):
    frame = np.full((400, 600, 3), 65, np.uint8)
    p = np.full((240, 80, 3), 150, np.uint8)
    p[18:68, 12:68] = 60
    p[80:100, 30:50] = (85, 80, 165)
    for j in range(90, 211, 19):
        for i in (16, 40, 64):
            if i != 40 or j != 90:
                cv2.circle(p, (i, j), 7, (91, 91, 91), -1)
    frame[y : min(400, y + 240), x : x + 80] = p[: 400 - y]
    return frame


BOX = (106, 80, 186, 320)


def ready():
    f = target_frame()
    tr = BacklitPanel.create(f[80:320, 106:186], BOX)
    assert tr.update(f, 0, True, False) is None
    assert tr.update(f, 0.02, False, False) is None
    assert tr.template is None
    assert tr.update(target_frame(102), 0.05, True, False) is not None
    return tr


def test_repeat_cannot_extend_confirmation_or_draw_over_blank():
    tr = ready()
    assert tr.update(target_frame(102), 0.10, False, False) is not None
    assert tr.update(target_frame(102), 0.19, False, False) is None
    assert tr.update(np.full_like(target_frame(), 150), 0.21, True, False) is None
    assert tr.update(target_frame(), 0.3, True, False) is None
    assert tr.update(target_frame(102), 0.35, True, False) is not None


@pytest.mark.parametrize(
    "case",
    [
        "orange",
        "blank",
        "covered",
        "skin",
        "two",
        "edge_lid",
        "middle_only",
        "short_rows",
        "edge_head",
    ],
)
def test_backlit_rejects_substitution(case):
    tr = ready()
    f = target_frame()
    if case == "orange":
        f[160:180, 130:150] = (65, 160, 215)
    if case == "blank":
        f[190:320, 100:180] = 150
    if case == "covered":
        f[95:150, 100:180] = 150
    if case == "skin":
        f[:] = (96, 135, 180)
    if case == "two":
        f[:, 300:] = target_frame(340)[:, 300:]
    if case == "middle_only":
        f[180:320, 155:180] = 150
        f[180:320, 100:125] = 150
    if case == "short_rows":
        f[247:320, 100:180] = 150
    if case == "edge_head":
        f = target_frame(100, 280)
        f[383:, 100:180] = 150
    if case == "edge_lid":
        f = target_frame(100, 220)
        f[330:, 100:180] = 150
    for i in range(8):
        f[0, 0] = i
        assert tr.update(f, 0.1 + 0.04 * i, True, False) is None


def test_bottom_reentry_and_face_block():
    tr = ready()
    assert tr.update(target_frame(), 0.1, True, True) is None
    assert tr.update(target_frame(), 0.11, False, False) is None
    assert tr.update(target_frame(140, 260), 0.5, True, False) is None
    pts = tr.update(target_frame(142, 260), 0.55, True, False)
    assert pts is not None and pts[:, 1].max() > 400


def test_no_initial_learning_outside_selection_or_late():
    tr = BacklitPanel.create(target_frame()[80:320, 106:186], BOX)
    for i in range(6):
        assert tr.update(target_frame(300 + i), 0.05 * i, True, False) is None
    for i in range(3):
        assert tr.update(target_frame(100 + i), 0.5 + 0.05 * i, True, False) is None
    assert tr.template is None


def test_overlay_preserves_model_and_respects_veto():
    overlay = MotionOverlay(BOX, target_frame())
    assert overlay.backlit is not None
    mask = np.zeros((400, 600), bool)
    result = TrackingResult(0, mask, (0, 0, 0, 0), -1, 90)

    def render(i, blocked=False, stale=False):
        f = target_frame(100 + i * 2)
        overlay.observe(i, f)
        stamp = StampedResult(
            i, result, 0, input_seq=i - 40 if stale else i, input_frame=f
        )
        return overlay.project(stamp, f, blocked, now=i * 0.05)

    assert render(1).mask is None
    assert render(2).mask[172, 140]
    assert overlay.reason == "backlit_panel"
    assert not result.mask.any() and result.bbox == (0, 0, 0, 0)
    assert render(3, blocked=True).mask is None
    assert render(4).mask is None
    assert render(5, stale=True).mask is None


def test_confirmed_panel_overrides_high_score_wrong_object(monkeypatch):
    overlay = MotionOverlay(BOX, target_frame())
    wrong = np.zeros((400, 600), bool)
    wrong[80:320, 380:460] = True
    result = TrackingResult(0, wrong, (380, 80, 460, 320), 20, 90)
    monkeypatch.setattr(overlay, "_project", lambda *args: result)

    def project(i, frame, blocked=False):
        overlay.observe(i, frame)
        stamp = StampedResult(i, result, 0, input_seq=i, input_frame=frame)
        return overlay.project(stamp, frame, blocked=blocked, now=i * 0.05)

    project(1, target_frame())
    frame = target_frame(102)
    frame[80:320, 380:460] = (154, 189, 209)
    actual = project(2, frame)
    assert actual.mask[170, 140] and not actual.mask[170, 420]
    assert overlay.reason == "backlit_panel"
    frame[80:320, 102:182] = 65
    assert project(3, frame).mask is None
    assert project(4, frame.copy()).mask is None
    assert not overlay.views and result.mask[170, 420]
    assert project(5, target_frame(), True).mask is None


def test_visible_head_requires_real_keys_and_current_evidence():
    tr = ready()
    f = target_frame()
    f[190:320, 80:260] = (80, 119, 169)
    head = tr.update(f, 0.10, True, False)
    assert head is not None and head[:, 1].max() < 210
    blank = np.full_like(f, 120)
    assert tr.update(blank, 0.12, True, False) is None
    assert tr.update(f, 2.3, True, False) is None


def test_backlit_each_half_needs_fresh_evidence():
    tr = ready()
    f = target_frame()
    f[190:320, 80:260] = (80, 119, 169)
    assert tr.update(f, 0.1, True, False) is not None
    f = target_frame()
    f[80:190, 75:240] = (80, 119, 169)
    tail = tr.update(f, 0.14, True, False)
    assert tail is not None and tail[:, 1].min() > 170
    assert tr.update(f, 0.3, False, False) is None
    assert tr.update(f, 2.2, True, False) is None


@pytest.mark.parametrize("orange", [False, True])
def test_tail_rejects_orange_or_gap(orange):
    tr = ready()
    f = target_frame()
    f[190:320, 80:260] = (80, 119, 169)
    assert tr.update(f, 0.1, True, False) is not None
    f = target_frame()
    if orange:
        f[80:160, 75:240] = (80, 119, 169)
        f[160:180, 130:150] = (65, 160, 215)
    else:
        assert tr.update(np.full_like(f, 65), 0.15, True, False) is None
        f[80:190, 75:240] = (80, 119, 169)
    for i in range(9):
        f[0, 0] = i
        assert tr.update(f, (0.15 if orange else 1.0) + i * 0.08, True, False) is None


def test_initial_selection_survives_object_swap(monkeypatch):
    overlay = MotionOverlay(BOX, target_frame())
    initial = overlay.backlit.initial
    assert initial is not None
    wrong = target_frame()
    wrong[182:320, 100:180] = 150
    for x in (119, 158):
        for y in (190, 220, 246, 278):
            cv2.circle(wrong, (x, y), 8, (80, 80, 80), -1)
    mask = np.zeros((400, 600), bool)
    mask[80:320, 100:180] = True
    result = TrackingResult(0, mask, BOX, 20, 90)
    monkeypatch.setattr(overlay, "_project", lambda *args: result)
    for i, frame in enumerate((wrong, wrong.copy(), target_frame(), target_frame(102))):
        frame[0, 0] = i
        overlay.observe(i, frame)
        stamp = StampedResult(i, result, 0, input_seq=i, input_frame=frame)
        shown = overlay.project(stamp, frame, now=i * 0.05)
        assert (shown.mask is not None) == (i == 3)
        assert overlay.backlit.initial is initial


def test_hand_transition_requires_two_tail_matches_after_gap():
    tr = ready()
    f = target_frame()
    f[190:320, 80:260] = (80, 119, 169)
    assert tr.update(f, 0.1, True, False) is not None
    for i in range(1, 6):
        hand = np.full_like(f, (80, 119, 169))
        hand[0, 0] = i
        assert tr.update(hand, 0.1 + i * 0.05, True, False) is None
    f = target_frame()
    f[80:190, 75:240] = (80, 119, 169)
    assert tr.update(f, 0.4, True, False) is None
    assert tr.update(f, 0.41, False, False) is None
    f[0, 0] = 2
    assert tr.update(f, 0.45, True, False) is not None


@pytest.mark.parametrize("late", [False, True])
def test_new_rows_need_nearby_pair_before_deadline(late):
    tr = ready()
    f = target_frame()
    f[190:320, 80:260] = (80, 119, 169)
    assert tr.update(f, 0.1, True, False) is not None
    for i in range(1, 14 if late else 6):
        hand = np.full_like(f, (80, 119, 169))
        hand[0, 0] = i
        assert tr.update(hand, 0.1 + i * 0.05, True, False) is None
    for j, x in enumerate((100, 102) if late else (53, 156)):
        f = target_frame(x)
        f[80:190, 20:260] = (80, 119, 169)
        assert tr.update(f, (0.85 if late else 0.4) + 0.05 * j, True, False) is None
