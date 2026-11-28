"""Replay cổng "nghi đổi đối tượng" (có NHỚ) trên CSV đã có để đo chi phí ẩn overlay — KHÔNG model.

Vì sao có (24-11-2026): phiên `demoip_1124-125109` (246 frame) cho thấy cổng báo **đúng** ở f137
(ô nhảy sang tóc), rồi hệ **tự bám lại đúng cái thìa** ở t≈40 s — nhưng latch không có đường xoá nào
(`watch.reset()` chỉ có 3 chỗ gọi: `reacquired` · phím `r` · phím `c`, mà re-ID đang TẮT) ⇒
**109/246 = 44,3 % phiên** chỉ còn ô nét đứt. Người dùng: "nó chỉ nghi thôi, không focus lại".

Script này trả lời đúng một câu, tái lập được: **nếu cho cổng tự hạ mức sau `N` bước ổn định thì
mất bao nhiêu frame ẩn, và bao nhiêu frame chuyển sang "chưa xác minh"** — trên chính các phiên đã
ghi, với `settle_steps = 0` (hành vi cũ) làm mốc.

Hai đại lượng KHÁC nhau, không được lẫn:
  - `frame_an`       : frame **KHÔNG vẽ mask** (trạng thái `nghi`) — mất hình;
  - `frame_chua_xac_minh`: frame VẪN vẽ nhưng kiểu "chưa xác minh" (viền nét đứt, không tô, không
                          quỹ đạo) — không mất hình, nhưng không phải "đã kiểm".

Chạy:

    python scripts/replay_latch_settle.py --glob 'data/demoip_*_metrics.csv' --settle 0,8 \
        --lost-reset 0,3 --chi-csv-da-commit --out data/replay_latch_tai_bam_2026-11-24_metrics.json

`--chi-csv-da-commit` mặc định **TẮT** (cố ý: không âm thầm bỏ phiên vừa quay chưa commit), nhưng
artifact CÔNG BỐ phải bật nó — nếu không, `lenh` ghi glob đầy đủ mà pool lại nhỏ hơn số file trên máy
(review độc lập 28-11, P1: 48/68 file ⇒ chạy lại ra 51 phiên thay vì 31).

HAI NÚM PHẢI KHỚP RUNTIME (28-11, plan `28-11-2026-cong-co-cong-nghi.md`): `--round-trip` (mặc định
`DEFAULT_ROUND_TRIP_STEPS` = 2) và `--tu-do` (mặc định `DEMOIP_TU_VE_DO_STEPS` = 17 = giá trị
`./run demoip` truyền). Bản trước dựng `IdentityWatch` **thiếu cả hai** ⇒ artifact `2026-11-24` đo
`round_trip=0, tu_do=0`, tức cấu hình **không ai chạy**; đừng trích lại số của nó mà không nêu
`--round-trip 0 --tu-do 0`. Artifact nay tự khai `round_trip_steps`/`tu_ve_do_steps`/
`khop_cau_hinh_ship` và in CẢNH BÁO khi lệch cấu hình ship.

`--lost-reset` nhận DANH SÁCH: `0` = hành vi TRƯỚC 24-11 tối (mẩu rác sau khi vắng được dùng làm
mốc ⇒ báo nghi oan), `3` = mặc định đang ship. Khoá của mỗi cụm là `"<settle>|<lost>"` ⇒ **một**
artifact chứa cả cột "trước" và "nay" với cùng `git_rev` (review vòng 2, P1).

Giới hạn phải nói khi trích (script tự in): bbox được **dựng lại** từ `center_x/center_y/bbox_w/
bbox_h` trong CSV (CSV không lưu 4 mép), và `frame_shape` lấy từ tham số (mặc định 480×640) ⇒ bán
kính `search_window_radius` xấp xỉ, không bằng tuyệt đối lần chạy thật. Số này để **so sánh hai
luật trên cùng dữ liệu**, KHÔNG phải số của phiên live.
"""
import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.identity_guard import (  # noqa: E402
    DEFAULT_ROUND_TRIP_STEPS,
    DEMOIP_TU_VE_DO_STEPS,
    TRANG_THAI_CHUA_XAC_MINH,
    TRANG_THAI_NGHI,
    IdentityWatch,
    duong_dung_cua_cong,
)
from scripts.provenance_csv import loc_da_commit_chi_tiet  # noqa: E402

