#!/usr/bin/env python3
"""Đo re-ID DÀI HẠN trên một phiên ĐÃ CHẠY: phục hồi sau khi vật rời khung, nhận lại SAI, độ trễ.

Vì sao cần script này (Phase 5, 30-11): repo chưa có thước đo nào cho kịch bản "vật rời khung rồi
vào lại". `measure_live_relay` chỉ kiểm đường ống (`ket_qua = true` **không** nói bám đúng),
`drift_iou`/`stability` là độ tự nhất quán, `mIoU` thì cần GT mask mà clip test-binh không có.
Ba đại lượng dưới đây tính được từ chính CSV `--metrics-csv` của phiên đã chạy, KHÔNG nạp model:

  - `nhan_lai_sai_trong_vang` — `reacquired = 1` trong lúc VẮNG vật ⇒ nhận bừa (tệ nhất: mask rơi
    lên nền/mặt). Đây là chỉ số ÂM: càng thấp càng tốt.
  - `phuc_hoi_thanh_cong` + `phuc_hoi_ms` — sau khi vật về, mất bao nhiêu bước / bao nhiêu ms mới
    có mask thật (`mask_area > 0` và `state = tracking`).
  - `so_lan_nhan_lai` — mỗi lần nhận lại là một lần KHỞI TẠO LẠI danh tính ⇒ chỉ báo ID switch,
    KHÔNG phải số ID switch thật (muốn thật thì phải có nhãn người, xem `tools/label_ui.py`).

Cửa sổ VẮNG suy từ chính CSV (`mask_area == 0` liên tiếp ≥ `--min-vang` bước) để không phải gán
tay — và vì nhãn tay trên clip này chưa có. `--vang A:B[,C:D]` để chỉ định tường minh khi cần.

Cách dùng:
    python scripts/benchmark_reid_longterm.py --csv data/tmp_testbinh/lt_moi_metrics.csv \
        --out data/reid_longterm_2026-11-30_metrics.json
"""

from __future__ import annotations

import argparse
import csv
import json
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO))

from src.provenance import la_code_ban, mo_ta_bo_qua  # noqa: E402

SCHEMA = 1
# Số bước mặc định để chờ vật bám lại sau khi nó về (30 bước ≈ 5–8 s ở nhịp VOS 4–6 bước/s).
CHO_BUOC = 30
# Độ dài tối thiểu của một đoạn vắng coi là "vật đã ra khỏi khung" (1–2 bước rỗng chỉ là nhấp nháy).
MIN_VANG = 10


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def ghi_provenance() -> dict:
    """`git_rev` + `git_dirty_code` (bool, bỏ `data/` + `.scratch/` — AGENTS §6).

    Đây là provenance của **cây HARNESS**, không phải của cây đã sinh ra CSV. Với bảng so
    trước/sau thì con số phải quy về rev của chính lượt chạy ⇒ `provenance_cua_csv()` lo phần đó.
    `_git` lỗi (chạy ngoài repo) không được giết phép đo: ghi `None` + lý do.
    """
    try:
        porcelain = _git("status", "--porcelain")
        return {
            "git_rev": _git("rev-parse", "--short", "HEAD").strip(),
            "git_dirty": bool(porcelain.strip()),
            "git_dirty_code": la_code_ban(porcelain),
            "git_dirty_bo_qua": mo_ta_bo_qua(),
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"git_rev": None, "git_dirty": None, "git_dirty_code": None,
                "git_loi": f"{type(exc).__name__}: {exc}"}


