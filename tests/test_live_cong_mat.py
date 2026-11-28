"""Cổng MẶT trên **đường web** (`src/live_tracking.LiveTrackingSession`, 28-11-2026).

Vì sao có file này: `src/face_guard.CongMat` mới chỉ được nối vào đường CLI (`--smooth`). Đường web
(`tools/live_worker.py` → API → UI) mới là đường chiếu trong buổi demo, và nó KHÔNG có cửa sổ đen nào
để phát hiện "cổng đặt sai nhịp": sai nhịp thì cổng im lặng (chấm 3,5 lần/frame ⇒ tốn 3,5 × 28,9 ms mà
không thêm thông tin) hoặc bắn sai (ẩn mask của vật đang bám đúng).

Bốn bất biến được khoá ở đây:
  1. cổng trả `True` ⇒ `_annotate` **không vẽ** mask/ô của vùng đó (pixel kiểm được, không cần model);
  2. cổng trả `False` ⇒ vẽ y như cũ (không được "ẩn cho an toàn");
  3. cổng chỉ được chấm **một lần cho mỗi bước VOS**, không phải mỗi frame phát;
  4. `bam_mat`/`bam_mat_n` phải có trong `status.json` — thiếu thì một phiên ẩn 40 % số frame TRÔNG
     Y HỆT phiên không ẩn (bẫy "trường số liệu mới chết trong adapter", 24-11).
"""
import json

import numpy as np
import pytest

from src.live_tracking import (
    BBOX_NAME,
    LiveTrackConfig,
    LiveTrackingSession,
    status_payload,
)

_KHUNG = (48, 64, 3)          # (h, w, c) của video fixture trong test này


class _Result:
    def __init__(self, frame_idx, bbox, mask, elapsed_ms=12.5, pre_ms=7.0):
        self.frame_idx = frame_idx
        self.bbox = bbox
        self.mask = mask
        self.elapsed_ms = elapsed_ms
        self.pre_ms = pre_ms


class _Engine:
    """Engine giả: mask là hình chữ nhật CỐ ĐỊNH (không trôi) để cổng có thứ ổn định để chấm."""

    def __init__(self):
        self.started_with = None
        self.processed = 0

    def start(self, frame, bbox):
        self.started_with = tuple(int(v) for v in bbox)
        self.processed = 1
        return self._result(0, frame.shape)

    def process(self, frame):
        self.processed += 1
        return self._result(self.processed, frame.shape)

    def _result(self, index, shape):
        bbox = self.started_with
        mask = np.zeros(shape[:2], bool)
        mask[bbox[1]:bbox[3], bbox[0]:bbox[2]] = True
        return _Result(index, bbox, mask)


class _CongMatGia:
    """Cổng MẶT giả — CÙNG giao diện `chon/kiem/reset` với `src.face_guard.CongMat`.

    Dùng cổng giả thay vì `CongMat()` thật vì cổng thật nạp YuNet từ `models/face/*.onnx` (CI không
    có file đó) và chi phí 28,9 ms/lần — cả hai đều không cần thiết để kiểm DÂY NỐI.
    """

    def __init__(self, tra_ve=True):
        self.tra_ve = tra_ve
        self.so_lan_kiem = 0
        self.so_lan_chon = 0
        self.bbox_chon = None

    def chon(self, frame, bbox_xyxy):
        self.so_lan_chon += 1
        self.bbox_chon = None if bbox_xyxy is None else tuple(int(v) for v in bbox_xyxy)
        return False

    def kiem(self, frame, bbox_xyxy):
        self.so_lan_kiem += 1
        return bool(self.tra_ve)

    def reset(self):
        self.so_lan_kiem = 0
        self.so_lan_chon = 0
        self.bbox_chon = None


@pytest.fixture
def video_source(write_video, tmp_path):
    frames = np.full((6, *_KHUNG), 90, np.uint8)
    return str(write_video(tmp_path / "live.mp4", frames, fps=10))


def _config(source, tmp_path, **kwargs):
    # vos_every=1 mặc định của test (chạy VOS mỗi frame); test nhịp cổng tự đặt 3.
    kwargs.setdefault("vos_every", 1)
    return LiveTrackConfig(source=source, out_dir=tmp_path / "live", display_fps=100, **kwargs)


def _dat_bbox(tmp_path, x=5, y=5, w=20, h=16):
    out = tmp_path / "live"
    out.mkdir(parents=True, exist_ok=True)
    (out / BBOX_NAME).write_text(json.dumps({"x": x, "y": y, "w": w, "h": h}), encoding="utf-8")
    return out


