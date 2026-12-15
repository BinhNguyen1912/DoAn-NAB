"""Mất LCD, lùi xa và các trường hợp phải dừng nối ô."""

from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from src.panel_detail import PanelDetail
from src.panel_backlit import CalibratedPanel


def remote(small):
    frame = np.full((260, 260, 3), 64, np.uint8)
    panel = frame[70:190, 110:150]
    panel[:] = 216
    panel[12:33, 8:32] = 155
    panel[42:51, 15:25] = (90, 90, 210)
    for y in range(58, 107, 10):
        for x in (8, 20, 32):
            cv2.circle(panel, (x, y), 3, (125, 125, 125), -1)
    keys = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)[56:102, 5:35]
    tracker = SimpleNamespace(
        tail=(1, np.array([130, 116]), np.array([40, 0])),
        last=None,
        keys=keys,
        reference=cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)[5:35, 7:33],
        seed_width=85 if small else 42,
    )
    if not small:
        frame[65:132, 70:190] = (96, 142, 193)
    return frame, tracker


@pytest.mark.parametrize("small", [True, False])
def test_current_evidence_only(small):
    f, t = remote(small)
    detail = PanelDetail()
    before = f.copy()
    box, mask = detail.recover(f, 1.05, t, 1, (0, 0, 0))
    assert np.array_equal(f, before)
    assert box[0] == 110 and box[3] == 190
    assert mask.dtype == bool and mask[160, 130] and mask[110, 130] == small
    assert t.tail[0] == 1
    assert detail.recover(np.zeros_like(f), 1.08, t, 1, (0, 0, 0)) is None
    assert detail.recover(f, 1.45, t, 1, (0, 0, 0)) is None
    detail.last = (3.18, t.tail[1], 40)
    assert detail.recover(f, 3.21, t, 1, (0, 0, 0)) is None


@pytest.mark.parametrize(
    "case", ["orange", "cream", "plain", "two", "no_anchor", "rotated", "no_cover"]
)
def test_reject_lookalikes(case):
    f, t = remote(case != "no_cover")
    if case == "orange":
        f[112:121, 125:135] = (70, 170, 225)
    elif case == "cream":
        f[125:190, 110:150, 0] -= 30
    elif case == "plain":
        f[125:190, 110:150] = 215
    elif case == "two":
        f[:, 88:128] = f[:, 110:150].copy()
        f[:, 152:192] = f[:, 88:128]
        f[:, 128:152] = 64
        t.tail = (1, np.array([140, 116]), np.array([40, 0]))
    elif case == "no_anchor":
        t.tail = None
    elif case == "rotated":
        t.tail = (1, t.tail[1], np.array([0, 40]))
    else:
        f[65:132, 70:190] = 72
    assert PanelDetail().recover(f, 1.03, t, 1, (0, 0, 0)) is None


def test_split_requires_both_ends_and_hand():
    f, t = remote(False)
    f[70:190, 110:150] = 216
    f[82:103, 118:142] = 155
    f[112:164, 65:190] = (96, 142, 193)
    detail = PanelDetail()
    box, mask = detail.recover(f, 1.05, t, 1, (0, 0, 0))
    assert box == (110, 70, 150, 112)
    assert mask[91, 130] and not mask[125, 130]
    f[164:190, 110:150] = 64
    assert detail.recover(f, 1.07, t, 1, (0, 0, 0)) is None


def test_cream_tail_and_expired_split():
    f, t = remote(False)
    f[70:190, 110:150] = 216
    f[82:103, 118:142] = 155
    f[112:164, 65:190] = (96, 142, 193)
    detail = PanelDetail()
    f[164:190, 110:150] = (194, 203, 205)
    assert detail.recover(f, 1.02, t, 1, (0, 0, 0)) is None
    f[164:190, 110:150] = 216
    for now in (1.03, 1.12, 1.18):
        assert detail.recover(f, now, t, 1, (0, 0, 0)) is not None
    assert detail.recover(f, 1.24, t, 1, (0, 0, 0)) is None


def test_repeat_cannot_extend_detail():
    f, t = remote(True)
    t.update = lambda *args: None
    panel = CalibratedPanel(t, (0, 0, 0), 1)
    hit = panel.update(f, 1.05, True, False)
    assert hit is not None
    assert panel.update(f, 1.10, False, False) is hit
    assert panel.update(f, 1.18, False, False) is None
    assert panel.update(f, 1.19, True, False) is not None
    assert panel.update(f, 1.20, False, True) is None
    assert panel.update(f, 1.21, False, False) is None


def test_repeat_cannot_extend_split_deadline():
    f, t = remote(False)
    t.update = lambda *args: None
    f[70:190, 110:150] = 216
    f[82:103, 118:142] = 155
    f[112:164, 65:190] = (96, 142, 193)
    panel = CalibratedPanel(t, (0, 0, 0), 1)
    assert panel.update(f, 1.02, True, False)
    assert panel.update(f, 1.15, True, False)
    assert panel.update(f, 1.18, False, False)
    assert panel.update(f, 1.21, False, False) is None
