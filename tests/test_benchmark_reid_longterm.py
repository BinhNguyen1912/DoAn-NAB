"""Test cho `scripts/benchmark_reid_longterm.py` — thước đo re-ID dài hạn (Phase 5, 30-11).

Chỉ kiểm hàm thuần: KHÔNG nạp model, KHÔNG cần checkpoint. Fixture là CSV tổng hợp trong
`tmp_path` (bài học 25-11: test phụ thuộc file không commit thì đỏ trên CI).
"""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark_reid_longterm import (  # noqa: E402
    cua_so_theo_frame,
    main,
    phan_tich_cua_so,
    tim_cua_so_vang,
    tinh,
)

COT = ["frame_idx", "latency_ms", "score", "center_x", "center_y", "lost", "state", "reid_score",
       "reacquired", "ncc", "vetoed", "bbox_w", "bbox_h", "mask_area", "track_cos",
       "nghi_doi_tuong", "verify_cos", "cos_truoc_cong", "cand_n", "cand_sinh_n",
       "cand_ncc_loai", "bbox_area_ratio", "bbox_area_ref", "bbox_area_n", "bam_mat", "mat_phu",
       "mat_chua", "mat_tam", "mat_n"]


def _dong(**kw):
    r = {c: "" for c in COT}
    r.update({"latency_ms": "100", "state": "tracking", "mask_area": "5000",
              "lost": "0", "reacquired": "0", "reid_score": "-1", "ncc": "-1"})
    r.update({k: str(v) for k, v in kw.items()})
    return r


def _ghi(path, rows):
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COT)
        w.writeheader()
        w.writerows(rows)
    return path


def _chuoi(mask_o, n):
    """`mask_o[i]` = True ⇒ bước i có mask; False ⇒ rỗng (vật vắng)."""
    return [_dong(mask_area=5000 if m else 0,
                  state="tracking" if m else "reacquiring",
                  lost=0 if m else 1) for m in mask_o]


class TestCuaSoVang:
    def test_tu_dong_tim_doan_vang_du_dai(self):
        rows = _chuoi([True] * 3 + [False] * 12 + [True] * 5, 20)
        assert tim_cua_so_vang(rows, min_vang=10) == [(3, 14)]

    def test_doan_ngan_hon_nguong_khong_tinh(self):
        """1–2 bước rỗng là NHẤP NHÁY, không phải vật rời khung (bài học `lost_reset_streak`)."""
        rows = _chuoi([True, True, False, False, True, True], 6)
        assert tim_cua_so_vang(rows, min_vang=10) == []

    def test_phan_tich_cua_so_tuong_minh(self):
        assert phan_tich_cua_so("115:291,400") == [(115, 291), (400, 400)]


def _rows_mau():
    """0-2 bám; 3-14 VẮNG (12 bước, có 1 lần reacquired ⇒ nhận bừa); 15 bám lại."""
    rows = _chuoi([True] * 3 + [False] * 12 + [True] * 5, 20)
    rows[6]["reacquired"] = "1"            # nằm TRONG đoạn vắng
    rows[6]["reid_score"] = "0.81"
    return rows