class TestCongMatDuongWeb:
    def test_cong_bao_mat_thi_an_that_su(self, tmp_path):
        """`bam_mat = True` ⇒ pixel trong vùng mask PHẢI y như frame gốc (không tô, không ô)."""
        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=_CongMatGia())
        frame = np.full((240, 320, 3), 90, np.uint8)
        mask = np.zeros((240, 320), bool)
        mask[100:160, 200:280] = True
        result = _Result(0, (200, 100, 280, 160), mask)

        session._stats.bam_mat = True
        khi_an = session._annotate(frame, result)
        session._stats.bam_mat = False
        khi_ve = session._annotate(frame, result)

        assert np.all(khi_an[100:160, 200:280] == 90), "cổng bật mà vẫn tô mask (hoặc vẽ ô)"
        assert not np.all(khi_ve[100:160, 200:280] == 90), "cổng tắt mà không vẽ gì — test vô nghĩa"

    def test_cong_khong_bao_thi_khong_dem(self, video_source, tmp_path):
        _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=False)
        stats = LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=3),
                                    cong_mat=cong).run()

        assert cong.so_lan_kiem > 0, "cổng không được chấm lần nào ⇒ dây nối chết"
        assert stats.bam_mat is False
        assert stats.bam_mat_n == 0, "báo 0 frame bị ẩn khi cổng không báo mặt"

    def test_cong_bao_mat_thi_dem_theo_frame_phat(self, video_source, tmp_path):
        _dat_bbox(tmp_path)
        stats = LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=3),
                                    cong_mat=_CongMatGia(tra_ve=True)).run()

        assert stats.bam_mat is True
        assert stats.bam_mat_n == 3, f"3 frame phát mà đếm {stats.bam_mat_n} frame bị ẩn"

    def test_chi_cham_mot_lan_moi_buoc_vos(self, video_source, tmp_path):
        """`vos_every=3` ⇒ số lần chấm KHÔNG theo frame phát (3,5× đắt hơn, không thêm thông tin).

        Biên trên là `vos_runs` chứ không phải bằng: frame `engine.start()` đi qua cả `_after_vos`
        và `_store_vos`, mà `_cap_nhat_danh_tinh` chặn trùng theo `frame_idx` ⇒ bước đó dùng lại
        phán quyết vừa chấm (1 lần, không phải 2). Đây là lý do dùng `<=`: khoá điều QUAN TRỌNG là
        "không chấm mỗi frame phát", không phải một đẳng thức phụ thuộc đường VOS.
        """
        _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=True)
        stats = LiveTrackingSession(
            _Engine(), _config(video_source, tmp_path, vos_every=3, stop_after_frames=9),
            cong_mat=cong).run()

        assert stats.vos_runs >= 2, "test cần ít nhất 2 bước VOS"
        assert cong.so_lan_kiem <= stats.vos_runs, (
            f"chấm {cong.so_lan_kiem} lần cho {stats.vos_runs} bước VOS ⇒ đang chấm mỗi frame phát")
        assert stats.frames > cong.so_lan_kiem, (
            f"{stats.frames} frame phát mà chỉ chấm {cong.so_lan_kiem} lần — test không chứng minh được gì")
        assert stats.bam_mat_n == stats.frames, "cờ MẶT phải giữ qua các frame nối tiếp của cùng bước VOS"

    def test_chon_o_thi_ghi_nho_o_chon(self, video_source, tmp_path):
        """Cổng phải biết ô CHỌN (để im khi người dùng cố ý bám mặt) — `bbox.json` là xywh."""
        _dat_bbox(tmp_path, x=5, y=5, w=20, h=16)
        cong = _CongMatGia(tra_ve=False)
        LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=1),
                            cong_mat=cong).run()

        assert cong.so_lan_chon == 1
        assert cong.bbox_chon == (5, 5, 25, 21), "ô chọn phải đổi xywh → xyxy trước khi chấm"

    def test_config_tat_cong_thi_khong_dung_toi_model(self, tmp_path):
        cfg = _config("0", tmp_path, cong_mat=False)
        session = LiveTrackingSession(_Engine(), cfg)
        assert session._cong_mat is None, "`cong_mat=False` vẫn dựng cổng (nạp YuNet vô ích)"

    def test_mac_dinh_bat_tren_duong_web(self, tmp_path):
        """Mặc định của `LiveTrackConfig` là BẬT: worker do API dựng không có kênh bật cờ."""
        assert LiveTrackConfig(source="0", out_dir=tmp_path).cong_mat is True

    def test_status_json_co_khoa_bam_mat(self, video_source, tmp_path):
        out = _dat_bbox(tmp_path)
        stats = LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=3),
                                    cong_mat=_CongMatGia(tra_ve=True)).run()

        payload = status_payload(stats)
        assert payload["bam_mat"] is True
        assert payload["bam_mat_n"] == 3
        # Và phải có mặt trong file thật mà API đọc (không chỉ trong dict của test).
        ghi = json.loads((out / "status.json").read_text(encoding="utf-8"))
        assert ghi["bam_mat"] is True
        assert ghi["bam_mat_n"] == 3
        # Phiên phải TỰ KHAI cổng có bật hay không: cổng chỉ đổi cách vẽ, nên thiếu khoá này thì một
        # phiên ẩn 40 % frame và một phiên không ẩn đọc như cùng cấu hình.
        assert ghi["cau_hinh"]["cong_mat"] is True
