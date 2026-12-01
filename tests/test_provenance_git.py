"""`git_dirty_code` chỉ tính CODE — bỏ `data/` và `.scratch/`, MỘT định nghĩa duy nhất.

Vì sao có file này: 6 đường ghi artifact tự viết phép lọc riêng bằng `startswith("data/")`, nên chỉ
cần một ticket trong `.scratch/` (vùng nháp, AGENTS §8) là artifact ra `git_dirty_code = true` và số
đo bị dán nhãn "không tái lập được" một cách sai. Ticket:
`.scratch/provenance-scratch/ticket-4-cho-con-sot.md`.

Test chạy headless, không cần repo bẩn thật: mọi đường đều nhận chuỗi porcelain qua một hàm nhỏ nên
chỉ cần thay hàm đó.
"""

from __future__ import annotations

import types

import pytest

from src.provenance import BO_QUA, cac_duong, la_code_ban, mo_ta_bo_qua


class TestPhanLoai:
    def test_vung_bo_qua_va_mo_ta(self):
        assert BO_QUA == ("data/", ".scratch/")
        assert mo_ta_bo_qua() == ["data", ".scratch"]

    @pytest.mark.parametrize("porcelain, la_code", [
        ("", False),
        (" M src/api/live.py\n", True),
        ("?? src/api/adapters/moi.py\n", True),
        (" M data/watchdog_metrics.json\n", False),
        ("?? data/nhan/phien.jsonl\n", False),
        ("?? .scratch/cong-mat/ticket.md\n", False),
        (" M .scratch/cham_chai.py\n", False),
        ("?? data/sub/deep.json\n", False),
        ("?? .scratch/a/b/c.py\n", False),
        # path có khoảng trắng bị git bọc quote
        ('?? "data/a b.json"\n', False),
        ('?? "src/a b.py"\n', True),
        ('?? ".scratch/a b.md"\n', False),
        # rename: phải xét CẢ HAI đầu
        ("R  data/old.json -> src/new.py\n", True),
        ("R  src/old.py -> data/new.json\n", True),
        ("R  data/a.json -> data/b.json\n", False),
        ("R  .scratch/a.md -> .scratch/b.md\n", False),
        # nhiều dòng: một dòng code là đủ
        ("?? data/a.json\n?? .scratch/b.md\n M run\n", True),
        ("?? data/a.json\n?? .scratch/b.md\n", False),
        # Người gọi `.strip()` cả khối ⇒ DÒNG ĐẦU mất 1 ký tự. Bản cũ cắt cứng `dong[3:]` nên đọc ra
        # "ata/..." và báo "code bẩn" OAN (đo 03-12: artifact verifier ghi `git_dirty_code = true`
        # trên một cây chỉ bẩn ở `data/` + `.scratch/`).
        ("M data/a.json", False),
        ("M src/a.py", True),
        ("?? .scratch/a.md\nM data/a.json", False),
    ])
    def test_phan_loai(self, porcelain, la_code):
        assert la_code_ban(porcelain) is la_code

    def test_cac_duong_tach_rename_va_quote(self):
        assert cac_duong("R  data/a.json -> src/b.py") == ["data/a.json", "src/b.py"]
        assert cac_duong('?? "data/a b.json"') == ["data/a b.json"]
        assert cac_duong("") == []
        # Dòng đầu bị `.strip()` ăn mất dấu cách: vẫn phải ra ĐÚNG path (không phải "ata/...").
        assert cac_duong("M data/a.json") == ["data/a.json"]
        assert cac_duong("R data/a.json -> src/b.py") == ["data/a.json", "src/b.py"]


NHAP = "?? .scratch/cham_chai.py\n"
CODE = " M src/live_pipeline.py\n"


class TestBonDuongConSot:
    """Bốn đường từng chỉ loại `data/` (grep 29-11) nay hỏi `src/provenance`."""

    def test_bench_gpu_binh2(self, monkeypatch):
        import scripts.bench_gpu_binh2 as bench

        for porcelain, mong in ((NHAP, False), (CODE, True)):
            monkeypatch.setattr(bench, "_sh", lambda *a, _p=porcelain: (
                "abc1234" if "rev-parse" in a else _p))
            ra = bench._provenance()
            assert ra["git_dirty_code"] is mong
            assert ra["git_rev"] == "abc1234"
            assert ra["git_dirty_bo_qua"] == ["data", ".scratch"]

    def test_gt_noise(self, monkeypatch):
        import scripts.gt_noise as gt

        for porcelain, mong in ((NHAP, False), (CODE, True)):
            monkeypatch.setattr(gt, "_git", lambda *a, _p=porcelain: _p)
            assert gt._dirty_code() == (True, mong)

    def test_measure_hud_jitter(self, monkeypatch):
        import scripts.measure_hud_jitter as hud

        for porcelain, mong in ((NHAP, False), (CODE, True)):
            monkeypatch.setattr(hud, "_git", lambda *a, _p=porcelain: (
                _p if "status" in a else "abc1234"))
            assert hud._git_dirty_code() is mong

    def test_measure_watchdog(self):
        import scripts.measure_watchdog as measure

        for porcelain, mong in ((NHAP, False), (CODE, True)):
            assert measure._is_dirty_outside_data(porcelain) is mong

    def test_run_live(self, monkeypatch):
        import tools.run_live as rl

        gia = types.SimpleNamespace(returncode=0, stdout=NHAP)
        monkeypatch.setattr(rl.subprocess, "run", lambda *a, **k: gia)
        assert rl._git_dirty() == (True, False)

        gia.stdout = CODE
        assert rl._git_dirty() == (True, True)
