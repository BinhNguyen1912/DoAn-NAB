"""Test hàm THUẦN của `scripts/cham_cong_mat.py` (chấm offline cổng MẶT, 29-11 / 30-11).

Không đọc video/CSV thật: `data/*.mp4` bị `.gitignore` ⇒ test phụ thuộc chúng sẽ XANH ở máy dev và
ĐỎ ở CI (bài học 25-11 trong AGENTS §6).

Trọng tâm: **đường cong ngưỡng** phải đi qua đúng luật của cổng (`tam ∧ phu ∧ chua`), và cột "đuôi"
(`bam_mat_doan_dai`) phải đo được độ dài từng đoạn ẩn — plan 29-11 đòi mọi thay đổi thêm ẩn phải khai
cột này.
"""
from scripts.cham_cong_mat import _doan, _doan_dai, duong_cong


def _c(buoc, phu=None, chua=None, tam=False, moi=True, da_cham=True):
    return {"buoc": buoc, "phu": phu, "chua": chua, "tam": tam, "moi": moi, "da_cham": da_cham}


class TestDuongCong:
    def test_dem_dung_theo_nguong_chua(self):
        chi_tiet = [
            _c(0, phu=0.9, chua=0.95, tam=True),    # đạt ở mọi ngưỡng
            _c(1, phu=0.9, chua=0.62, tam=True),    # rơi khi ngưỡng 0,7
            _c(2, phu=0.9, chua=0.40, tam=True),    # chỉ đạt ở 0,5? không: 0,40 < 0,5
            _c(3, phu=0.2, chua=0.9, tam=True),     # phu < ngưỡng ⇒ không đạt ở đâu
            _c(4, phu=0.9, chua=0.9, tam=False),    # tâm ngoài mặt ⇒ không đạt
            _c(5, phu=0.9, chua=0.9, tam=True, da_cham=False),   # không chấm ⇒ bỏ
        ]
        dc = {d["nguong_chua"]: d for d in duong_cong(chi_tiet, nguong_phu=0.5,
                                                      nguong_chua=(0.5, 0.6, 0.7))}
        assert [dc[x]["dat_tho_n"] for x in (0.5, 0.6, 0.7)] == [2, 2, 1]
        assert dc[0.5]["buoc"] == [0, 1]

    def test_buoc_dan_lai_dem_rieng_khong_doi_so_gop(self):
        """Số GỘP là đại lượng so được với artifact trước 30-11 ⇒ không được biến mất."""
        chi_tiet = [
            _c(0, phu=0.9, chua=0.9, tam=True, moi=True),
            _c(1, phu=0.9, chua=0.9, tam=True, moi=False),
        ]
        d = duong_cong(chi_tiet, nguong_phu=0.5, nguong_chua=(0.6,))[0]
        assert (d["dat_tho_n"], d["dat_tho_moi_n"]) == (2, 1)


class TestDoanDai:
    def test_doan_lien_tiep_va_doan_le(self):
        assert _doan([3, 4, 5, 9, 12, 13]) == [
            {"dau": 3, "cuoi": 5, "n": 3},
            {"dau": 9, "cuoi": 9, "n": 1},
            {"dau": 12, "cuoi": 13, "n": 2},
        ]
        assert _doan_dai([3, 4, 5, 9, 12, 13]) == [3, 1, 2]

    def test_khong_an_buoc_nao(self):
        assert _doan([]) == [] and _doan_dai([]) == []


class TestNguongRuntime:
    def test_nguong_runtime_duoc_chen_vao_luoi_va_danh_dau(self):
        chi_tiet = [_c(0, phu=0.9, chua=0.55, tam=True)]
        dc = duong_cong(chi_tiet, nguong_phu=0.5, nguong_chua=(0.5, 0.6), nguong_runtime=0.55)
        assert [d["nguong_chua"] for d in dc] == [0.5, 0.55, 0.6]
        assert [d["la_runtime"] for d in dc] == [False, True, False]
        assert [d["dat_tho_n"] for d in dc] == [1, 1, 0]