class TestChiSo:

    def test_dem_nhan_lai_sai_trong_vang(self):
        kq = tinh(_rows_mau(), [(3, 14)], cho_buoc=30)
        assert kq["so_buoc_vang"] == 12
        assert kq["nhan_lai_sai_trong_vang"] == 1
        assert kq["so_lan_nhan_lai"] == 1
        assert kq["ti_le_nhan_lai_sai"] == 1 / 12

    def test_phuc_hoi_tinh_bang_buoc_va_ms(self):
        kq = tinh(_rows_mau(), [(3, 14)], cho_buoc=30)
        assert kq["phuc_hoi_thanh_cong"] == 1
        assert kq["phuc_hoi_buoc_tb"] == 1        # vật về ở bước 15 = ngay sau cửa sổ
        assert kq["phuc_hoi_ms_tb"] == 100.0      # latency_ms của đúng 1 bước đó

    def test_vat_khong_ve_thi_phuc_hoi_that_bai(self):
        rows = _chuoi([True] * 3 + [False] * 12, 15)
        kq = tinh(rows, [(3, 14)], cho_buoc=30)
        assert kq["phuc_hoi_thanh_cong"] == 0
        assert kq["ti_le_phuc_hoi"] == 0.0
        assert kq["phuc_hoi_buoc_tb"] is None

    def test_khong_co_cua_so_thi_la_None_khong_phai_0(self):
        """`None` = CHƯA ĐO (mẫu số rỗng), không được đọc thành "0 % nhận bừa"."""
        kq = tinh(_chuoi([True] * 10, 10), [], cho_buoc=30)
        assert kq["so_cua_so_vang"] == 0
        assert kq["ti_le_nhan_lai_sai"] is None
        assert kq["ti_le_phuc_hoi"] is None

    def test_dong_trong_khong_bi_tinh_la_0(self):
        """`cand_sinh_n`/`cand_n` chỉ có số ở bước TÌM LẠI ⇒ trung bình phải trên dòng CÓ đo.

        Review 30-11 (P2): lấy trung bình trên mọi dòng thì ô trống thành 0 và artifact báo
        `cand_sinh_n_tb = 4,57` trong khi trung bình trên đúng dòng có đo là **20,00**.
        """
        rows = _chuoi([True, True, True], 3)                     # 3 dòng TRACKING, cột để trống
        rows[1]["cand_sinh_n"] = "20"
        rows[1]["cand_n"] = "7"
        kq = tinh(rows, [], cho_buoc=30)
        assert kq["cand_sinh_n_tb"] == 20.0
        assert kq["cand_n_tb"] == 7.0
        assert kq["cand_sinh_n_n"] == 1 and kq["cand_n_n"] == 1, "phải khai mẫu số thật"

    def test_khong_dong_nao_co_so_thi_la_None_khong_phai_0(self):
        kq = tinh(_chuoi([True, True], 2), [], cho_buoc=30)
        assert kq["cand_sinh_n_tb"] is None and kq["cand_sinh_n_n"] == 0
        assert kq["cand_n_tb"] is None and kq["cand_n_n"] == 0


class TestCuaSoTheoFrame:
    def test_vang_theo_frame_idx_khi_dong_bi_bo(self):
        """`--vang` viết bằng SỐ FRAME; dòng có thể bị bỏ publish ⇒ phải DỊCH sang chỉ số dòng."""
        rows = [_dong(frame_idx=f) for f in (0, 2, 3, 4)]
        assert cua_so_theo_frame(rows, [(2, 3)]) == [(1, 2)]

    def test_khong_co_frame_idx_thi_giu_chi_so_dong(self):
        rows = [{"frame_idx": "", "mask_area": "1"} for _ in range(4)]
        assert cua_so_theo_frame(rows, [(1, 2)]) == [(1, 2)]

    def test_vang_khong_phu_dong_nao_thi_thoat_ma_2(self, tmp_path):
        p = _ghi(tmp_path / "a.csv", _rows_mau())
        assert main(["--csv", str(p), "--vang", "900:950"]) == 2

    def test_vang_sai_dinh_dang_thi_thoat_ma_2(self, tmp_path):
        p = _ghi(tmp_path / "a.csv", _rows_mau())
        assert main(["--csv", str(p), "--vang", "5:x"]) == 2
        assert main(["--csv", str(p), "--vang", "9:5"]) == 2

    def test_cua_so_chong_nhau_duoc_gop(self):
        """`--vang 3:6,5:8` phải ra MỘT cửa sổ (3..8), không đếm trùng dòng.

        Review vòng 2 (P2): chồng lấn từng cho `so_buoc_vang = 19` trong khi đoạn vắng thật là 12.
        """
        rows = [_dong(frame_idx=f) for f in range(20)]
        assert cua_so_theo_frame(rows, [(3, 6), (5, 8)]) == [(3, 8)]
        kq = tinh(rows, [(3, 8)], cho_buoc=30)
        assert kq["so_buoc_vang"] == 6
        assert kq["so_frame_vang"] == 6

    def test_cua_so_phu_toan_bo_file_thi_thoat_ma_2(self, tmp_path):
        """`--vang 0:9999` từng biến cả file thành "vắng" và exit 0 ⇒ bảng trông hợp lý mà sai."""
        p = _ghi(tmp_path / "a.csv", _rows_mau())
        assert main(["--csv", str(p), "--vang", "0:9999"]) == 2

    def test_so_buoc_vang_theo_dong_con_so_frame_vang_theo_frame(self):
        """Cửa sổ viết bằng FRAME, `so_buoc_vang` đếm DÒNG ⇒ phải khai cả hai (review vòng 2, P2)."""
        rows = [_dong(frame_idx=f) for f in (0, 10, 20, 30)]
        cua_so = cua_so_theo_frame(rows, [(10, 20)])          # 2 dòng, nhưng 11 frame
        kq = tinh(rows, cua_so, cho_buoc=30)
        assert kq["so_buoc_vang"] == 2
        assert kq["so_frame_vang"] == 11


