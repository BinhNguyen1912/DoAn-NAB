"""Test cho `scripts/provenance_csv.py` — bộ lọc "chỉ CSV đã commit".

Vì sao có (review độc lập 28-11, P1): artifact ghi `--glob data/demoip_*_metrics.csv` nhưng trước đây
chỉ dùng 48/68 file (20 file của phiên CHƯA commit) ⇒ chạy lại đúng lệnh đó ra pool khác (51 phiên thay
vì 31) mà artifact không nói gì. Hàm lọc phải **không im lặng**: trả cả số file bị loại và lý do.
"""
from pathlib import Path

import scripts.provenance_csv as P


class TestLocDaCommit:
    def test_tat_thi_giu_nguyen(self, tmp_path):
        a, b = tmp_path / "a.csv", tmp_path / "b.csv"
        a.write_text("x", encoding="utf-8")
        b.write_text("y", encoding="utf-8")
        giu, bo, ghi_chu = P.loc_da_commit([a, b], tmp_path, bat=False)
        assert (giu, bo, ghi_chu) == ([a, b], [], "tat")

    def test_loc_theo_git(self, tmp_path, monkeypatch):
        a, b = tmp_path / "a.csv", tmp_path / "b.csv"
        a.write_text("x", encoding="utf-8")
        b.write_text("y", encoding="utf-8")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: {"a.csv"})
        giu, bo, ghi_chu = P.loc_da_commit([a, b], tmp_path)
        assert giu == [a], "file đã commit phải được giữ"
        assert bo == [b], "file chưa commit phải bị loại (và caller phải khai số này)"
        assert ghi_chu == "git-ls-files"

    def test_git_hong_thi_giu_nguyen_va_khai_loi(self, tmp_path, monkeypatch):
        """`git` hỏng KHÔNG được coi là "đã lọc" (0 file bị loại = khẳng định sai)."""
        a = tmp_path / "a.csv"
        a.write_text("x", encoding="utf-8")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: None)
        giu, bo, ghi_chu = P.loc_da_commit([a], tmp_path)
        assert giu == [a] and bo == [] and ghi_chu == "git-loi"

    def test_duong_dan_ngoai_repo_coi_nhu_chua_commit(self, tmp_path, monkeypatch):
        """Nhánh `ValueError` của `relative_to` (file NGOÀI repo) phải bị loại khi BẬT lọc.

        Test cũ chỉ gọi `bat=False` ⇒ return sớm, không chạm nhánh này (review 28-11, P3).
        """
        ngoai = Path(tmp_path.parent) / "ngoai_repo.csv"
        ngoai.write_text("x", encoding="utf-8")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: set())
        giu, bo, ghi_chu = P.loc_da_commit([ngoai], tmp_path)
        assert giu == [] and bo == [ngoai] and ghi_chu == "git-ls-files"
