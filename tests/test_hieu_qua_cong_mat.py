"""Test hàm thuần của `scripts/do_hieu_qua_cong_mat.py` (không nạp SAM, không đọc video).

Trọng tâm: bảng đếm recall/chính xác của cổng MẶT — và bẫy "0 ≠ None" của repo: chưa có bước nào
phủ mặt thì `recall` phải là **None** (chưa đo được), không phải 0,0 (đo được 0).
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from scripts.do_hieu_qua_cong_mat import _ghi_chu, _tong_hop  # noqa: E402


def _b(**kw):
    """Một bước tổng hợp: mặc định có ô, không mặt, cổng không bật."""
    d = {"co_o": True, "co_mat": False, "phu_mat": None, "bam_mat": False,
         "mask_area": 0.0, "nghi": False}
    d.update(kw)
    return d


class TestTongHop:
    def test_cong_bat_dung_va_an_duoc_mask(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mask_area=12000.0),
            _b(co_mat=True, phu_mat=0.7, bam_mat=True, mask_area=8000.0),
        ])
        assert (t["cong_bat"], t["cong_bat_dung"], t["cong_bat_oan"], t["cong_bo_sot"]) == (2, 2, 0, 0)
        assert t["dien_tich_mask_bi_an"] == 20000.0
        assert t["buoc_bi_an_con_mask"] == 2, "cổng chặn việc VẼ trong khi model vẫn trả mask"
        assert t["buoc_phu_mat_do_duoc"] == 2
        assert t["recall"] == 1.0 and t["chinh_xac"] == 1.0

    def test_an_oan_khi_o_khong_phu_mat(self):
        t = _tong_hop([_b(co_mat=True, phu_mat=0.1, bam_mat=True, mask_area=500.0)])
        assert (t["cong_bat"], t["cong_bat_dung"], t["cong_bat_oan"]) == (1, 0, 1)
        assert t["chinh_xac"] == 0.0
        assert t["recall"] is None, "không bước nào phủ mặt ⇒ recall CHƯA ĐO ĐƯỢC (None), không phải 0"

    def test_bo_sot_khi_phu_mat_ma_cong_khong_bat(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.8, bam_mat=False, mask_area=9000.0),
            _b(co_mat=True, phu_mat=0.6, bam_mat=True, mask_area=1000.0),
        ])
        assert (t["cong_bo_sot"], t["cong_bat_dung"]) == (1, 1)
        assert t["recall"] == 0.5  # bắt 1/2 ca phủ mặt

    def test_nguong_phu_dung_dau_bang(self):
        t = _tong_hop([_b(co_mat=True, phu_mat=0.5, bam_mat=False),
                       _b(co_mat=True, phu_mat=0.49, bam_mat=False)], nguong_phu=0.5)
        assert t["buoc_phu_mat"] == 1, "0.5 phải TÍNH (>=), 0.49 thì không"

    def test_cot_bam_mat_trong_la_KHONG_AN_chu_khong_phai_chua_cham(self):
        """`bam_mat` trống = cổng im lặng (`CSV_HEADER`: "Trống = không ẩn") ⇒ đó là **bỏ sót** khi ô
        phủ mặt, không phải "chưa chấm". Đây là lỗi tôi tự mắc ở bản đầu: đếm cả 120/120 bước là
        "chưa chấm" trong khi cổng thật sự im lặng."""
        t = _tong_hop([_b(co_mat=True, phu_mat=0.9, bam_mat=None),
                       _b(co_mat=True, phu_mat=0.9, bam_mat=None)])
        assert (t["cong_chua_cham"], t["cong_bat"], t["cong_bo_sot"]) == (0, 0, 2)
        assert t["buoc_phu_mat_do_duoc"] == 2
        assert t["recall"] == 0.0, "đo được: cổng bỏ sót 2/2"

    def test_phien_doi_chung_khong_co_phan_quyet_nao(self):
        """Đối chứng (không cổng) ⇒ recall = None, KHÔNG phải 0."""
        t = _tong_hop([_b(co_mat=True, phu_mat=0.9, bam_mat=None),
                       _b(co_mat=True, phu_mat=0.9, bam_mat=None)], co_cong=False)
        assert t["cong_chua_cham"] == 2 and t["cong_bat"] == 0
        assert t["buoc_phu_mat_do_duoc"] == 0
        assert t["recall"] is None and t["chinh_xac"] is None

    def test_phu_mat_co_mask_doi_mask_va_khong_doi_trang_thai_nghi(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mask_area=4000.0),          # ca thấy được
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mask_area=0.0),             # mask rỗng
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mask_area=4000.0, nghi=True),  # đang nghi
        ])
        assert t["buoc_phu_mat"] == 3
        assert t["buoc_phu_mat_co_mask"] == 1

    def test_buoc_khong_co_o_van_dem_vao_tong(self):
        """Bước có mặt nhưng CSV không có tâm/wh ⇒ `phu_mat = None`, KHÔNG được coi là 'phủ mặt'."""
        t = _tong_hop([_b(co_o=False, co_mat=True, phu_mat=None, bam_mat=False)])
        assert (t["buoc_tong"], t["buoc_co_o"], t["buoc_co_mat"], t["buoc_phu_mat"]) == (1, 0, 1, 0)


class TestGhiChu:
    def test_ba_dieu_kien_cua_ca_nguoi_dung_thay(self):
        assert _ghi_chu(True, False, 500.0, False) is True
        assert _ghi_chu(True, False, 0.0, False) is False
        assert _ghi_chu(True, False, 500.0, True) is False
        assert _ghi_chu(False, False, 500.0, False) is False

class TestCoCongHieuLuc:
    """Cổng tự tắt ở `chon()` khi Ô CHỌN đã phủ mặt ⇒ không được đếm thành "bỏ sót".

    Đo 29-11: `binh2` (ô chai `330,330,150,360` cầm trước ngực, mặt nằm trọn trong ô) bị script báo
    "bỏ sót = 44", "recall = 0.0" — trong khi cổng đã bị `chon()` TẮT từ frame 2. Quy lỗi cho cổng
    đúng là lớp bug "cổng tự tắt thì phải tự khai" (28-11).
    """

    @staticmethod
    def _cong(o_mat):
        import numpy as np

        from src.face_guard import CongMat

        class _BoCoDinh:
            def __init__(self, o):
                self.o = o

            def detect(self, _frame):
                return list(self.o)

        return CongMat(bo_do=_BoCoDinh([o_mat])), np.zeros((480, 640, 3), np.uint8)

    def test_chon_o_phu_mat_thi_tu_tat(self):
        cong, frame = self._cong((200, 100, 100, 120))
        assert cong.cho_phep_bam_mat is False, "mặc định: cổng BẬT (chưa chọn ô)"
        assert cong.chon(frame, (200, 100, 300, 220)) is True
        assert cong.cho_phep_bam_mat is True, "ô chọn phủ mặt ⇒ người dùng cố ý ⇒ cổng TẮT"

    def test_chon_o_tren_vat_thi_van_bat(self):
        cong, frame = self._cong((200, 100, 100, 120))
        assert cong.chon(frame, (40, 300, 140, 460)) is False, "ô chọn trên vật ⇒ không tắt cổng"
        assert cong.cho_phep_bam_mat is False, "cổng vẫn BẬT ⇒ script KHÔNG được báo 'tắt do ô chọn'"


class TestBuocMatDanLai:
    """30-11: bước mà cổng KHÔNG dò mặt lại (`mat_moi = 0`) không được dùng chấm recall.

    Ca sinh ra ticket `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md`: `moi_buoc = 2` ⇒ nửa số bước so
    ô với danh sách mặt của **bước trước**; một "bỏ sót" ở bước đó có thể là artefact dán lại, không
    phải lỗi luật. Hai số phải cùng tồn tại: `recall` (chỉ bước dò tươi) và `recall_gop` (như mọi
    artifact trước 30-11) — không được im lặng đổi mẫu số.
    """

    def test_bo_sot_o_buoc_dan_lai_khong_vao_bo_sot(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mat_moi=True),    # bỏ sót THẬT
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mat_moi=False),   # số dán lại
        ])
        assert t["cong_bo_sot"] == 1
        assert t["cong_bo_sot_dan_lai"] == 1
        assert t["buoc_phu_mat_do_duoc"] == 1, "mẫu số recall chỉ gồm bước dò tươi"
        assert t["buoc_phu_mat_dan_lai"] == 1
        assert t["recall"] == 0.0 and t["recall_n"] == 1
        assert t["recall_gop"] == 0.0 and t["recall_gop_n"] == 2

    def test_an_dung_o_buoc_dan_lai_van_hien_o_so_gop(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mat_moi=True, mask_area=100.0),
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mat_moi=False, mask_area=100.0),
        ])
        assert (t["cong_bat"], t["cong_bat_moi"], t["cong_bat_dung"]) == (2, 1, 1)
        assert t["cong_bat_dung_dan_lai"] == 1
        assert t["recall"] == 1.0 and t["recall_gop"] == 1.0
        # `chinh_xac` dùng mẫu số bước tươi; `chinh_xac_gop` dùng mọi phán quyết.
        assert (t["chinh_xac"], t["chinh_xac_gop"]) == (1.0, 1.0)
        # Diện tích mask bị ẩn là chuyện ĐÃ XẢY RA ⇒ cộng cả bước dán lại.
        assert t["dien_tich_mask_bi_an"] == 200.0 and t["buoc_bi_an_con_mask"] == 2

    def test_csv_khong_co_cot_thi_giu_hanh_vi_cu(self):
        """Artifact trước 30-11 không có `mat_moi` ⇒ không được lặng lẽ đổi mẫu số."""
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=True),
            _b(co_mat=True, phu_mat=0.9, bam_mat=False),
        ])
        assert t["mat_moi_co_cot"] is False
        assert (t["buoc_mat_moi"], t["buoc_mat_dan_lai"]) == (0, 0)
        assert t["buoc_phu_mat_do_duoc"] == 2 and t["recall"] == 0.5
        assert t["cong_bo_sot"] == 1 and t["cong_bo_sot_dan_lai"] == 0

    def test_buoc_dan_lai_ma_cong_an_oan_dem_rieng(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.1, bam_mat=True, mat_moi=False, mask_area=900.0),
        ])
        assert (t["cong_bat_oan"], t["cong_bat_oan_dan_lai"]) == (0, 1)
        assert t["chinh_xac"] is None, "không có phán quyết ở bước tươi ⇒ CHƯA ĐO ĐƯỢC (None)"
        assert t["chinh_xac_gop"] == 0.0
