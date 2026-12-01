"""Artifact `chi_phi_bi_vu` phải KHỚP CSV đã commit — số suy ra không được trôi khỏi nguồn.

Vì sao: `search_mean_ms`, `search_mean_ms_dinh_nghia_cu` và chi phí từng nhánh đều là số **suy ra**
từ CSV. Review vòng 5 (P2) chỉ ra bản đầu để script dựng trong `.scratch/` + CSV trong thư mục bị
gitignore ⇒ không ai kiểm lại được. Nay CSV đã commit và có script `scripts/gop_chi_phi_bi_vu.py`;
test này khoá hai điều: (a) dựng lại ra ĐÚNG file đã commit; (b) các thành phần cộng lại khớp tổng.
"""
import json
from pathlib import Path

from scripts import gop_chi_phi_bi_vu as G


def test_dung_lai_ra_dung_artifact_da_commit(tmp_path):
    out = tmp_path / "lai.json"
    assert G.main(["--out", str(out)]) == 0
    lai = json.loads(out.read_text(encoding="utf-8"))
    da_commit = json.loads(Path(G.OUT).read_text(encoding="utf-8"))
    # So TOÀN BỘ payload, không chỉ `chi_tiet`/`tom_tat`: review vòng 6 (P2) chỉ ra rằng khi chỉ so
    # 2 khoá thì `canh_bao`/`dinh_chinh` trôi tự do — và đúng chuyện đó đã xảy ra: câu "engine đo
    # bằng `time.time()`" sống sót qua commit đổi sang `perf_counter()` mà test vẫn xanh.
    assert lai == da_commit, (
        "artifact đã commit KHÔNG khớp CSV đã commit — chạy lại `python scripts/gop_chi_phi_bi_vu.py`")


def test_cac_thanh_phan_cong_lai_khop_tong():
    d = json.loads(Path(G.OUT).read_text(encoding="utf-8"))
    for r in d["chi_tiet"]:
        assert r["chi_phi_bi_vu"]["n"] + r["chi_phi_tim_khac"]["n"] == r["search_n"], (
            f"lan{r['lan']}: hai nhóm phải phủ đúng mẫu của `search_n`")
        assert r["search_n"] <= r["so_dong_csv"]
        assert r["chi_phi_bi_vu"]["n"] > 0, "mẫu rỗng thì cả artifact vô nghĩa"


def test_provenance_la_bool_va_co_do_luc():
    """P0 review vòng 5: `git_dirty_code` cấp file từng là LIST ⇒ `--nghiem` đỏ."""
    d = json.loads(Path(G.OUT).read_text(encoding="utf-8"))
    assert isinstance(d["git_dirty_code"], bool)
    assert isinstance(d["git_dirty"], bool)
    assert d["do_luc"], "thiếu mốc thời gian cấp file"
    assert d["git_rev"], "thiếu rev cấp file"