def provenance_cua_csv(path: Path) -> dict:
    """`git_rev`/`git_dirty_code` của CÂY ĐÃ SINH RA CSV, đọc từ `<stem>_run_info.json`.

    Vì sao phải có (review 30-11, P2): artifact before/after ghi `git_rev` của **cây chạy harness**
    cho CẢ HAI lượt, trong khi mã sinh ra hai CSV là hai rev khác nhau ⇒ cột nào của rev nào không
    truy được. Không có `run_info` cạnh CSV (vd CSV cũ) thì trả `{}` — im lặng, KHÔNG bịa rev.
    """
    ten = path.name
    ung_vien = []
    if ten.endswith("_metrics.csv"):
        ung_vien.append(path.with_name(ten[: -len("_metrics.csv")] + "_run_info.json"))
    ung_vien.append(path.with_name(path.stem + "_run_info.json"))
    for c in ung_vien:
        if not c.exists():
            continue
        try:
            d = json.loads(c.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return {"run_info": str(c),
                "git_rev_csv": d.get("git_rev"),
                "git_dirty_code_csv": d.get("git_dirty_code")}
    return {}


def _f(v, mac_dinh=float("nan")) -> float:
    try:
        if v is None or str(v).strip() == "":
            return mac_dinh
        return float(v)
    except (TypeError, ValueError):
        return mac_dinh


def doc_csv(path: Path) -> list:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def tim_cua_so_vang(rows: list, min_vang: int = MIN_VANG) -> list:
    """Các đoạn `mask_area == 0` liên tiếp ≥ `min_vang` bước ⇒ `[(dau, cuoi), …]` (bao gồm 2 đầu)."""
    cua_so, dau = [], None
    for i, r in enumerate(rows):
        rong = _f(r.get("mask_area"), 0.0) <= 0.0
        if rong and dau is None:
            dau = i
        elif not rong and dau is not None:
            if i - dau >= min_vang:
                cua_so.append((dau, i - 1))
            dau = None
    if dau is not None and len(rows) - dau >= min_vang:
        cua_so.append((dau, len(rows) - 1))
    return cua_so


def _trung_binh(xs: list) -> float | None:
    return sum(xs) / len(xs) if xs else None


def _frame_ids(rows: list):
    """Danh sách `frame_idx` (int) của từng dòng nếu MỌI dòng đều đọc được, ngược lại `None`."""
    ids = []
    for r in rows:
        try:
            ids.append(int(float(r.get("frame_idx"))))
        except (TypeError, ValueError):
            return None
    return ids


def cua_so_theo_frame(rows: list, cua_so_frame: list) -> list:
    """`[(a, b), …]` theo **số frame video** → `[(dòng_đầu, dòng_cuối), …]` theo **chỉ số DÒNG**.

    Danh tính của một bước là chỉ số DÒNG (`buoc`), `frame_idx` lặp là hợp lệ trên nguồn file
    (AGENTS §6) — nhưng `--vang`/GT mask thì người ta viết bằng **số frame**. Hai thứ chỉ trùng nhau
    ở đường headless; trên đường `--smooth` dòng bị bỏ publish là chuyện đã đo (`buoc_seq_lech`,
    `smooth_display.py`) ⇒ cửa sổ lệch âm thầm mà artifact vẫn ra số (review 30-11, P2).
    Không có cột `frame_idx` (CSV cũ) ⇒ giữ nguyên chỉ số dòng và tự khai ở `cua_so_theo`.
    """
    ids = _frame_ids(rows)
    if ids is None:
        ra = []
        for a, b in cua_so_frame:
            a, b = int(a), int(b)
            if a > len(rows) - 1 or b < 0:
                continue            # cửa sổ nằm ngoài dữ liệu ⇒ BỎ, để nơi gọi báo lỗi
            ra.append((max(0, a), min(len(rows) - 1, b)))
        return _gop_cua_so(ra)
    ra = []
    for a, b in cua_so_frame:
        dong = [i for i, fid in enumerate(ids) if int(a) <= fid <= int(b)]
        if dong:
            ra.append((dong[0], dong[-1]))
    return _gop_cua_so(ra)


def _gop_cua_so(cua_so: list) -> list:
    """Gộp các cửa sổ CHỒNG NHAU thành một — nếu không, `so_buoc_vang` đếm TRÙNG.

    Đo 30-11 (review vòng 2, P2): `--vang 100:200,150:250` cho `so_buoc_vang = 19` trong khi đoạn
    vắng thật là **12** ⇒ `ti_le_nhan_lai_sai` chia sai mẫu số mà vẫn exit 0, không cảnh báo.
    """
    ra: list = []
    for a, b in sorted((int(x), int(y)) for x, y in cua_so):
        if ra and a <= ra[-1][1]:
            ra[-1] = (ra[-1][0], max(ra[-1][1], b))
        else:
            ra.append((a, b))
    return ra


def _tb_do_duoc(rows: list, cot: str):
    """`(trung bình, n)` trên các dòng CÓ GIÁ TRỊ của `cot`; dòng TRỐNG không bị tính là 0.

    Vì sao (review 30-11, P2): dòng TRACKING để trống `cand_sinh_n`/`cand_n` (chỉ bước TÌM LẠI mới
    có số). Lấy trung bình trên mọi dòng thì ô trống thành 0 và artifact báo `cand_sinh_n_tb = 4,57`
    trong khi trung bình trên đúng các dòng có đo là **20,00** — đúng bẫy "0/None ≠ đã đo".
    """
    gia_tri = []
    for r in rows:
        v = r.get(cot)
        if v is None or str(v).strip() == "":
            continue
        f = _f(v)
        if f != f:                      # NaN
            continue
        gia_tri.append(f)
    return (_trung_binh(gia_tri), len(gia_tri))


def tinh(rows: list, cua_so_vang: list, cho_buoc: int = CHO_BUOC) -> dict:
    """Tính các chỉ số dài hạn từ danh sách dòng CSV (mỗi dòng = MỘT bước VOS)."""
    nhan_lai = [i for i, r in enumerate(rows) if _f(r.get("reacquired"), 0.0) >= 1.0]
    sai, chi_tiet = 0, []
    for dau, cuoi in cua_so_vang:
        sai_vang = sum(1 for i in nhan_lai if dau <= i <= cuoi)
        sai += sai_vang
        # Vật về ở `cuoi + 1`: tìm bước đầu tiên có mask thật trong `cho_buoc` bước kế tiếp.
        phuc_hoi_buoc, phuc_hoi_ms, ok = None, None, False
        for j in range(cuoi + 1, min(len(rows), cuoi + 1 + cho_buoc)):
            if (_f(rows[j].get("mask_area"), 0.0) > 0.0
                    and str(rows[j].get("state", "")).strip() == "tracking"):
                phuc_hoi_buoc = j - cuoi
                phuc_hoi_ms = sum(_f(rows[k].get("latency_ms"), 0.0) for k in range(cuoi + 1, j + 1))
                ok = True
                break
        chi_tiet.append({
            "vang_buoc": [dau, cuoi],
            "dai": cuoi - dau + 1,
            "nhan_lai_sai": sai_vang,
            "phuc_hoi_ok": ok,
            "phuc_hoi_buoc": phuc_hoi_buoc,
            "phuc_hoi_ms": None if phuc_hoi_ms is None else round(phuc_hoi_ms, 1),
        })

    so_buoc_vang = sum(c[1] - c[0] + 1 for c in cua_so_vang)
    # ĐƠN VỊ: mọi đại lượng "bước" ở đây đếm **DÒNG CSV** (một dòng = một bước VOS), còn cửa sổ
    # `--vang` của người dùng viết bằng **SỐ FRAME**. Hai thứ chỉ trùng nhau khi nguồn file phát đủ
    # frame (đường `--smooth` BỎ dòng — `buoc_seq_lech`). Vì thế artifact phải tự khai đơn vị và,
    # khi có `frame_idx`, phải nói thêm độ dài cửa sổ theo FRAME.
    ids = _frame_ids(rows)
    so_frame_vang = None
    if ids is not None:
        so_frame_vang = 0
        for dau, cuoi in cua_so_vang:
            so_frame_vang += ids[cuoi] - ids[dau] + 1
    diem = [_f(rows[i].get("reid_score"), -1.0) for i in nhan_lai]
    diem = [d for d in diem if d >= 0.0]
    verify = [_f(r.get("verify_cos"), -1.0) for r in rows]
    verify = [v for v in verify if v >= 0.0]
    cand_sinh_tb, cand_sinh_n = _tb_do_duoc(rows, "cand_sinh_n")
    cand_tb, cand_n = _tb_do_duoc(rows, "cand_n")
    phuc_hoi_ok = [c["phuc_hoi_ok"] for c in chi_tiet]
    return {
        "so_buoc": len(rows),
        "so_buoc_mat_dau": sum(1 for r in rows
                               if _f(r.get("lost"), 0.0) >= 1.0
                               or str(r.get("state", "")).strip() in ("lost", "reacquiring")),
        "so_lan_nhan_lai": len(nhan_lai),
        "so_cua_so_vang": len(cua_so_vang),
        "so_buoc_vang": so_buoc_vang,
        "so_frame_vang": so_frame_vang,
        "nhan_lai_sai_trong_vang": sai,
        "ti_le_nhan_lai_sai": (sai / so_buoc_vang) if so_buoc_vang else None,
        "phuc_hoi_thanh_cong": sum(1 for x in phuc_hoi_ok if x),
        "ti_le_phuc_hoi": (_trung_binh([1.0 if x else 0.0 for x in phuc_hoi_ok])
                           if phuc_hoi_ok else None),
        "phuc_hoi_buoc_tb": _trung_binh([c["phuc_hoi_buoc"] for c in chi_tiet
                                         if c["phuc_hoi_buoc"] is not None]),
        "phuc_hoi_ms_tb": _trung_binh([c["phuc_hoi_ms"] for c in chi_tiet
                                       if c["phuc_hoi_ms"] is not None]),
        "reid_score_tb_khi_nhan_lai": _trung_binh(diem),
        "verify_cos_tb": _trung_binh(verify),
        "verify_cos_n": len(verify),
        # `*_n` = SỐ DÒNG ĐÃ ĐO. `n < so_buoc` là chuyện bình thường (chỉ bước TÌM LẠI mới có số);
        # đọc `cand_sinh_n_tb` mà không đọc `cand_sinh_n_n` là đọc một mẫu số không rõ.
        "cand_sinh_n_tb": cand_sinh_tb,
        "cand_sinh_n_n": cand_sinh_n,
        "cand_n_tb": cand_tb,
        "cand_n_n": cand_n,
        "chi_tiet": chi_tiet,
    }


def phan_tich_cua_so(vang: str) -> list:
    """`--vang 115:291,400:460` → `[(115, 291), (400, 460)]`."""
    ra = []
    for manh in filter(None, (m.strip() for m in vang.split(","))):
        a, _, b = manh.partition(":")
        ra.append((int(a), int(b or a)))
    return ra


def _dinh_dang(v, so_le: int = 2) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.{so_le}f}"
    return str(v)


