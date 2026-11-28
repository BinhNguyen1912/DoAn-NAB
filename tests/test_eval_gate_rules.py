"""Test cho `scripts/eval_gate_rules.py` — bảng luật của cổng nghi (KHÔNG model).

Vì sao có (review độc lập 28-11, P2): thay đổi 28-11 sửa đúng trong file này (`chay`, `khop_nhan`,
`main`) nhưng **không** có test nào canh ⇒ gỡ hai tham số ra là xanh lại, đúng đường tái phát của lỗi
"số đo của cấu hình không ai chạy" (plan `28-11-2026-cong-co-cong-nghi.md`).
"""
import inspect

import scripts.eval_gate_rules as E
from src.identity_guard import (
    DEFAULT_ROUND_TRIP_STEPS,
    DEMOIP_TU_VE_DO_STEPS,
    duong_dung_cua_cong,
)


def _rows(nhay_o=10, n=41):
    """Chuỗi frame giả: 10 bước êm @cx=100, bước 10 nhảy 300 px, rồi 30 bước êm @cx=400."""
    out = []
    for i in range(n):
        cx = 100 if i < nhay_o else 400
        out.append({"frame_idx": i, "bbox": (cx - 30, 200, cx + 30, 280), "dt": 0.2,
                    "mask_area": 5000.0})
    return out


class TestMacDinhCauHinhShip:
    def test_chay_va_khop_nhan_co_mac_dinh_ship(self):
        """Hai núm phải có MẶC ĐỊNH = cấu hình ship, ở cả hai hàm dựng `IdentityWatch`."""
        for ten in ("chay", "khop_nhan"):
            p = inspect.signature(getattr(E, ten)).parameters
            assert p["round_trip_steps"].default == DEFAULT_ROUND_TRIP_STEPS, ten
            assert p["tu_ve_do_steps"].default == DEMOIP_TU_VE_DO_STEPS, ten

    def test_hai_num_that_su_doi_hanh_vi(self):
        """Không chỉ là con số trong chữ ký: `tu_do=17` phải kết thúc đợt nghi sớm hơn hẳn."""
        rows = _rows()
        ship = E.chay(rows, "hien_tai")
        cu = E.chay(rows, "hien_tai", round_trip_steps=0, tu_ve_do_steps=0)
        assert ship["frame_an"] + ship["frame_chua_xac_minh"] == 17, ship
        assert cu["frame_an"] + cu["frame_chua_xac_minh"] == 31, cu
        assert ship["frame_chua_xac_minh"] < cu["frame_chua_xac_minh"]

    def test_bang_luat_khong_doi_thu_tu_recall(self):
        """Bất biến phải giữ khi đổi cấu hình: `hien_tai` báo, `chi_khi_cham_600` gần như không báo."""
        rows = _rows()
        assert E.chay(rows, "hien_tai")["fire"] == 1
        assert E.chay(rows, "chi_khi_cham_600")["fire"] <= 1


class TestCauHinhDuong:
    """Một boolean "đang ship" trả lời cho HAI đường là nhãn sai (review 28-11, P2)."""

    def test_hai_duong_ship(self):
        assert duong_dung_cua_cong(DEFAULT_ROUND_TRIP_STEPS, DEMOIP_TU_VE_DO_STEPS) == "cli-demoip"
        assert duong_dung_cua_cong(DEFAULT_ROUND_TRIP_STEPS, 0) == "khong-tu-do"
        assert duong_dung_cua_cong(0, 0) == "khac"
        assert duong_dung_cua_cong(DEFAULT_ROUND_TRIP_STEPS, 5) == "khac"

    def test_duong_web_khong_bi_bao_la_khac_duong_ship(self, capsys, tmp_path, monkeypatch):
        """`--tu-do 0` = cấu hình WEB thật ⇒ được phép trích, chỉ phải NÓI RÕ đường."""
        monkeypatch.setattr(E, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(E, "_git", lambda *a: "abc1234" if a[:1] == ("rev-parse",) else "")
        monkeypatch.setattr(E, "loc_da_commit_chi_tiet",
                            lambda paths, root, bat=True: {"giu": list(paths), "bo": [], "sua": [],
                                                           "nguon_loc": "tat"})
        csv_path = tmp_path / "data"
        csv_path.mkdir()
        _ghi_csv(csv_path / "demoip_x_metrics.csv")
        out = tmp_path / "kq.json"
        assert E.main(["--tu-do", "0", "--round-trip", "2", "--out", str(out)]) == 0
        payload = __import__("json").loads(out.read_text(encoding="utf-8"))
        assert payload["cau_hinh_duong"] == "khong-tu-do"
        assert payload["khop_cau_hinh_ship"] is False
        noi_dung = capsys.readouterr().out
        assert "KHÔNG khớp đường nào đang ship" not in noi_dung
        assert "KHÔNG dùng `--tu-do`" in noi_dung


def _ghi_csv(path):
    """1 phiên tối thiểu để `doc_cot` đọc được (đủ cột + 1 cú nhảy)."""
    import csv

    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["frame_idx", "center_x", "center_y", "bbox_w", "bbox_h", "mask_area",
                    "latency_ms"])
        for i in range(20):
            cx = 100 if i < 5 else 400
            w.writerow([i, cx, 240, 60, 80, 5000, 150])