ZERO = (0, 0, 0, 0)


def doc_cot(path):
    """Đọc 1 CSV metrics ⇒ list dict (ô dựng lại từ tâm + kích thước; `mask_area > 0` = có mask)."""
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            def so(k):
                v = r.get(k)
                if v is None or v == "":
                    return None
                try:
                    return float(v)
                except ValueError:
                    return None
            cx, cy = so("center_x"), so("center_y")
            w, h = so("bbox_w"), so("bbox_h")
            area = so("mask_area")
            if None in (cx, cy, w, h) or not w or not h:
                bbox = ZERO
            else:
                bbox = (int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2))
            out.append({
                "frame_idx": int(float(r.get("frame_idx") or 0)),
                "bbox": bbox,
                "co_mask": bool(area is not None and area > 0),
                "co_mask_area": area is not None,
            })
    return out


def replay(rows, settle_steps, frame_shape, lost_reset_streak=None,
           round_trip_steps=DEFAULT_ROUND_TRIP_STEPS,
           tu_ve_do_steps=DEMOIP_TU_VE_DO_STEPS):
    """Chạy `IdentityWatch` trên chuỗi ô của CSV ⇒ số frame ở từng trạng thái + số lần bật.

    Luật nối ô y như `smooth_display`/`live_pipeline`: `prev` = ô TỐT gần nhất, mất dấu ⇒ `ZERO`
    (để khi vật xuất hiện lại không bị so với ô của nhiều giây trước).

    `frame_an_co_mask` (review 24-11, P3) = frame VỪA ẩn VỪA còn mask. `frame_an` đếm cả frame mà mask
    vốn đã rỗng (vật ngoài khung) — những frame đó **vốn đã** trắng, nên "chi phí ẩn" tính theo
    `frame_an` là CẬN TRÊN.

    HAI NÚM MỚI (28-11, plan `28-11-2026-cong-co-cong-nghi.md`): mặc định **= cấu hình ĐANG SHIP**
    (`round_trip_steps = DEFAULT_ROUND_TRIP_STEPS` = 2, `tu_ve_do_steps = DEMOIP_TU_VE_DO_STEPS` = 17),
    vì bản trước dựng `IdentityWatch` thiếu cả hai ⇒ mọi số đã công bố là của cấu hình **không ai
    chạy**. Muốn TÁI LẬP số cũ thì phải truyền `round_trip_steps=0, tu_ve_do_steps=0` một cách
    tường minh (CLI: `--round-trip 0 --tu-do 0`).
    """
    kwargs = {} if lost_reset_streak is None else {"lost_reset_streak": lost_reset_streak}
    watch = IdentityWatch(settle_steps=settle_steps, round_trip_steps=round_trip_steps,
                          tu_ve_do_steps=tu_ve_do_steps, **kwargs)
    dem = {TRANG_THAI_NGHI: 0, TRANG_THAI_CHUA_XAC_MINH: 0}
    an_co_mask = 0
    fires, prev = 0, None
    for r in rows:
        dang_nghi_truoc = watch.nghi
        watch.update(prev, r["bbox"], frame_shape, co_mask=r["co_mask"])
        if watch.nghi and not dang_nghi_truoc:
            fires += 1
        trang_thai = watch.trang_thai
        if trang_thai in dem:
            dem[trang_thai] += 1
        if trang_thai == TRANG_THAI_NGHI and r["co_mask"]:
            an_co_mask += 1
        prev = r["bbox"] if r["co_mask"] else ZERO
    return {
        "n": len(rows),
        "fire": fires,
        "frame_an": dem[TRANG_THAI_NGHI],
        "frame_an_co_mask": an_co_mask,
        "frame_chua_xac_minh": dem[TRANG_THAI_CHUA_XAC_MINH],
    }


def _git(*args):
    try:
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _provenance():
    rev = _git("rev-parse", "--short", "HEAD")
    dirty_all = _git("status", "--porcelain") or ""
    dirty_code = _git("status", "--porcelain", "--", ".", ":!data") or ""
    return rev, bool(dirty_all), bool(dirty_code)


