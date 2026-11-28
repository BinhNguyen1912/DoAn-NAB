"""Test cho `scripts/replay_latch_settle.py` — đo chi phí ẩn overlay của cổng nghi (KHÔNG model).

Vì sao có: phiên `demoip_1124-125109` cho thấy latch không có đường xoá nào (re-ID tắt) ⇒ 44,3 %
phiên chỉ có ô nét đứt dù hệ đã bám lại đúng vật. Muốn nói "sửa xong rẻ/đắt bao nhiêu" thì phải
đếm được trên chính CSV đã ghi, không được ước lượng bằng lời.
"""
import csv
import json

import scripts.replay_latch_settle as rls
from src.identity_guard import (  # noqa: E402
    DEFAULT_LOST_RESET_STREAK,
    DEFAULT_REACQ_GRACE_STEPS,
    DEFAULT_ROUND_TRIP_STEPS,
    DEMOIP_TU_VE_DO_STEPS,
)

HEADER = ["frame_idx", "center_x", "center_y", "bbox_w", "bbox_h", "mask_area"]

# CẤU HÌNH CŨ (trước 28-11): script dựng `IdentityWatch` thiếu `round_trip_steps` và `tu_ve_do_steps`
# ⇒ chạy với 0/0. Các test dưới đây khoá HÀNH VI CỦA `settle_steps`, nên phải nói rõ chúng đo trên
# cấu hình cũ; đổi mặc định của script (nay = cấu hình ĐANG SHIP 2/17) mà không nêu ra là làm test này
# đo một thứ khác trong khi vẫn xanh. Test canh mặc định mới: `TestCauHinhShip`.
CU = {"round_trip_steps": 0, "tu_ve_do_steps": 0}


def _ghi_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        for r in rows:
            w.writerow(r)


def _phien(cx_list, w=100, h=100, area=5000, lost_at=()):
    """Chuỗi frame: tâm chạy theo `cx_list`; frame trong `lost_at` mất dấu (bbox 0)."""
    out = []
    for i, cx in enumerate(cx_list):
        if i in lost_at:
            out.append([i, "", "", 0, 0, 0])
        else:
            out.append([i, cx, 240, w, h, area])
    return out


class TestDocCot:
    def test_dung_lai_o_tu_tam_va_kich_thuoc(self, tmp_path):
        p = tmp_path / "a_metrics.csv"
        _ghi_csv(p, [[0, 100, 240, 60, 80, 1000]])
        rows = rls.doc_cot(p)
        assert rows[0]["bbox"] == (70, 200, 130, 280)
        assert rows[0]["co_mask"] is True

    def test_mat_dau_la_o_rong(self, tmp_path):
        p = tmp_path / "a_metrics.csv"
        _ghi_csv(p, [[0, "", "", 0, 0, 0]])
        rows = rls.doc_cot(p)
        assert rows[0]["bbox"] == (0, 0, 0, 0)
        assert rows[0]["co_mask"] is False

    def test_thieu_cot_mask_area_khac_mat_dau(self, tmp_path):
        """CSV 11 cột cũ: KHÔNG có `mask_area` ⇒ `co_mask_area` phải là False (không phải 'mất dấu')."""
        p = tmp_path / "a_metrics.csv"
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["frame_idx", "center_x", "center_y", "bbox_w", "bbox_h"])
            w.writerow([0, 100, 240, 60, 80])
        rows = rls.doc_cot(p)
        assert rows[0]["co_mask_area"] is False
        assert rows[0]["co_mask"] is False


