"""Test cho `scripts/provenance_csv.py` — bộ lọc "chỉ CSV đã commit".

Vì sao có (review độc lập 28-11, P1): artifact ghi `--glob data/demoip_*_metrics.csv` nhưng trước đây
chỉ dùng 48/68 file (20 file của phiên CHƯA commit) ⇒ chạy lại đúng lệnh đó ra pool khác (51 phiên thay
vì 31) mà artifact không nói gì. Hàm lọc phải **không im lặng**: trả cả số file bị loại và lý do.

Ticket #57 (29-11) thêm nửa còn lại: file **đã commit nhưng ĐANG BỊ SỬA** cũng phải bị loại, vì `lenh`
trong artifact sẽ mô tả một pool không tồn tại trên clone sạch — mà `git_dirty_code` bỏ qua `data/` nên
không có tín hiệu nào khác.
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
        monkeypatch.setattr(P, "_git_dang_sua", lambda root: set())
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
        """Nhánh `ValueError` của `relative_to` (file NGOÀI repo) phải bị loại khi BẬT lọc."""
        ngoai = Path(tmp_path.parent) / "ngoai_repo.csv"
        ngoai.write_text("x", encoding="utf-8")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: set())
        monkeypatch.setattr(P, "_git_dang_sua", lambda root: set())
        giu, bo, ghi_chu = P.loc_da_commit([ngoai], tmp_path)
        assert giu == [] and bo == [ngoai] and ghi_chu == "git-ls-files"


class TestLocDaCommitChiTiet:
    """Ticket #57 — file đã commit mà ĐANG SỬA phải bị loại và phải được KHAI riêng."""

    def test_file_dang_sua_bi_loai_va_khai(self, tmp_path, monkeypatch):
        a, b = tmp_path / "a.csv", tmp_path / "b.csv"
        a.write_text("x", encoding="utf-8")
        b.write_text("y", encoding="utf-8")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: {"a.csv", "b.csv"})
        monkeypatch.setattr(P, "_git_dang_sua", lambda root: {"a.csv"})
        d = P.loc_da_commit_chi_tiet([a, b], tmp_path)
        assert d["giu"] == [b], "file bị sửa tay KHÔNG được dùng để sinh số công bố"
        assert d["bo"] == [a] and d["sua"] == [a], "lý do loại phải tách khỏi 'chưa commit'"
        assert d["nguon_loc"] == "git-ls-files+dang-sua", (
            "nhãn chỉ ghi 'git-ls-files' làm người đọc tưởng không có phép lọc nào thêm")

    def test_khong_co_file_sua_thi_nhan_giu_nguyen(self, tmp_path, monkeypatch):
        a = tmp_path / "a.csv"
        a.write_text("x", encoding="utf-8")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: {"a.csv"})
        monkeypatch.setattr(P, "_git_dang_sua", lambda root: set())
        d = P.loc_da_commit_chi_tiet([a], tmp_path)
        assert d["giu"] == [a] and d["sua"] == [] and d["nguon_loc"] == "git-ls-files"

    def test_doc_git_status_hong_thi_khong_im_lang(self, tmp_path, monkeypatch):
        """Đọc được index mà KHÔNG đọc được `status` ⇒ phải khai `git-loi`, không được coi là 'sạch'."""
        a = tmp_path / "a.csv"
        a.write_text("x", encoding="utf-8")
        monkeypatch.setattr(P, "_git_ls_files", lambda root: {"a.csv"})
        monkeypatch.setattr(P, "_git_dang_sua", lambda root: None)
        d = P.loc_da_commit_chi_tiet([a], tmp_path)
        assert d["nguon_loc"] == "git-loi" and d["giu"] == [a] and d["sua"] == []

    def test_bat_false_khong_goi_git(self, tmp_path, monkeypatch):
        def no_git(_root):
            raise AssertionError("bat=False không được chạm git")

        monkeypatch.setattr(P, "_git_ls_files", no_git)
        monkeypatch.setattr(P, "_git_dang_sua", no_git)
        a = tmp_path / "a.csv"
        a.write_text("x", encoding="utf-8")
        d = P.loc_da_commit_chi_tiet([a], tmp_path, bat=False)
        assert d == {"giu": [a], "bo": [], "sua": [], "nguon_loc": "tat"}


class TestGitDangSua:
    """Bóc `git status --porcelain -z`: chỉ M/D/R là 'đang sửa'; `??` (chưa commit) KHÔNG tính."""

    @staticmethod
    def _fake(out):
        class R:
            stdout = out.encode("utf-8")

        def run(*_a, **_k):
            return R()

        return run

    def test_boc_dung_trang_thai(self, monkeypatch):
        monkeypatch.setattr(P.subprocess, "run", self._fake(
            " M data/a.csv\0?? data/chua_commit.csv\0D  data/b.csv\0MM data/c.csv\0"))
        assert P._git_dang_sua(Path(".")) == {"data/a.csv", "data/b.csv", "data/c.csv"}

    def test_rong_thi_tra_set_rong(self, monkeypatch):
        monkeypatch.setattr(P.subprocess, "run", self._fake(""))
        assert P._git_dang_sua(Path(".")) == set()

    def test_git_hong_tra_none(self, monkeypatch):
        import subprocess

        def no(_a, **_k):
            raise subprocess.SubprocessError("hỏng")

        monkeypatch.setattr(P.subprocess, "run", no)
        assert P._git_dang_sua(Path(".")) is None
