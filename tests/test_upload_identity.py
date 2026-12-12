"""Vật thay thế có thể có score cao ngay cả khi nằm đúng vị trí cũ."""
from dataclasses import replace

import numpy as np

from src.live_pipeline import UploadIdentityGuard
from src.tracker_engine import TrackingResult


def test_upload_rejects_distractor_and_requires_consistent_return():
    mask = np.ones((48, 64), dtype=bool)
    target = np.full((48, 64, 3), 220, dtype=np.uint8)
    other = np.full_like(target, 20)
    box = (0, 0, 64, 48)
    guard = UploadIdentityGuard(target, mask, box)
    result = TrackingResult(1, mask, box, 5.0, 10)
    assert guard.filter(target, result)[0].mask.any()
    assert not guard.filter(target, replace(result, score=-0.1))[0].mask.any()
    for _ in range(4):
        hidden, _, reason = guard.filter(other, result)
        assert reason == "identity_mismatch"
        assert hidden.bbox == (0, 0, 0, 0)
        assert not hidden.mask.any()
    assert guard.filter(target, result)[2] == "confirm_return"
    assert guard.filter(other, result)[2] == "identity_mismatch"
    assert guard.filter(target, result)[2] == "confirm_return"
    assert guard.filter(target, result)[0].mask.any()
    assert result.mask.all()
