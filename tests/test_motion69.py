"""Khởi tạo bút từ ô có lề, không đổi tọa độ và không lấy bút khác."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


def sample():
    patch = np.full((234, 64, 3), 78, np.uint8)
    dark, light = cv2.cvtColor(np.uint8([[[114, 180, 103], [110, 155, 174]]]),
                                cv2.COLOR_HSV2BGR)[0]
    patch[24:56, 25:49] = dark
    patch[56:88, 25:49] = light
    patch[88:214, 25:49] = np.linspace(155, 225, 24, dtype=np.uint8)[None, :, None]
    return patch


@pytest.mark.parametrize("turn", range(4))
@pytest.mark.parametrize("margin", [12, 24])
def test_padded_selection(turn, margin):
    patch = np.rot90(sample()[24-margin:], turn)
    h, w = patch.shape[:2]
    box = (40, 60, 40+w, 60+h)
    pen = CappedPen.create(patch, box)
    assert pen and pen.scale_delta > 30
    assert 185 <= pen.length <= 216
    assert tuple(pen.origin.ravel()) == box
    frame = np.full((340, 340, 3), 78, np.uint8)
    frame[60:60+h, 40:40+w] = patch
    for i in range(4):
        hit = pen.update(frame, .04*i, True, False)
    assert hit
    mask = np.rot90(hit[1][60:60+h, 40:40+w], -turn)
    assert mask[margin+20, 36] and mask[margin+140, 36]


@pytest.mark.parametrize("case", ["other", "wall", "plain", "skin", "two_ends"])
def test_do_not_recalibrate_unverified_selection(case):
    patch = sample()
    if case == "other":
        patch[20:84, 1:14] = patch[24:88, 25:38]
    elif case == "wall":
        patch[88:] = 190
    elif case == "plain":
        patch[56:88] = patch[24:56]
    elif case == "skin":
        patch[88:] = (93, 133, 179)
    else:
        patch[148:212] = patch[24:88]
    assert CappedPen.create(patch) is None


def test_ballpoint_substitution_after_auto_fit():
    patch = sample()
    pen = CappedPen.create(patch, (50, 40, 114, 274))
    frame = np.full((320, 320, 3), 78, np.uint8)
    frame[40:274, 50:114] = patch
    for i in range(4):
        hit = pen.update(frame, .04*i, True, False)
    assert hit
    frame[190:254, 50:114] = patch[24:88]
    pen.model_hint = (75, 64, 99, 254)
    for i in range(8):
        assert pen.update(frame, .16+i*.04, True, False) is None


@pytest.mark.parametrize("case", ["shaded", "flat", "opposite", "skin", "clipped", "speck"])
def test_short_occlusion_requires_matching_shading(case):
    rays = np.array([[0., 1.], [0., -1.]])
    along = np.linspace(.56, 2.52, 24)
    samples = np.zeros((2, 24, 5, 3), dtype=np.uint8)
    samples[:, :, :, 2] = [140, 125, 105, 75, 141]
    samples[:, 6:13, :, 1] = 140
    valid = np.ones(samples.shape[:3], bool)
    if case == "flat":
        samples[:, 13:, :, 2] = 135
    elif case == "opposite":
        samples[:, 13:, :, 2] = [140, 75, 105, 125, 141]
    elif case == "skin":
        samples[:, 13:, :, 1] = 90
    elif case == "speck":
        samples[:, 18:23, :, 2] = 135
    elif case == "clipped":
        valid[:, 13:] = False
    hit = CappedPen._shaded_body(rays, rays[0], along, samples, valid, samples[..., 2].astype(float))
    if case == "speck":
        assert hit and hit[1] == along[17]
    else:
        assert (hit is not None) == (case == "shaded")


@pytest.mark.parametrize("gap", [True, False])
def test_blended_neck_needs_continuous_body(gap):
    pen = CappedPen.create(sample())
    assert pen.aligned_cap
    rays = np.array([[0., 1.]])
    along = np.linspace(.56, 2.52, 24)
    samples = np.zeros((1, 24, 5, 3), dtype=np.uint8)
    samples[..., 2] = 140
    samples[:, 6:, [0, 4], 2] = 77
    if gap:
        samples[:, 2:4, :, 1] = 100
    valid = np.ones(samples.shape[:3], bool)
    values = samples[..., 2].astype(float)
    mid = values[:, :, 1:4].mean(axis=2)
    hit = pen._scale_body(rays[0], None, rays, along, valid, samples, mid, values)
    assert (hit is None) == gap