class TestReplay:
    def test_settle_0_an_toi_het_phien(self, tmp_path):
        """Tái lập hành vi CŨ: một cú nhảy ⇒ ẩn từ đó tới cuối, không có frame 'chưa xác minh'."""
        p = tmp_path / "a_metrics.csv"
        # 10 frame yên, frame 10 nhảy 300 px, rồi 30 frame yên
        _ghi_csv(p, _phien([100] * 10 + [400] + [400] * 30))
        rows = rls.doc_cot(p)
        out = rls.replay(rows, 0, (480, 640), **CU)
        assert out["fire"] == 1
        assert out["frame_an"] == 31               # 30 frame sau cú nhảy + chính frame nhảy
        assert out["frame_chua_xac_minh"] == 0

    def test_settle_8_ha_muc_nhung_khong_het_an(self, tmp_path):
        p = tmp_path / "a_metrics.csv"
        _ghi_csv(p, _phien([100] * 10 + [400] + [400] * 30))
        rows = rls.doc_cot(p)
        out = rls.replay(rows, 8, (480, 640), **CU)
        assert out["frame_chua_xac_minh"] > 0, "phải hạ mức sau 8 bước ổn định"
        assert out["frame_an"] > 0, "8 bước đầu vẫn phải ẨN (không hạ ngay)"
        assert out["frame_an"] + out["frame_chua_xac_minh"] == 31

    def test_mat_dau_khong_tinh_la_on_dinh(self, tmp_path):
        """Mask rỗng ⇒ không có gì để tin ⇒ KHÔNG hạ mức (đừng vẽ một vùng không tồn tại)."""
        p = tmp_path / "a_metrics.csv"
        _ghi_csv(p, _phien([100] * 10 + [400] + [400] * 30, lost_at=set(range(11, 41))))
        rows = rls.doc_cot(p)
        out = rls.replay(rows, 8, (480, 640), **CU)
        assert out["frame_an"] == 31
        assert out["frame_chua_xac_minh"] == 0

    def test_hai_luat_chay_tren_cung_du_lieu(self, tmp_path):
        p = tmp_path / "a_metrics.csv"
        _ghi_csv(p, _phien([100] * 10 + [400] + [400] * 30))
        rows = rls.doc_cot(p)
        cu = rls.replay(rows, 0, (480, 640), **CU)
        moi = rls.replay(rows, 8, (480, 640), **CU)
        assert cu["frame_an"] > moi["frame_an"], "settle phải GIẢM số frame mất hình"