def main(argv=None) -> int:
    # `lenh` phải là lệnh THẬT ĐÃ CHẠY. Không dùng `sys.argv[1:]` trực tiếp: khi gọi từ test
    # (`main([...])` dưới pytest) thì `sys.argv` là đối số của pytest ⇒ artifact tự khai SAI lệnh.
    args_list = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(description="Đo re-ID dài hạn từ CSV của một phiên đã chạy")
    # `nargs="+"`: phải nhận NHIỀU file (so trước/sau trong một bảng). Thiếu `+` thì `args.csv` là
    # một CHUỖI và `for ten in args.csv` lặp theo từng KÝ TỰ (lỗi thật, gặp ngay lần chạy đầu).
    ap.add_argument("--csv", required=True, nargs="+", help="file metrics CSV (một hoặc nhiều)")
    ap.add_argument("--vang", default=None,
                    help="cửa sổ VẮNG tường minh 'A:B[,C:D]' (bỏ trống = tự suy từ mask_area == 0)")
    ap.add_argument("--min-vang", type=int, default=MIN_VANG)
    ap.add_argument("--cho-buoc", type=int, default=CHO_BUOC,
                    help="số bước chờ bám lại sau khi vật về (mặc định 30)")
    ap.add_argument("--out", default=None, help="file JSON artifact")
    args = ap.parse_args(argv)

    ket_qua = []
    cua_so_frame = None
    if args.vang:
        try:
            cua_so_frame = phan_tich_cua_so(args.vang)
        except ValueError:
            print(f"LỖI: --vang phải có dạng 'A:B[,C:D]' với A,B là số nguyên — nhận {args.vang!r}",
                  file=sys.stderr)
            return 2
        for a, b in cua_so_frame:
            if b < a:
                print(f"LỖI: --vang {a}:{b} có số đầu LỚN hơn số cuối", file=sys.stderr)
                return 2
    for ten in args.csv:
        path = Path(ten)
        if not path.exists():
            print(f"LỖI: không thấy {path}", file=sys.stderr)
            return 2
        rows = doc_csv(path)
        if not rows:
            print(f"LỖI: {path} rỗng — không kết luận được gì", file=sys.stderr)
            return 2
        if cua_so_frame is None:
            cua_so = tim_cua_so_vang(rows, args.min_vang)
            nguon = f"tu-dong:mask_area==0>={args.min_vang}"
        else:
            cua_so = cua_so_theo_frame(rows, cua_so_frame)
            nguon = "--vang"
            if not cua_so:
                print(f"LỖI: --vang {args.vang} không phủ dòng nào của {path}", file=sys.stderr)
                return 2
            # Kiểm ĐƠN VỊ/PHẠM VI trước khi ra số (review vòng 2, P2): `--vang 0:9999` từng biến cả
            # file thành "vắng" và exit 0 — bảng trông hợp lý mà sai hoàn toàn (lỗi gõ số frame:
            # GT đánh từ 1 còn CSV từ 0 cũng rơi vào đây).
            phu = sum(b - a + 1 for a, b in cua_so)
            if phu >= len(rows):
                print(f"LỖI: --vang {args.vang} phủ TOÀN BỘ {len(rows)} dòng của {path} — nhiều khả "
                      "năng sai đơn vị (số frame vs chỉ số dòng)", file=sys.stderr)
                return 2
            if phu >= 0.9 * len(rows):
                print(f"CẢNH BÁO: --vang {args.vang} phủ {phu}/{len(rows)} dòng của {path} — "
                      "kiểm lại đơn vị trước khi trích số", file=sys.stderr)
        kq = tinh(rows, cua_so, args.cho_buoc)
        kq["csv"] = str(path)
        kq["nguon_cua_so_vang"] = nguon
        # Cửa sổ `--vang` được DỊCH từ số frame sang chỉ số dòng; tự khai đã dùng cột nào để người
        # đọc biết cửa sổ có khớp GT/nhãn tay hay không, VÀ `*_buoc` đếm theo DÒNG (xem `so_frame_vang`).
        kq["cua_so_theo"] = "frame_idx" if _frame_ids(rows) is not None else "dong"
        kq["don_vi_buoc"] = "DONG_CSV"
        kq.update(provenance_cua_csv(path))
        ket_qua.append(kq)

    cot = ["so_buoc", "so_lan_nhan_lai", "so_cua_so_vang", "so_buoc_vang", "so_frame_vang",
           "nhan_lai_sai_trong_vang", "ti_le_nhan_lai_sai", "phuc_hoi_thanh_cong",
           "ti_le_phuc_hoi", "phuc_hoi_buoc_tb", "phuc_hoi_ms_tb", "reid_score_tb_khi_nhan_lai",
           "cand_sinh_n_tb", "cand_sinh_n_n", "cand_n_tb", "cand_n_n", "git_rev_csv"]
    print("| chỉ số | " + " | ".join(Path(k["csv"]).name for k in ket_qua) + " |")
    print("|---|" + "---|" * len(ket_qua))
    for c in cot:
        print(f"| `{c}` | " + " | ".join(_dinh_dang(k.get(c)) for k in ket_qua) + " |")

    payload = {
        "schema": SCHEMA,
        "lenh": "python scripts/benchmark_reid_longterm.py " + shlex.join(args_list),
        "do_luc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cho_buoc": args.cho_buoc,
        "min_vang": args.min_vang,
        **ghi_provenance(),
        "ket_qua": ket_qua,
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nartifact: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