def tao_payload(phien, settle_list, lost_list, frame_shape, args,
                round_trip_steps=DEFAULT_ROUND_TRIP_STEPS,
                tu_ve_do_steps=DEMOIP_TU_VE_DO_STEPS,
                nguon_loc="tat", bi_loc=(), sua_loc=(), chi_phien=None):
    from src.identity_guard import DEFAULT_LOST_RESET_STREAK, DEFAULT_REACQ_GRACE_STEPS
    rev, dirty, dirty_code = _provenance()
    tong = {}
    for s, lr in [(s, lr) for s in settle_list for lr in lost_list]:
        khoa = f"{s}|{lr}"
        # REVIEW 24-11 (P1-b): mẫu số PHẢI chỉ gồm phiên ĐO ĐƯỢC. 17/39 phiên CSV cũ không có cột
        # `bbox_w/bbox_h/mask_area` ⇒ `doc_cot` trả ô rỗng ⇒ cổng KHÔNG THỂ bật ⇒ chúng chỉ làm
        # loãng mẫu số (2 695/7 041 = 38,3 % frame). Trước khi sửa, "20,17 % → 2,57 %" trộn cả phần
        # không đo được — đúng bẫy "0/None ≠ đã đo".
        do_duoc = [p for p in phien if p["co_mask_area"]]
        n = sum(p["n"] for p in do_duoc)
        an = sum(p["lan_chay"][khoa]["frame_an"] for p in do_duoc)
        an_co_mask = sum(p["lan_chay"][khoa]["frame_an_co_mask"] for p in do_duoc)
        chua = sum(p["lan_chay"][khoa]["frame_chua_xac_minh"] for p in do_duoc)
        tong[khoa] = {
            "settle_steps": s, "lost_reset_streak": lr,
            "so_phien_do_duoc": len(do_duoc),
            "so_frame_do_duoc": n,
            "so_phien_bo_qua": len(phien) - len(do_duoc),
            "so_frame_bo_qua": sum(p["n"] for p in phien) - n,
            "fire": sum(p["lan_chay"][khoa]["fire"] for p in do_duoc),
            "frame_an": an,
            "pct_frame_an": round(100.0 * an / n, 2) if n else None,
            "frame_an_co_mask": an_co_mask,
            "pct_frame_an_co_mask": round(100.0 * an_co_mask / n, 2) if n else None,
            "frame_chua_xac_minh": chua,
            "pct_frame_chua_xac_minh": round(100.0 * chua / n, 2) if n else None,
        }
    return {
        "git_rev": rev, "git_dirty": dirty, "git_dirty_code": dirty_code,
        "git_loi": None if rev else "không đọc được git (rev-parse thất bại)",
        "do_luc": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lenh": " ".join(sys.argv),
        "nguon": [p["ten"] for p in phien],
        "frame_shape": list(frame_shape),
        "settle_list": settle_list,
        "lost_reset_list": lost_list,
        "lost_reset_mac_dinh": DEFAULT_LOST_RESET_STREAK,
        "reacq_grace_steps": DEFAULT_REACQ_GRACE_STEPS,
        # 28-11: HAI NÚM trước đây replay bỏ quên (dựng `IdentityWatch` không truyền ⇒ 0 và 0, trong
        # khi runtime ship 2 và 17). Thiếu hai dòng này thì artifact KHÔNG cho biết nó đo cấu hình
        # nào — đúng lỗi đã làm `7/7` · `4,24 %` · `16,20 %` thành số của cấu hình không ai chạy.
        "round_trip_steps": round_trip_steps,
        "tu_ve_do_steps": tu_ve_do_steps,
        # HAI đường runtime ship HAI cấu hình (CLI `2/17`, web `2/0` — `live_tracking.py:857`) ⇒ một
        # boolean "đang ship" là nhãn SAI cho một trong hai (review 28-11, P2). `cau_hinh_duong` mới là
        # nhãn; `khop_cau_hinh_ship` giữ lại nghĩa hẹp "đúng đường CLI demoip" cho code cũ.
        "cau_hinh_duong": duong_dung_cua_cong(round_trip_steps, tu_ve_do_steps),
        "khop_cau_hinh_ship": (duong_dung_cua_cong(round_trip_steps, tu_ve_do_steps) == "cli-demoip"),
        # P1 (review 28-11): lọc file CHƯA commit thì phải KHAI — nếu không, `lenh` ghi glob đầy đủ mà
        # pool lại nhỏ hơn ⇒ chạy lại ra số khác (51 phiên thay vì 31) mà không ai biết.
        "nguon_loc": nguon_loc,
        "so_csv_bi_loc": len(bi_loc),
        # ticket #57: file ĐÃ COMMIT mà bị sửa tay cũng làm `lenh` không tái lập được (mà
        # `git_dirty_code` bỏ qua `data/`) ⇒ phải khai RIÊNG, không gộp với "chưa commit".
        "so_csv_sua": len(sua_loc),
        "ten_csv_sua": sorted(p.name for p in sua_loc)[:50],
        "ten_csv_bi_loc": sorted(p.name for p in bi_loc)[:50],
        # Pool giới hạn theo `phien` của một artifact cũ (review vòng 4, P2): phải KHAI, nếu không
        # `--glob` đầy đủ trong `lenh` lại mô tả một pool khác với số đã đo.
        "chi_phien": chi_phien,
        "cau_hinh_ship": {"round_trip_steps": DEFAULT_ROUND_TRIP_STEPS,
                          "tu_ve_do_steps": DEMOIP_TU_VE_DO_STEPS,
                          "nguon": "run:351 (CLI demoip) + smooth_display:476; đường web tu_do=0"},
        "tong": tong,
        "phien": phien,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Replay cổng nghi trên CSV (không model).")
    ap.add_argument("--glob", default="data/demoip_*_metrics.csv")
    ap.add_argument("--settle", default="0,8,12", help="danh sách settle_steps (0 = hành vi cũ)")
    ap.add_argument("--frame-shape", default="480,640", help="H,W của khung (CSV không lưu)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--lost-reset", default=None,
                    help="số frame vắng để coi là 'vật rời khung' (mặc định = DEFAULT_LOST_RESET_STREAK);"
                         " 0 = TÁI LẬP hành vi trước 24-11 tối (mẩu rác sau khi vắng được dùng làm mốc)")
    ap.add_argument("--round-trip", type=int, default=DEFAULT_ROUND_TRIP_STEPS,
                    help="số bước đầu của đợt nghi còn chấm luật 'nhảy rồi quay về' "
                         f"(mặc định {DEFAULT_ROUND_TRIP_STEPS} = ĐANG SHIP; 0 = tái lập số công bố cũ)")
    ap.add_argument("--tu-do", type=int, default=DEMOIP_TU_VE_DO_STEPS,
                    help="tự về `ok` sau N bước bám êm KHÔNG có cú nhảy mới "
                         f"(mặc định {DEMOIP_TU_VE_DO_STEPS} = giá trị `./run demoip` ship; "
                         "0 = tắt, đường web đang là 0)")
    ap.add_argument("--chi-csv-da-commit", action="store_true",
                    help="chỉ dùng CSV ĐÃ COMMIT (lọc bằng `git ls-files`) ⇒ `lenh` trong artifact "
                         "TÁI LẬP ĐƯỢC từ clone sạch; mặc định TẮT để không âm thầm bỏ phiên mới")
    ap.add_argument("--chi-phien", default=None, metavar="ARTIFACT",
                    help="chỉ dùng CSV có tên trong `phien` của một artifact replay CŨ ⇒ tái lập ĐÚNG "
                         "pool của lần công bố trước (review độc lập vòng 4, P2: lệnh tái lập phải "
                         "chạy được một dòng, không phải 'copy 39 file vào thư mục tạm')")
    args = ap.parse_args(argv)

    if args.round_trip < 0 or args.tu_do < 0:
        print("[LOI] --round-trip và --tu-do phải >= 0", file=sys.stderr)
        return 2

    try:
        h, w = (int(v) for v in args.frame_shape.split(","))
    except ValueError:
        print("[LOI] --frame-shape phải là 'H,W'", file=sys.stderr)
        return 2
    settle_list = sorted({int(v) for v in args.settle.split(",") if v.strip()})
    if not settle_list or min(settle_list) < 0:
        print("[LOI] --settle phải là danh sách số >= 0", file=sys.stderr)
        return 2

    from src.identity_guard import DEFAULT_LOST_RESET_STREAK

    if args.lost_reset is None:
        lost_list = [DEFAULT_LOST_RESET_STREAK]
    else:
        try:
            lost_list = sorted({max(0, int(v)) for v in str(args.lost_reset).split(",") if v.strip()})
        except ValueError:
            print("[LOI] --lost-reset phải là số hoặc danh sách số (vd 0,3)", file=sys.stderr)
            return 2
        if not lost_list:
            print("[LOI] --lost-reset rỗng", file=sys.stderr)
            return 2
        if lost_list != [DEFAULT_LOST_RESET_STREAK]:
            print(f"[latch] CẢNH BÁO: --lost-reset {lost_list} ≠ mặc định "
                  f"[{DEFAULT_LOST_RESET_STREAK}] ⇒ chỉ cặp có {DEFAULT_LOST_RESET_STREAK} mới là hành "
                  f"vi đang ship (cặp 0 = TÁI LẬP hành vi trước 24-11)")

    paths = sorted(Path(REPO_ROOT).glob(args.glob))
    if not paths:
        print(f"[LOI] không có CSV nào khớp {args.glob!r} — KHÔNG đo được (khác '0 lần báo')",
              file=sys.stderr)
        return 1
    # P1 (review độc lập 28-11): `lenh` ghi `--glob data/demoip_*_metrics.csv` nhưng trước đây chỉ dùng
    # 48/68 file ⇒ chạy lại ra pool KHÁC (51 phiên thay vì 31) mà artifact không nói gì.
    loc = loc_da_commit_chi_tiet(paths, REPO_ROOT, bat=args.chi_csv_da_commit)
    paths, bi_loc, nguon_loc, sua_loc = loc["giu"], loc["bo"], loc["nguon_loc"], loc["sua"]
    if sua_loc:
        print(f"[latch] CẢNH BÁO: loại {len(sua_loc)} CSV ĐANG BỊ SỬA (đã commit nhưng khác HEAD): "
              f"{', '.join(sorted(p.name for p in sua_loc)[:5])}", file=sys.stderr)
    if nguon_loc == "git-loi":
        print("[latch] CẢNH BÁO: không đọc được `git ls-files` ⇒ KHÔNG lọc được file chưa commit; "
              "artifact này có thể không tái lập được (dùng `--chi-csv-da-commit` trong clone sạch)",
              file=sys.stderr)
    elif bi_loc:
        print(f"[latch] LỌC: chỉ CSV ĐÃ COMMIT — bỏ {len(bi_loc)} file chưa commit khỏi pool "
              f"(muốn đo cả chúng: bỏ `--chi-csv-da-commit`)")
    if not paths:
        print(f"[LOI] lọc xong KHÔNG còn CSV nào (bỏ {len(bi_loc)}) — KHÔNG đo được",
              file=sys.stderr)
        return 1

    # Tái lập ĐÚNG pool của một artifact cũ — MỘT dòng lệnh, không cần copy file vào thư mục tạm
    # (review độc lập vòng 4, P2: claim "0/117 dòng lệch" mà lệnh ghi trong docs không chạy được).
    chi_phien = None
    if args.chi_phien:
        try:
            cu = json.loads((Path(REPO_ROOT) / args.chi_phien).read_text(encoding="utf-8"))
            ten_cu = {x["ten"] for x in cu.get("phien") or []}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"[LOI] không đọc được `--chi-phien {args.chi_phien}`: {exc}", file=sys.stderr)
            return 1
        if not ten_cu:
            print(f"[LOI] `{args.chi_phien}` không có danh sách `phien` ⇒ không lọc được; "
                  "KHÔNG đo tiếp với pool đầy đủ (sẽ trông như 'tái lập được')", file=sys.stderr)
            return 1
        giu = [p for p in paths if p.name in ten_cu]
        chi_phien = {"artifact": args.chi_phien, "giu": len(giu), "bo": len(paths) - len(giu)}
        print(f"[latch] CHỈ PHIÊN: {len(giu)}/{len(paths)} CSV khớp `phien` của "
              f"{Path(args.chi_phien).name}")
        paths = giu
        if not paths:
            print("[LOI] không CSV nào khớp `--chi-phien` — KHÔNG đo được", file=sys.stderr)
            return 1

    phien = []
    for p in paths:
        rows = doc_cot(p)
        if not rows:
            continue
        phien.append({
            "ten": p.name,
            "n": len(rows),
            "co_mask_area": any(r["co_mask_area"] for r in rows),
            "lan_chay": {f"{s}|{lr}": replay(rows, s, (h, w), lr,
                                            round_trip_steps=args.round_trip,
                                            tu_ve_do_steps=args.tu_do)
                         for s in settle_list for lr in lost_list},
        })
    if not phien:
        print("[LOI] CSV khớp mẫu nhưng KHÔNG có dòng dữ liệu — KHÔNG đo được", file=sys.stderr)
        return 1

    payload = tao_payload(phien, settle_list, lost_list, (h, w), args,
                          args.round_trip, args.tu_do, nguon_loc, bi_loc, sua_loc, chi_phien)
    tong0 = payload["tong"][f"{settle_list[0]}|{lost_list[0]}"]
    print(f"[latch] CẤU HÌNH: round_trip_steps={args.round_trip} · tu_ve_do_steps={args.tu_do} · "
          f"settle={settle_list} · lost_reset={lost_list} · đường={payload['cau_hinh_duong']}")
    if payload["cau_hinh_duong"] == "khac":
        print(f"[latch] CẢNH BÁO: cấu hình này KHÔNG khớp đường nào đang ship — CLI demoip là "
              f"(round_trip={DEFAULT_ROUND_TRIP_STEPS}, tu_do={DEMOIP_TU_VE_DO_STEPS}), "
              f"đường KHÔNG dùng cờ là "
              f"({DEFAULT_ROUND_TRIP_STEPS}, 0) ⇒ chỉ dùng để TÁI LẬP số cũ")
    elif payload["cau_hinh_duong"] == "khong-tu-do":
        print("[latch] LƯU Ý: cấu hình KHÔNG dùng `--tu-do` (đường web VÀ `--display` không "
              "`--smooth`) ⇒ KHÔNG phải CLI demoip; ghi rõ đường khi trích số")
    print(f"[latch] {len(phien)} phiên · ĐO ĐƯỢC {tong0['so_phien_do_duoc']} phiên / "
          f"{tong0['so_frame_do_duoc']} frame (bỏ qua {tong0['so_phien_bo_qua']} phiên / "
          f"{tong0['so_frame_bo_qua']} frame thiếu cột `mask_area`)")
    for s in settle_list:
      for lr in lost_list:
        t = payload["tong"][f"{s}|{lr}"]
        nhan = ("hành vi CŨ" if s == 0 else f"settle {s}") + f" | vắng>={lr}"
        print(f"[latch] {nhan:26s} | bật {t['fire']:3d} lần | ẨN {t['frame_an']:4d} frame "
              f"({t['pct_frame_an']}%) — trong đó ẩn khi CÒN mask {t['frame_an_co_mask']} "
              f"({t['pct_frame_an_co_mask']}%) | CHƯA XÁC MINH {t['frame_chua_xac_minh']:4d} "
              f"({t['pct_frame_chua_xac_minh']}%)")
    print("[latch] MẪU SỐ: chỉ phiên CÓ cột `mask_area` — phiên thiếu cột thì cổng KHÔNG THỂ bật "
          "(ô dựng lại = rỗng), đếm vào là làm loãng tỉ lệ.")
    print("[latch] GIỚI HẠN: ô DỰNG LẠI từ center/bbox_w/bbox_h; frame_shape theo tham số ⇒ "
          "bán kính cổng xấp xỉ. Dùng để SO SÁNH hai luật trên cùng dữ liệu, không phải số live.")
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
        print(f"[latch] {args.out} (git_rev={payload['git_rev']}, "
              f"git_dirty_code={payload['git_dirty_code']})")
    if payload["git_loi"]:
        print(f"[LOI] {payload['git_loi']} ⇒ artifact KHÔNG tái lập được (git_rev=None)",
              file=sys.stderr)
        return 1
    if tong0["so_phien_do_duoc"] == 0:
        print("[LOI] KHÔNG phiên nào ĐO ĐƯỢC (thiếu cột mask_area) ⇒ 0 kết quả không phải '0 lần báo'",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