class TestMain:
    def test_khong_co_csv_la_loi(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        assert rls.main(["--glob", "khong_co_*.csv"]) == 1
        assert "KHÔNG đo được" in capsys.readouterr().err

    def test_mau_so_chi_gom_phien_DO_DUOC(self, tmp_path, monkeypatch, capsys):
        """REVIEW 24-11 (P1-b): CSV cũ thiếu cột `mask_area` thì cổng KHÔNG THỂ bật (ô dựng lại rỗng).

        Đếm chúng vào mẫu số làm loãng tỉ lệ (38,3 % frame trong bộ 39 phiên) — đúng bẫy
        "0/None ≠ đã đo". Test: 1 phiên đo được (31 frame, ẩn 31) + 1 phiên KHÔNG đo được
        (1000 frame) ⇒ `pct_frame_an` phải là 100 %, KHÔNG phải 3 %.
        """
        _ghi_csv(tmp_path / "demoip_moi_metrics.csv",
                 _phien([100] * 10 + [400] + [400] * 30))
        with open(tmp_path / "demoip_cu_metrics.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["frame_idx", "center_x", "center_y", "bbox_w", "bbox_h"])
            for i in range(1000):
                w.writerow([i, 10, 10, 0, 0])
        out = tmp_path / "kq.json"
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        # tmp_path không phải repo git ⇒ phải giả `_git`, nếu không `git_loi` làm exit 1
        monkeypatch.setattr(rls, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        assert rls.main(["--glob", "demoip_*_metrics.csv", "--settle", "0,8",
                         "--round-trip", "0", "--tu-do", "0", "--out", str(out)]) == 0
        t = json.loads(out.read_text(encoding="utf-8"))["tong"][f"0|{DEFAULT_LOST_RESET_STREAK}"]
        assert t["so_phien_do_duoc"] == 1 and t["so_frame_do_duoc"] == 41
        assert t["so_phien_bo_qua"] == 1 and t["so_frame_bo_qua"] == 1000
        assert t["pct_frame_an"] == round(100.0 * 31 / 41, 2), \
            "mẫu số phải chỉ gồm phiên ĐO ĐƯỢC (không trộn 1000 frame không đo được)"

    def test_khong_phien_nao_do_duoc_la_loi(self, tmp_path, monkeypatch, capsys):
        """0 phiên đo được KHÔNG phải "0 lần báo" — phải exit 1."""
        with open(tmp_path / "demoip_cu_metrics.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["frame_idx", "center_x", "center_y", "bbox_w", "bbox_h"])
            w.writerow([0, 10, 10, 0, 0])
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(rls, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        assert rls.main(["--glob", "demoip_*_metrics.csv"]) == 1
        assert "KHÔNG phiên nào ĐO ĐƯỢC" in capsys.readouterr().err

    def test_git_hong_thi_exit_1_va_co_git_loi(self, tmp_path, monkeypatch, capsys):
        """REVIEW 24-11 (P2): git lỗi mà vẫn exit 0 ⇒ artifact trông "tái lập được" với rev None."""
        _ghi_csv(tmp_path / "demoip_x_metrics.csv",
                 _phien([100] * 10 + [400] + [400] * 30))
        out = tmp_path / "kq.json"
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(rls, "_git", lambda *a: None)
        assert rls.main(["--glob", "demoip_*_metrics.csv", "--out", str(out)]) == 1
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["git_rev"] is None and payload["git_loi"]
        assert "KHÔNG tái lập được" in capsys.readouterr().err

    def test_ghi_artifact_co_provenance(self, tmp_path, monkeypatch):
        _ghi_csv(tmp_path / "demoip_x_metrics.csv",
                 _phien([100] * 10 + [400] + [400] * 30))
        out = tmp_path / "kq.json"
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(rls, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        assert rls.main(["--glob", "demoip_*_metrics.csv", "--settle", "0,8",
                         "--round-trip", "0", "--tu-do", "0", "--out", str(out)]) == 0
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["settle_list"] == [0, 8]
        khoa = f"0|{DEFAULT_LOST_RESET_STREAK}"
        assert payload["lost_reset_list"] == [DEFAULT_LOST_RESET_STREAK]
        assert payload["reacq_grace_steps"] == DEFAULT_REACQ_GRACE_STEPS
        assert payload["tong"][khoa]["frame_an"] == 31
        assert payload["git_rev"] == "abc1234" and payload["git_loi"] is None
        assert payload["tong"][f"8|{DEFAULT_LOST_RESET_STREAK}"]["frame_chua_xac_minh"] > 0
        for k in ("git_rev", "git_dirty", "git_dirty_code", "lenh", "do_luc", "nguon", "frame_shape",
                  "lost_reset_list", "lost_reset_mac_dinh", "reacq_grace_steps",
                  "round_trip_steps", "tu_ve_do_steps", "khop_cau_hinh_ship"):
            assert k in payload, f"thiếu provenance `{k}` (AGENTS §6)"

    def test_settle_am_bi_tu_choi(self, monkeypatch):
        monkeypatch.setattr(rls, "REPO_ROOT", __import__("pathlib").Path("/tmp"))
        assert rls.main(["--settle", "0,-3"]) == 2


class TestCauHinhShip:
    """28-11: mặc định của script PHẢI là cấu hình ĐANG SHIP (`round_trip 2` · `tu-do 17`).

    Vì sao có: bản trước dựng `IdentityWatch` **thiếu cả hai núm** ⇒ artifact `2026-11-24` đo cấu
    hình `0/0` (không ai chạy) mà ba con số `7/7` · `4,24 %` · `16,20 %` vẫn được trích như số của hệ
    thật (plan `28-11-2026-cong-co-cong-nghi.md`). Test này canh đúng chỗ đó: bỏ núm khỏi `replay()`
    hoặc đổi mặc định ⇒ ĐỎ, không cần ai nhớ.
    """

    def _chay(self, tmp_path, monkeypatch, argv_them=()):
        _ghi_csv(tmp_path / "demoip_x_metrics.csv", _phien([100] * 10 + [400] + [400] * 30))
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(rls, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        out = tmp_path / "kq.json"
        assert rls.main(["--glob", "demoip_*_metrics.csv", "--settle", "8",
                         "--out", str(out), *argv_them]) == 0
        return json.loads(out.read_text(encoding="utf-8"))

    def test_mac_dinh_la_cau_hinh_ship(self, tmp_path, monkeypatch, capsys):
        """Không truyền cờ ⇒ phải là 2/17, và HÀNH VI phải đổi theo (không chỉ con số trong JSON)."""
        p = self._chay(tmp_path, monkeypatch)
        assert DEFAULT_ROUND_TRIP_STEPS == 2 and DEMOIP_TU_VE_DO_STEPS == 17
        assert p["round_trip_steps"] == DEFAULT_ROUND_TRIP_STEPS
        assert p["tu_ve_do_steps"] == DEMOIP_TU_VE_DO_STEPS
        assert p["khop_cau_hinh_ship"] is True
        assert p["cau_hinh_duong"] == "cli-demoip"
        # 41 frame (10 êm · nhảy · 30 êm): `tu_do=17` ⇒ ẨN 8 frame rồi CHƯA XÁC MINH 9, tổng 17 —
        # KHÔNG phải 31 (số của `tu_do=0`). Đây là chỗ bắt được "mặc định bị bỏ rơi".
        t = p["tong"][f"8|{DEFAULT_LOST_RESET_STREAK}"]
        assert t["frame_an"] == 8, t
        assert t["frame_an"] + t["frame_chua_xac_minh"] == 17, t
        assert "KHÔNG phải cấu hình đang ship" not in capsys.readouterr().out

    def test_tu_do_0_tai_lap_so_cu_va_co_canh_bao(self, tmp_path, monkeypatch, capsys):
        """`--tu-do 0 --round-trip 0` = tái lập số công bố cũ, và PHẢI in cảnh báo."""
        p = self._chay(tmp_path, monkeypatch, ("--round-trip", "0", "--tu-do", "0"))
        assert p["khop_cau_hinh_ship"] is False
        assert p["cau_hinh_duong"] == "khac"
        t = p["tong"][f"8|{DEFAULT_LOST_RESET_STREAK}"]
        assert t["frame_an"] + t["frame_chua_xac_minh"] == 31
        assert "KHÔNG khớp đường nào đang ship" in capsys.readouterr().out

    def test_ham_replay_cung_phai_co_mac_dinh_ship(self):
        """Canh cả HÀM (không chỉ `main`): nơi khác import `replay()` cũng không được rơi về 0/0."""
        import inspect

        sig = inspect.signature(rls.replay).parameters
        assert sig["round_trip_steps"].default == DEFAULT_ROUND_TRIP_STEPS
        assert sig["tu_ve_do_steps"].default == DEMOIP_TU_VE_DO_STEPS

    def test_chi_csv_da_commit_duoc_khai_trong_payload(self, tmp_path, monkeypatch):
        """P1 (review độc lập 28-11): lọc file CHƯA commit phải KHAI, không được im lặng.

        Nếu chỉ lọc mà không ghi `nguon_loc`/`so_csv_bi_loc` thì `lenh` trong artifact ghi glob đầy đủ
        trong khi pool nhỏ hơn ⇒ chạy lại ra số khác mà người đọc không biết vì sao.
        """
        import scripts.provenance_csv as P

        for ten in ("demoip_a_metrics.csv", "demoip_b_metrics.csv"):
            _ghi_csv(tmp_path / ten, _phien([100] * 10 + [400] + [400] * 30))
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(rls, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: {"demoip_a_metrics.csv"})
        # ticket #57: bộ lọc nay hỏi thêm `git status` (file đã commit mà ĐANG SỬA); trong `tmp_path`
        # không có repo nên phải stub, nếu không nó trả `git-loi` và test này đỏ vì lý do khác.
        monkeypatch.setattr(P, "_git_dang_sua", lambda root: set())
        out = tmp_path / "kq.json"
        assert rls.main(["--glob", "demoip_*_metrics.csv", "--settle", "8",
                         "--chi-csv-da-commit", "--out", str(out)]) == 0
        p = json.loads(out.read_text(encoding="utf-8"))
        assert p["nguon_loc"] == "git-ls-files"
        assert p["so_csv_bi_loc"] == 1
        assert p["ten_csv_bi_loc"] == ["demoip_b_metrics.csv"]
        assert p["nguon"] == ["demoip_a_metrics.csv"], "chỉ file đã commit được dùng"

    def test_chi_phien_tai_lap_dung_pool(self, tmp_path, monkeypatch):
        """`--chi-phien` (review vòng 4, P2): tái lập ĐÚNG pool của artifact cũ bằng MỘT lệnh.

        Claim "0/117 dòng lệch" mà lệnh ghi trong docs phải copy 39 CSV vào thư mục tạm là claim
        không chạy được ⇒ không ai kiểm lại. Cờ này lọc theo `phien` của artifact cũ.
        """
        import scripts.provenance_csv as P

        _ghi_csv(tmp_path / "demoip_a_metrics.csv", _phien([100] * 10 + [400] + [400] * 30))
        _ghi_csv(tmp_path / "demoip_b_metrics.csv", _phien([100] * 10 + [400] + [400] * 30))
        (tmp_path / "cu.json").write_text(
            json.dumps({"phien": [{"ten": "demoip_a_metrics.csv"}]}), encoding="utf-8")
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(rls, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        monkeypatch.setattr(P, "_git_ls_files",
                            lambda root: {"demoip_a_metrics.csv", "demoip_b_metrics.csv"})
        out = tmp_path / "kq.json"
        assert rls.main(["--glob", "demoip_*_metrics.csv", "--settle", "8",
                         "--chi-csv-da-commit", "--chi-phien", "cu.json", "--out", str(out)]) == 0
        p = json.loads(out.read_text(encoding="utf-8"))
        assert p["nguon"] == ["demoip_a_metrics.csv"]
        assert p["chi_phien"] == {"artifact": "cu.json", "giu": 1, "bo": 1}

    def test_chi_phien_khong_co_danh_sach_thi_tu_choi(self, tmp_path, monkeypatch):
        """Artifact không có `phien` ⇒ thoát 1, KHÔNG đo tiếp với pool đầy đủ (sẽ trông như khớp)."""
        _ghi_csv(tmp_path / "demoip_a_metrics.csv", _phien([100] * 10 + [400]))
        (tmp_path / "cu.json").write_text(json.dumps({"x": 1}), encoding="utf-8")
        monkeypatch.setattr(rls, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(rls, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        assert rls.main(["--glob", "demoip_*_metrics.csv", "--settle", "8",
                         "--chi-phien", "cu.json", "--out", str(tmp_path / "kq.json")]) == 1
