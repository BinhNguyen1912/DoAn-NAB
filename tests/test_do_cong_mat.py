"""Test hàm THUẦN của `scripts/do_cong_mat.py` (đo cổng MẶT, 28-11-2026).

Không đụng video/CSV thật: `data/*.mp4` bị `.gitignore` ⇒ test phụ thuộc chúng sẽ XANH ở máy dev
và ĐỎ ở CI (bài học 25-11 trong AGENTS §6).
"""
import pytest

from scripts.do_cong_mat import chop, doan_lien_tiep, map_frame_idx, o_tu_dong, tong_hop


def _row(latency_ms, cx=100, cy=100, bw=40, bh=40, f=0):
    return {"frame_idx": str(f), "latency_ms": str(latency_ms),
            "center_x": str(cx), "center_y": str(cy),
            "bbox_w": str(bw), "bbox_h": str(bh)}


class TestMapFrameIdx:
    def test_cong_don_latency_khong_chia_deu(self):
        # 30 fps: 100 ms ⇒ frame 3; +2000 ms ⇒ 63; +100 ms ⇒ 66. Chia ĐỀU 4 s cho 3 bước sẽ ra
        # 0/60/120 ⇒ lệch hẳn bước cuối (AGENTS §6: phiên `demoip_1125-121456` lệch 12 s).
        rows = [_row(100), _row(2000), _row(100)]
        assert map_frame_idx(rows, 300) == [3, 63, 66]

    def test_kep_trong_so_frame(self):
        assert map_frame_idx([_row(10_000)], 5) == [4]

    def test_latency_rong_khong_nem(self):
        assert map_frame_idx([_row("")], 100) == [0]


class TestOTuDong:
    def test_tam_va_co_o_ra_xywh(self):
        assert o_tu_dong(_row(100, cx=100, cy=50, bw=40, bh=20)) == pytest.approx((80, 40, 40, 20))

    def test_o_rong_tra_None(self):
        assert o_tu_dong(_row(100, bw=0)) is None
        assert o_tu_dong(_row(100, cx="")) is None


class TestDoanLienTiep:
    def test_ba_doan(self):
        assert doan_lien_tiep([0, 1, 1, 0, 1]) == [(1, 2), (4, 4)]

    def test_rong_va_toan_True(self):
        assert doan_lien_tiep([]) == []
        assert doan_lien_tiep([1, 1, 1]) == [(0, 2)]

    def test_chop_bo_doan_mot_buoc(self):
        assert chop([1, 1, 0, 1, 0, 0]) == [True, True, False, False, False, False]
        assert chop([1, 0, 1], so_buoc=1) == [True, False, True]


class TestTongHop:
    def test_luat_moi_bo_ca_vat_dat_canh_mat(self):
        """`phu` cao nhưng tâm NGOÀI mặt / mặt không nằm trong ô ⇒ luật mới KHÔNG bắt (ca chai dầu)."""
        buoc = [{"f": 0, "phu": 0.6, "chua": 0.2, "tam": False},
                {"f": 1, "phu": 0.7, "chua": 0.9, "tam": True},
                {"f": 2, "phu": 0.7, "chua": 0.9, "tam": True}]
        kh = tong_hop(buoc)
        assert kh["n"] == 3 and kh["tho_n"] == 3 and kh["moi_n"] == 2
        assert kh["sau_chop_n"] == 2
        assert kh["doan_sau_chop"] == [(1, 2)]
