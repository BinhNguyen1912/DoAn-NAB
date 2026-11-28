"""Test phần TÍNH của `scripts/do_bam_sang_mat.py` — không cần model mặt, không cần video.

Vì sao có: hai phép trong script đó sai được mà **không** báo lỗi, và cả hai đều đã có tiền án trong
repo: (a) ánh xạ bước VOS → giây phải **cộng dồn** `latency_ms` rồi nhân hệ số bù (chia đều từng lệch
12 s ở phiên `1125-121456`); (b) "ô phủ mặt" phải chia theo diện tích **MẶT**, không theo diện tích
ô — nếu không, một ô bám vật nhỏ nằm trên má bị gọi là "bám vào mặt" và con số phóng đại.
"""
import csv
import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location(
    "do_bam_sang_mat", REPO_ROOT / "scripts" / "do_bam_sang_mat.py")
bam = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bam)


class TestHeSoBu:
    def test_bu_la_thoi_luong_video_chia_tong_latency(self):
        # 3000 frame @30 fps = 100 s; tổng latency 97 s ⇒ bù 1,0309 (phải CỘNG DỒN mới đúng)
        assert bam._ti_le_bu(3000, 30.0, 97_000.0) == pytest.approx(1.0309, abs=1e-4)

    @pytest.mark.parametrize("n, fps, tong", [(0, 30.0, 1000.0), (300, 0.0, 1000.0),
                                             (300, 30.0, 0.0), (None, 30.0, 1000.0),
                                             (300, 30.0, None), (-5, 30.0, 1000.0)])
    def test_thieu_du_lieu_tra_none_chu_khong_tra_1(self, n, fps, tong):
        """`None` = "chưa bù được"; trả 1,0 là một phép bù "đã làm" ⇒ bẫy 0/None ≠ đã đo."""
        assert bam._ti_le_bu(n, fps, tong) is None

    @pytest.mark.parametrize("bu, ok", [(None, False), (0.29, False), (0.3, True), (1.0, True),
                                        (3.0, True), (3.01, False), (12.0, False)])
    def test_khoang_tin_duoc(self, bu, ok):
        assert bam._bu_tin_duoc(bu) is ok


class TestAnhXaBuocSangGiay:
    def test_cong_don_chu_khong_chia_deu(self):
        """3 bước [500, 1500, 1000] ms ⇒ 0,5 · 2,0 · 3,0 s — chia đều sẽ ra 0,5 · 1,5 · 2,5 s."""
        assert bam._thoi_diem_buoc([500.0, 1500.0, 1000.0], 1.0) == [0.5, 2.0, 3.0]

    def test_he_so_bu_nhan_len_ca_chuoi(self):
        assert bam._thoi_diem_buoc([500.0, 1500.0, 1000.0], 2.0) == [1.0, 4.0, 6.0]

    def test_buoc_thieu_latency_khong_lam_hong_chuoi(self):
        """Ô rỗng ⇒ latency 0 nhưng bước VẪN chiếm chỗ trong chuỗi (không được nén lại)."""
        assert bam._thoi_diem_buoc([0.0, 1000.0, 0.0], 1.0) == [0.0, 1.0, 1.0]

    def test_danh_sach_rong(self):
        assert bam._thoi_diem_buoc([], 1.5) == []


class TestTiLePhuMat:
    MAT = (100.0, 100.0, 140.0, 160.0)          # 40×60 = 2400 px²

    def test_o_trum_kin_mat_la_1(self):
        assert bam._ti_le_phu((0.0, 0.0, 640.0, 480.0), self.MAT) == 1.0

    def test_chia_theo_dien_tich_MAT_khong_theo_dien_tich_o(self):
        """Ô khổng lồ phủ mặt 40×60 ⇒ 1,0. Nếu chia theo diện tích ô thì ra 2400/307200 = 0,008."""
        assert bam._ti_le_phu((0.0, 0.0, 640.0, 480.0), self.MAT) == 1.0

    def test_o_nam_mot_nua_tren_mat(self):
        # ô 40×60 dịch lên trên: chỉ nửa dưới (100..130) chồng mặt ⇒ 30/60 = 0,5
        assert bam._ti_le_phu((100.0, 70.0, 140.0, 130.0), self.MAT) == 0.5

    def test_o_khong_chong_mat(self):
        assert bam._ti_le_phu((300.0, 300.0, 340.0, 360.0), self.MAT) == 0.0

    def test_o_suy_bien_tra_0_chu_khong_nem(self):
        assert bam._ti_le_phu((100.0, 100.0, 100.0, 160.0), self.MAT) == 0.0
        assert bam._ti_le_phu((0.0, 0.0, 10.0, 10.0), (5.0, 5.0, 5.0, 9.0)) == 0.0


