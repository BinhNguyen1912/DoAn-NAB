"""Gộp NHIỀU lượt chấm cổng MẶT (`scripts/cham_cong_mat.py`) thành MỘT artifact so sánh được.

Vì sao cần một script RIÊNG (30-11): câu hỏi "cổng bắt được bao nhiêu %" không trả lời được bằng một
lượt chạy — phải đặt cạnh nhau (a) cùng clip nhưng khác cấu hình (`--reid` / không), (b) cùng cấu hình
nhưng khác lần chạy (SAM 2 không tất định), (c) `moi_buoc 2` (runtime, nửa số bước là số DÁN LẠI) và
`moi_buoc 1` (chấm LUẬT). Gộp ở đây để mỗi dòng mang `lenh_rieng`/`do_luc_rieng`/`nguon_tep` — luật
provenance của AGENTS §6 (bài học 22-11: gộp artifact mà rơi provenance thì "cùng một lần chạy" là
lời nói suông).

Ví dụ:

    python scripts/gop_cong_mat_theo_buoc.py \
        --tep data/cong_mat_moi_2026-11-30_demoip-khong-reid_moi1_metrics.json \
        --tep data/cong_mat_moi_2026-11-30_demoip-khong-reid_moi2_metrics.json \
        --out data/cong_mat_theo_buoc_2026-11-30_metrics.json

Đọc thêm `--doi-chieu-tep/--doi-chieu-cau-hinh/--doi-chieu-trong-so` để in bảng đối chiếu "N bước ô phủ
mặt theo tiêu chí TRIỆU CHỨNG" vs "bước đạt LUẬT của cổng" (hai tiêu chí khác mẫu số — xem `docs/thuoc-do-bam-dung.md`).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from src.provenance import la_code_ban, mo_ta_bo_qua  # noqa: E402


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True,
                          check=True).stdout


def doc(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dong_tom_tat(d: dict, nguon: Path) -> dict:
    """Một lượt chấm → một DÒNG có đủ provenance riêng (không dựa vào phần đầu file)."""
    t = d["tom_tat"]
    return {
        "cau_hinh": d.get("cau_hinh"),
        "moi_buoc": t["moi_buoc"],
        "csv": d.get("csv"),
        "csv_trong_git": d.get("csv_trong_git"),
        "clip": d.get("clip"),
        "clip_trong_git": d.get("clip_trong_git"),
        "buoc": t["buoc"],
        "da_cham": t["so_buoc_da_cham"],
        "so_buoc_mat_moi": t["so_buoc_mat_moi"],
        "so_buoc_mat_dan_lai": t["so_buoc_mat_dan_lai"],
        "dat_tho_n": t["dat_tho_n"],
        "dat_tho_moi_n": t["dat_tho_moi_n"],
        "bam_mat_n": t["bam_mat_n"],
        "bam_mat_moi_n": t["bam_mat_moi_n"],
        "bam_mat_buoc": t["bam_mat_buoc"],
        "bam_mat_doan": t["bam_mat_doan"],
        "bam_mat_doan_dai": t["bam_mat_doan_dai"],
        "bam_mat_pct": t["bam_mat_pct"],
        "duong_cong_chua": t["duong_cong_chua"],
        "cong_ms_trung_binh": t["cong_ms_trung_binh"],
        "nguon_tep": str(nguon),
        "lenh_rieng": d.get("lenh", ""),
        "do_luc_rieng": d.get("do_luc"),
        "git_rev_rieng": d.get("git_rev"),
        "git_dirty_code_rieng": d.get("git_dirty_code"),
    }


def doi_chieu(chi_tiet: list[dict], buoc_trieu_chung: list[int], nguong_phu: float,
              nguong_chua: float) -> dict:
    """Bảng "bước ô phủ mặt (tiêu chí TRIỆU CHỨNG)" vs "bước đạt LUẬT của cổng". HÀM THUẦN."""
    theo_buoc = {c["buoc"]: c for c in chi_tiet}

    def dat(b):
        c = theo_buoc.get(b)
        if not c or not c["da_cham"] or not c["tam"]:
            return False
        return c["phu"] >= nguong_phu and c["chua"] >= nguong_chua

    dat_all = sorted(b for b in theo_buoc if dat(b))
    trong = [b for b in buoc_trieu_chung if dat(b)]
    le = sorted(b for b in dat_all if not (dat(b - 1) or dat(b + 1)))
    an = sorted(c["buoc"] for c in chi_tiet if c["bam_mat"])
    return {
        "buoc_o_phu_mat_n": len(buoc_trieu_chung),
        "dat_luat_cong": dat_all,
        "dat_luat_cong_n": len(dat_all),
        "dat_luat_trong_trieu_chung_n": len(trong),
        "bi_tieu_chi_chan_n": len(buoc_trieu_chung) - len(trong),
        "dat_luat_le_tung_buoc": le,
        "cong_an": an,
        "dat_luat_ma_khong_an": sorted(set(dat_all) - set(an)),
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Gộp nhiều artifact chấm cổng MẶT thành một bảng so sánh")
    p.add_argument("--tep", action="append", required=True,
                   help="artifact của `cham_cong_mat.py` (lặp lại được, mỗi lượt 1 lần)")
    p.add_argument("--out", required=True)
    p.add_argument("--ghi-de", dest="ghi_de", action="store_true",
                   help="cho phép ghi đè file đã tồn tại (mặc định TỪ CHỐI)")
    p.add_argument("--doi-chieu-tep", default="",
                   help="artifact chứa danh sách bước ô phủ mặt (vd `data/clip_test_binh_chai_tim_*.json`)")
    p.add_argument("--doi-chieu-cau-hinh", default="",
                   help="dòng `cau_hinh` trong `--doi-chieu-tep` để lấy `buoc_o_phu_mat_50`")
    p.add_argument("--doi-chieu-chi-tiet", default="",
                   help="artifact cung cấp `chi_tiet` cho bảng đối chiếu (mặc định: `--tep` đầu tiên)")
    p.add_argument("--nguong-phu", type=float, default=0.5)
    p.add_argument("--nguong-chua", type=float, default=0.6)
    a = p.parse_args(argv)

    out = Path(a.out)
    if out.exists() and not a.ghi_de:
        print(f"[LOI] {out} đã tồn tại — ghi đè artifact công bố phải nói rõ: thêm `--ghi-de`",
              file=sys.stderr)
        return 2

    dong, chi_tiet = [], None
    if a.doi_chieu_chi_tiet and a.doi_chieu_chi_tiet not in a.tep:
        print(f"[CANH BAO] --doi-chieu-chi-tiet {a.doi_chieu_chi_tiet} không nằm trong --tep ⇒ "
              "bảng đối chiếu sẽ tính từ lượt KHÁC với ý định (cố ý thì bỏ qua cảnh báo này)",
              file=sys.stderr)
    for tep in a.tep:
        path = Path(tep)
        if not path.exists():
            print(f"[LOI] không thấy {path}", file=sys.stderr)
            return 2
        d = doc(path)
        if "tom_tat" not in d:
            # Artifact của `scripts/do_hieu_qua_cong_mat.py` dùng khoá `tong` + `chi_tiet` theo lược đồ
            # KHÁC (khoá mỗi bước `phu_mat`/`mat_moi` thay vì `phu`/`moi`) ⇒ gộp nhầm sẽ ra số sai lặng lẽ.
            print(f"[LOI] {path} không phải artifact của `scripts/cham_cong_mat.py` "
                  "(thiếu khoá `tom_tat`) — script này KHÔNG đọc được lược đồ của "
                  "`do_hieu_qua_cong_mat.py`", file=sys.stderr)
            return 2
        dong.append(dong_tom_tat(d, path))
        if chi_tiet is None or path.as_posix() == a.doi_chieu_chi_tiet:
            chi_tiet = d.get("chi_tiet")

    bang = None
    if a.doi_chieu_tep:
        src = doc(Path(a.doi_chieu_tep))
        dong_nguon = next((r for r in src.get("lan_chay", []) if r.get("cau_hinh") == a.doi_chieu_cau_hinh),
                          None)
        if dong_nguon is None or chi_tiet is None:
            print("[CANH BAO] thiếu dòng đối chiếu hoặc `chi_tiet` ⇒ KHÔNG in bảng đối chiếu",
                  file=sys.stderr)
        else:
            bang = doi_chieu(chi_tiet, dong_nguon.get("buoc_o_phu_mat_50") or [],
                             a.nguong_phu, a.nguong_chua)
            bang["nguon"] = f"{a.doi_chieu_tep} · dòng {a.doi_chieu_cau_hinh}"

    porcelain = _git("status", "--porcelain")
    payload = {
        "schema": 2,   # 2 (30-11): mỗi dòng thêm nguon_tep/do_luc_rieng/git_rev_rieng/clip_trong_git
        "cau_hoi": ("cổng MẶT ẩn bao nhiêu bước, và con số 'bỏ sót N/M bước ô phủ mặt' là lỗi LUẬT, "
                    "lỗi TIÊU CHÍ (mẫu số/ngưỡng khác nhau) hay artefact mặt DÁN LẠI (`moi_buoc`)"),
        "cach_cham": ("replay CHÍNH `src.face_guard.CongMat` trên CSV đã chạy + clip, nối trạng thái y "
                      "`src/smooth_display.py` (`chon()` một lần; mask rỗng ⇒ `kiem(None)`); không nạp SAM 2"),
        "nguong_cong": {"phu": a.nguong_phu, "chua": a.nguong_chua},
        "lan_chay": dong,
        "doi_chieu": bang,
        "gioi_han": [
            "Mọi lượt là CÙNG một clip/ô chọn ⇒ không phải tỉ lệ của hệ.",
            "`moi_buoc = 2` ⇒ nửa số bước là số DÁN LẠI; chỉ dòng `moi_buoc = 1` dùng để chấm LUẬT.",
            "`clip_trong_git = false` nghĩa là clone sạch KHÔNG tái lập được dù `git_dirty_code = false`.",
            "`chua` (phần MẶT trong ô) KHÁC `buoc_o_phu_mat_50` của `cham_o_tren_chai.py` (∩/diện tích MẶT).",
        ],
        "git_rev": _git("rev-parse", "--short", "HEAD").strip(),
        "git_dirty": bool(porcelain.strip()),
        "git_dirty_code": la_code_ban(porcelain),
        "git_dirty_bo_qua": mo_ta_bo_qua(),
        "lenh": " ".join(["python"] + sys.argv),
        "do_luc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "loadavg_1m": __import__("os").getloadavg()[0] if hasattr(__import__("os"), "getloadavg") else None,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"→ {out}  git_rev={payload['git_rev']} dirty_code={payload['git_dirty_code']}")
    for d in dong:
        print(f"  {str(d['cau_hinh']):<20} moi_buoc {d['moi_buoc']}  đã chấm {d['da_cham']:>4}"
              f"  tươi {d['so_buoc_mat_moi']:>4}  dán lại {d['so_buoc_mat_dan_lai']:>4}"
              f"  đạt thô {d['dat_tho_n']:>3}  ẨN {d['bam_mat_n']:>2} ({d['bam_mat_pct']:>5} %)"
              f"  đoạn {d['bam_mat_doan_dai']}")
    if bang:
        print(f"\nbước ô phủ mặt (tiêu chí TRIỆU CHỨNG) = {bang['buoc_o_phu_mat_n']}"
              f" · đạt LUẬT cổng = {bang['dat_luat_cong_n']} {bang['dat_luat_cong']}"
              f" · trong đó chỉ {bang['dat_luat_trong_trieu_chung_n']} nằm trong bộ triệu chứng"
              f" (bị tiêu chí chặn {bang['bi_tieu_chi_chan_n']})")
        print(f"đạt luật mà KHÔNG ẩn: {bang['dat_luat_ma_khong_an']}"
              f" (lẻ từng bước: {bang['dat_luat_le_tung_buoc']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
