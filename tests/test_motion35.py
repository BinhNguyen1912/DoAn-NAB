"""Kiểm tra phục hồi trong vùng tối, không dùng lại vật khác."""

from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from src.panel_backlit import _DimPanel, _lower_keys


def pattern():
    keys = np.full((46, 30), 130, np.uint8)
    for y in (4, 14, 24, 34, 42):
        for x in (4, 15, 25):
            cv2.circle(keys, (x, y), 3, 85, -1)
    return keys


@pytest.mark.parametrize(
    "case", ["hand", "orange", "two", "cream", "flat", "uncovered", "far"]
)
def test_keyboard_in_shadow(case):
    patch = np.full((240, 240, 3), 40, np.uint8)
    keys = pattern()
    patch[70:120, 80:160] = (73, 98, 120)
    patch[120:155, 105:136] = cv2.resize(keys[-34:], (31, 35))[:, :, None]
    if case == "orange":
        patch[92:101, 115:125] = (52, 150, 183)
    if case == "two":
        patch[120:155, 73:104] = patch[120:155, 105:136]
    if case == "cream":
        patch[120:155, 105:136, 0] -= 32
    if case == "flat":
        patch[120:155, 105:136] = 120
    if case == "uncovered":
        patch[70:120, 80:160] = 90
    key = np.array([65 if case == "far" else 120, 96])
    hit = _lower_keys(patch, key, 40, keys)
    assert (hit is not None) == (case == "hand")


def test_dim_requires_anchor_and_expires(monkeypatch):
    panel = _DimPanel()
    t = SimpleNamespace(
        tail=(1, np.array([120, 96]), np.array([40, 0])), keys=pattern()
    )
    f = np.full((240, 240, 3), 90, np.uint8)
    assert panel.recover(f, 1, t) is None
    panel.observe((100, 50, 140, 170), 1, 1, t)
    pts = np.float32([[100, 120], [140, 120], [140, 160], [100, 160]])
    monkeypatch.setattr(
        "src.panel_backlit._lower_keys", lambda patch, center, *args: (pts, center, 40)
    )
    assert panel.recover(f, 1.23, t) is None
    assert panel.recover(f, 1.30, t) is not None
    assert panel.recover(f, 1.90, t) is None
    panel.last = (6.48, np.array([120, 96]), 40)
    assert panel.recover(f, 6.51, t) is None


def test_partial_keyboard_cut_at_border_is_not_reconstructed(monkeypatch):
    panel = _DimPanel()
    panel.anchor = 1, np.array([218, 96]), 60
    t = SimpleNamespace(keys=pattern())
    f = np.full((240, 240, 3), 90, np.uint8)

    def unexpected(*args):
        pytest.fail("Không tìm phím dưới khi cạnh vỏ ra ngoài ảnh")

    monkeypatch.setattr("src.panel_backlit._lower_keys", unexpected)
    assert panel.recover(f, 1.04, t) is None


def test_vertical_edges_do_not_replace_rows():
    patch = np.full((240, 240, 3), 40, np.uint8)
    keys = np.tile(np.array([88, 145, 150, 130, 98] * 6, np.uint8), (46, 1))
    patch[70:120, 80:160] = (73, 98, 120)
    patch[120:155, 105:136] = cv2.resize(keys[-34:], (31, 35))[:, :, None]
    assert _lower_keys(patch, np.array([120, 96]), 40, keys) is None
