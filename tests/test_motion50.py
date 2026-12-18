"""Motion 50 — chỉ nối bằng phím hiện hữu, không sao chép ô cũ."""

import numpy as np
import pytest

from src.panel_visible import VisibleKeys
from test_motion46 import setup_remote


def fixture(x=160):
    wrapper, frame, _ = setup_remote()
    tracker = wrapper.tracker
    keys = VisibleKeys()
    sample = np.random.default_rng(50).integers(130, 204, (120, 40), dtype=np.uint8)
    frame[:] = 84
    keys.sample = 1., 80, 240, sample
    keys.last = 1., np.float32([x, 40])
    patch = sample.repeat(2, 0).repeat(2, 1)[:, :, None]
    frame[40:280, x:x+80] = patch[:, :min(80, 480-x)]
    return keys, tracker, frame


def test_hidden_lcd_does_not_expand_over_hand():
    keys, tracker, frame = fixture()
    frame[:162] = [110, 146, 183]
    box, mask = keys.update(frame, tracker, 1.05, True, False, None)
    assert box[1] >= 162 and box[3] <= 285
    assert mask[221, 193] and not mask[:162].any()
    assert tracker.anchor is None and keys.sample[0] == 1.
    assert keys.update(frame, tracker, 1.08, False, False, None) is not None
    assert keys.update(frame, tracker, 1.10, True, True, None) is None
    assert keys.sample is None


def test_right_edge_is_clipped():
    keys, tracker, frame = fixture(444)
    box, mask = keys.update(frame, tracker, 1.03, True, False, None)
    assert box[2] == frame.shape[1] and box[0] >= 440
    assert mask[100, 470] and not mask[:, :440].any()


def test_duplicate_flat_and_replacement_rejected():
    keys, tracker, frame = fixture()
    frame[40:280, 248:328] = frame[40:280, 160:240]
    assert keys.update(frame, tracker, 1.03, True, False, None) is None
    frame[:, 248:] = 84
    frame[224:280, 160:240] = 172
    assert keys.update(frame, tracker, 1.05, True, False, None) is None
    frame[:] = 172
    assert keys.update(frame, tracker, 1.06, True, False, None) is None


def test_gap_requires_two_new_frames_and_expires():
    keys, tracker, frame = fixture()
    assert keys.update(frame, tracker, 1.30, True, False, None) is None
    assert keys.update(frame, tracker, 1.31, False, False, None) is None
    assert keys.update(frame, tracker, 1.34, True, False, None) is not None
    assert keys.update(frame, tracker, 2., True, False, None) is None
    assert keys.sample is None


@pytest.mark.parametrize("field", ["pending", "return_pending"])
def test_other_candidate_invalidates_key_sample(field):
    keys, tracker, frame = fixture()
    setattr(tracker, field, (1.02, np.float32([315, 145])))
    assert keys.update(frame, tracker, 1.04, True, False, None) is None
    assert keys.sample is None


def test_no_partial_restart_after_loss():
    keys, tracker, frame = fixture()
    tracker.full_at = 0.
    assert tracker.needs_confirmation(1.3)
    assert keys.update(frame, tracker, 1.3, True, False, None) is None
    assert keys.update(frame, tracker, 1.34, True, False, None) is None
    assert keys.sample is None


def test_local_bridge_never_learns_or_survives_exit():
    keys, tracker, frame = fixture()
    assert keys.update(frame, tracker, 1.05, True, False, None)
    assert keys._bridge(frame, 1.10) is not None
    assert keys.bridge[0] == 1.05
    frame[:] = 190
    assert keys._bridge(frame, 1.15) is None
    assert keys.update(frame, tracker, 1.19, True, False, None) is None


def test_partial_body_requires_live_rows_and_near_edge():
    wrapper, frame, pts = setup_remote()
    t = wrapper.tracker
    pts[:, 1] += 60
    t.anchor = (1., pts, None, 0, 0)
    import cv2
    panel = cv2.resize(frame[40:280, 150:230], (40, 120))
    head = pts.copy()
    head[2:, 1] = 210
    assert t._clipped_body(frame, head, panel, 1.1) is not None
    assert t._clipped_body(frame, head, panel, 1.4) is None
    assert t._clipped_body(frame, head - [0, 55], panel, 1.1) is None
    panel[55:80] = 150
    assert t._clipped_body(frame, head, panel, 1.1) is None