class TestCli:
    def test_hai_file_trong_mot_bang_va_artifact_co_provenance(self, tmp_path):
        a = _ghi(tmp_path / "a.csv", _rows_mau())
        b = _ghi(tmp_path / "b.csv", _rows_mau())
        out = tmp_path / "kq.json"
        # `--csv` phải nhận NHIỀU giá trị; thiếu `nargs="+"` thì `args.csv` là chuỗi và vòng lặp
        # chạy theo từng KÝ TỰ (lỗi thật gặp 30-11: "LỖI: không thấy d").
        assert main(["--csv", str(a), str(b), "--out", str(out)]) == 0
        d = json.loads(out.read_text(encoding="utf-8"))
        assert d["schema"] == 1
        assert len(d["ket_qua"]) == 2
        assert d["ket_qua"][0]["ti_le_phuc_hoi"] == 1.0
        assert "git_rev" in d and "git_dirty_code" in d
        assert "--csv" in d["lenh"]

    def test_provenance_lay_tu_run_info_cua_chinh_csv(self, tmp_path):
        """Rev phải là của CÂY ĐÃ SINH RA CSV, không phải cây chạy harness (review 30-11, P2)."""
        a = _ghi(tmp_path / "lt_base_metrics.csv", _rows_mau())
        b = _ghi(tmp_path / "lt_moi_metrics.csv", _rows_mau())
        (tmp_path / "lt_base_run_info.json").write_text(
            json.dumps({"git_rev": "aaaaaaa", "git_dirty_code": False}), encoding="utf-8")
        (tmp_path / "lt_moi_run_info.json").write_text(
            json.dumps({"git_rev": "bbbbbbb", "git_dirty_code": True}), encoding="utf-8")
        out = tmp_path / "kq.json"
        assert main(["--csv", str(a), str(b), "--out", str(out)]) == 0
        d = json.loads(out.read_text(encoding="utf-8"))
        assert [k["git_rev_csv"] for k in d["ket_qua"]] == ["aaaaaaa", "bbbbbbb"]
        assert d["ket_qua"][0]["git_dirty_code_csv"] is False

    def test_file_khong_ton_tai_thi_thoat_ma_2(self, tmp_path):
        assert main(["--csv", str(tmp_path / "khong_co.csv")]) == 2

    def test_csv_rong_khong_ket_luan(self, tmp_path):
        p = tmp_path / "rong.csv"
        p.write_text(",".join(COT) + "\n", encoding="utf-8")
        assert main(["--csv", str(p)]) == 2