class TestODungTuTam:
    def test_dung_4_mep(self):
        assert bam._o_tu_tam(100.0, 100.0, 40.0, 20.0) == (80.0, 90.0, 120.0, 110.0)

    @pytest.mark.parametrize("thieu", [None])
    def test_thieu_so_tra_none(self, thieu):
        assert bam._o_tu_tam(thieu, 100.0, 40.0, 20.0) is None
        assert bam._o_tu_tam(100.0, 100.0, thieu, 20.0) is None

    def test_kich_thuoc_khong_duong_tra_none(self):
        assert bam._o_tu_tam(100.0, 100.0, 0.0, 20.0) is None
        assert bam._o_tu_tam(100.0, 100.0, 40.0, -3.0) is None


class TestChonMau:
    def test_it_hon_nguong_thi_lay_het(self):
        assert bam._chon_mau(7, 40) == list(range(7))

    def test_nhieu_hon_nguong_thi_rai_deu_va_giu_hai_dau(self):
        mau = bam._chon_mau(100, 40)
        assert len(mau) == 40
        assert mau[0] == 0 and mau[-1] == 99
        assert mau == sorted(set(mau)), "chỉ số trùng nhau là mẫu bị đếm lại"

    def test_mot_mau_lay_buoc_dau(self):
        assert bam._chon_mau(100, 1) == [0]

    # 29-11: `toi_da <= 0` KHÔNG còn là "vô lý" mà là "lấy MỌI bước" (cần cho chấm theo tiêu chí
    # cổng, vốn cần 2 bước liền) ⇒ chỉ `n <= 0` mới rỗng.
    @pytest.mark.parametrize("n, toi_da", [(0, 10), (-1, 5)])
    def test_tham_so_vo_ly_tra_rong(self, n, toi_da):
        assert bam._chon_mau(n, toi_da) == []


class TestDocBuoc:
    def _ghi(self, tmp_path, hang):
        p = tmp_path / "x_metrics.csv"
        with p.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["frame_idx", "latency_ms", "center_x", "center_y",
                                               "bbox_w", "bbox_h", "mask_area", "nghi_doi_tuong"])
            w.writeheader()
            for h in hang:
                w.writerow({k: h.get(k, "") for k in w.fieldnames})
        return p

    def test_o_rong_van_giu_latency(self, tmp_path):
        """Bước không có ô KHÔNG được bỏ khỏi chuỗi thời gian — bỏ là mọi bước sau lệch giờ."""
        p = self._ghi(tmp_path, [
            {"latency_ms": "100", "center_x": "", "center_y": "", "bbox_w": "", "bbox_h": ""},
            {"latency_ms": "200", "center_x": "50", "center_y": "60", "bbox_w": "10", "bbox_h": "20",
             "mask_area": "120", "nghi_doi_tuong": "0"},
        ])
        buoc = bam._doc_buoc(p)
        assert len(buoc) == 2
        assert buoc[0]["o"] is None and buoc[0]["latency_ms"] == 100.0
        assert buoc[1]["o"] == (45.0, 50.0, 55.0, 70.0)
        assert buoc[1]["mask_area"] == 120.0 and buoc[1]["nghi"] is False

    @pytest.mark.parametrize("gia_tri, la_nghi", [("1", True), ("1.0", True), ("true", True),
                                                 ("TRUE", True), ("0", False), ("", False),
                                                 (None, False)])
    def test_doc_co_nghi(self, tmp_path, gia_tri, la_nghi):
        h = {"latency_ms": "10", "center_x": "5", "center_y": "5", "bbox_w": "4", "bbox_h": "4"}
        if gia_tri is not None:
            h["nghi_doi_tuong"] = gia_tri
        assert bam._doc_buoc(self._ghi(tmp_path, [h]))[0]["nghi"] is la_nghi


class TestChonMauMoiBuoc:
    """`--max-mau 0` = MỌI bước (review vòng 2, 29-11).

    Bản trước trả `[]` ⇒ bảng rỗng + "không frame nào lấy được mẫu", đọc ra như "không có ca bệnh".
    Cần mọi bước vì cổng MẶT cần **2 bước liền** — mẫu 1/40 bước không phân giải nổi nó.
    """

    def test_toi_da_0_la_moi_buoc(self):
        from scripts.do_bam_sang_mat import _chon_mau

        assert _chon_mau(7, 0) == list(range(7))
        assert _chon_mau(7, -1) == list(range(7))

    def test_n_bang_0_van_rong(self):
        from scripts.do_bam_sang_mat import _chon_mau

        assert _chon_mau(0, 0) == []

    def test_lay_mau_thua_van_giu_dau_va_cuoi(self):
        from scripts.do_bam_sang_mat import _chon_mau

        mau = _chon_mau(100, 5)
        assert mau[0] == 0 and mau[-1] == 99 and len(mau) == 5
