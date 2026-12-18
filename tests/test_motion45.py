"""Motion 45 — phím gốc, ảnh lặp, chuyển cảnh và từ chối vật mơ hồ."""

import numpy as np

from src.panel_keypad import Keypad


def fixture(monkeypatch):
    frame = np.full((300, 400, 3), 120, np.uint8)
    tracker = Keypad(frame[:120, :40], np.float32([20, 46]))
    monkeypatch.setattr(tracker, "_screen", lambda f: [])
    monkeypatch.setattr(tracker, "_remember", lambda *_: None)
    return frame, tracker


def candidate(x=100):
    return (
        np.float32([x, 112]),
        60.0,
        np.float32([[x - 30, 40], [x + 30, 40], [x + 30, 220], [x - 30, 220]]),
    )


def test_plain_image_and_skin_are_not_a_remote():
    for bgr in [(180, 180, 180), (65, 85, 126)]:
        image = np.full((240, 80, 3), bgr, np.uint8)
        image[88:102, 30:50] = (50, 65, 180)
        assert Keypad.create(image) is None


def test_fresh_confirmations_and_camera_move(monkeypatch):
    frame, tracker = fixture(monkeypatch)
    hits = [candidate()]
    monkeypatch.setattr(tracker, "_find", lambda *_: hits)
    assert tracker.update(frame, 0.0, True, False) is None
    assert tracker.update(frame, 0.02, False, False) is None
    assert tracker.update(frame, 0.04, True, False) is not None
    assert tracker.active
    assert tracker.update(frame, 0.16, False, False) is None
    hits[:] = [candidate(310)]
    assert tracker.update(frame, 0.5, True, False) is None
    assert tracker.update(frame, 0.55, True, False)[0, 0] == 280


def test_two_detectors_disagree_never_choose_one(monkeypatch):
    frame, tracker = fixture(monkeypatch)
    monkeypatch.setattr(tracker, "_find", lambda *_: [candidate()])
    monkeypatch.setattr(tracker, "_screen", lambda *_: [candidate(270)])
    for t in (0.0, 0.1, 0.2):
        assert tracker.update(frame, t, True, False) is None
    assert tracker.pending is None and not tracker.active


def test_same_key_counts_once_and_block_clears_pending(monkeypatch):
    frame, tracker = fixture(monkeypatch)
    monkeypatch.setattr(tracker, "_find", lambda *_: [candidate()])
    monkeypatch.setattr(tracker, "_screen", lambda *_: [candidate(102)])
    assert tracker.update(frame, 0.0, True, False) is None
    assert tracker.update(frame, 0.03, True, True) is None
    assert tracker.update(frame, 0.06, True, False) is None
    assert tracker.update(frame, 0.1, True, False) is not None
    assert tracker.update(frame, 0.12, False, True) is None
    assert tracker.update(frame, 0.14, False, False) is None


def test_flow_has_deadline_and_never_replaces_original(monkeypatch):
    frame, tracker = fixture(monkeypatch)
    hits = [candidate()]
    monkeypatch.setattr(tracker, "_find", lambda *_: hits)
    monkeypatch.setattr(tracker, "_flow", lambda *_: candidate()[2])
    tracker.update(frame, 0.0, True, False)
    tracker.update(frame, 0.04, True, False)
    hits.clear()
    assert tracker.update(frame, 0.21, True, False) is not None
    assert tracker.last[0] == 0.04
    assert tracker.update(frame, 0.35, True, False) is None


def test_flow_rejects_uniform_background_even_with_good_points(monkeypatch):
    import cv2

    frame, tracker = fixture(monkeypatch)
    tracker.previous = frame[:, :, 1].copy()
    tracker.flow_ref = np.zeros((42, 28), np.float32)
    tracker.points = np.float32([[x, y] for x in (80, 100, 120) for y in (110, 180)])
    tracker.flow_pts = candidate()[2]
    monkeypatch.setattr(
        cv2,
        "calcOpticalFlowPyrLK",
        lambda *_a, **_k: (tracker.points, np.ones((6, 1), np.uint8), None),
    )
    assert tracker._flow(frame, (0.0, *candidate())) is None
