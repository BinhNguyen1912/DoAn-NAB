"""Dựng artifact `data/chi_phi_bi_vu_2026-12-02_metrics.json` từ CSV đã COMMIT (tái lập được).

Vì sao có script này (thay vì một file .scratch dùng một lần): artifact công bố
`search_mean_ms`, `search_mean_ms_dinh_nghia_cu` và chi phí từng nhánh `mask_thap` — ba đại lượng
SUY RA từ CSV. Nếu CSV không nằm trong repo thì không ai (kể cả CI) kiểm lại được (P2 review vòng 5).

Chạy: `python scripts/gop_chi_phi_bi_vu.py`
Đọc:  data/chi_phi_bi_vu_2026-12-02_lan{1,2}_metrics.csv + `_run_info.json`
Ghi:  data/chi_phi_bi_vu_2026-12-02_metrics.json
"""
from __future__ import annotations

import csv
import json
import statistics as st
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data"
OUT = DATA / "chi_phi_bi_vu_2026-12-02_metrics.json"
LAN = (1, 2)
FROZEN = ("lost", "reacquiring")
VU = ("mask_thap", "xac_minh_truot")     # hai nhánh VỨT kết quả model
# Số lần `engine.start()` mỗi nhánh (từ `data/nghi_goi_lai_2026-12-02_metrics.json`, khoá
# `kiem_co_cli`: `--reid-goi-lai-nghi-buoc 0` = 36, `6` = 11) — dùng cho phép tính "cứu được bao nhiêu".
ACCEPT_TRUOC, ACCEPT_SAU = 36, 11


def _doc(n: int):
    stem = DATA / f"chi_phi_bi_vu_2026-12-02_lan{n}"
    rows = list(csv.DictReader(open(str(stem) + "_metrics.csv", encoding="utf-8")))
    info = json.loads(Path(str(stem) + "_run_info.json").read_text(encoding="utf-8"))
    return rows, info


def _p95(xs):
    return float(np.percentile(xs, 95)) if xs else None


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Dựng artifact chi phí bị vứt từ CSV đã commit.")
    ap.add_argument("--out", default=str(OUT), help="đường dẫn artifact (mặc định: data/…)")
    out = Path(ap.parse_args(argv).out)
    chi_tiet = []
    for n in LAN:
        rows, info = _doc(n)
        lat = [float(r["latency_ms"] or 0) for r in rows]
        ly = [r["ly_do"] or "" for r in rows]
        stt = [r["state"] or "" for r in rows]
        lost = [r["lost"] == "1" for r in rows]
        frozen = [(a, b, c, d) for a, b, c, d in zip(lat, ly, stt, lost) if c in FROZEN and a > 0]
        vu = [a for a, b, _, _ in frozen if b in VU]
        cu = [a for a, b, _, _ in frozen if b not in VU]
        # Frame CHUYỂN sang LOST (`state=lost` mà VẪN có mask: kết quả `process()` thật) không phải
        # "bước tìm lại" — nó nằm trong `search_*` từ trước 02-12 (lỗi CÓ TRƯỚC, review vòng 5).
        that = [a for a, _, c, co_mask in frozen if not (c == "lost" and not co_mask)]
        dem = {}
        for k in ly:
            dem[k] = dem.get(k, 0) + 1
        chi_tiet.append({
            "lan": n,
            "do_luc": info.get("timestamp"),
            "git_rev": info.get("git_rev"),
            "git_dirty_code": bool(info.get("git_dirty_code")),
            "loadavg_1m": info.get("loadavg_1m"),
            "cpu_count": info.get("cpu_count"),
            "so_dong_csv": len(rows),
            "ly_do_dem": dem,
            "reacquired_count": sum(1 for r in rows if r["reacquired"] == "1"),
            "mean_latency_ms_phien_bam": round(float(np.mean(
                [a for a, _, c, _ in zip(lat, ly, stt, lost) if c not in FROZEN])), 1),
            # ĐỊNH NGHĨA MỚI (02-12): mọi frame frozen có `latency_ms > 0` đều vào mẫu.
            "search_mean_ms": round(st.mean(frozen_lat := [a for a, _, _, _ in frozen]), 1),
            "search_n": len(frozen_lat),
            "search_p95_ms": round(_p95(frozen_lat), 1),
            # ĐỊNH NGHĨA CŨ = loại hai nhánh VỨT (khi đó chúng bị ép `latency_ms = 0`).
            "search_mean_ms_dinh_nghia_cu": round(st.mean(cu), 1) if cu else None,
            "search_n_dinh_nghia_cu": len(cu),
            # Bỏ thêm 2 frame CHUYỂN-LOST (nếu có) ⇒ mẫu "chỉ bước tìm lại thật".
            "search_mean_ms_chi_buoc_tim_lai": round(st.mean(that), 1) if that else None,
            "search_n_chi_buoc_tim_lai": len(that),
            "chi_phi_bi_vu": {
                "n": len(vu),
                "mean_ms": round(st.mean(vu), 1) if vu else None,
                "median_ms": round(st.median(vu), 1) if vu else None,
                "p95_ms": round(_p95(vu), 1) if vu else None,
                "min_ms": round(min(vu), 1) if vu else None,
                "max_ms": round(max(vu), 1) if vu else None,
            },
            "chi_phi_tim_khac": {
                "n": len(cu),
                "median_ms": round(st.median(cu), 1) if cu else None,
            },
        })

    med_vu = [r["chi_phi_bi_vu"]["median_ms"] for r in chi_tiet]
    med_khac = [r["chi_phi_tim_khac"]["median_ms"] for r in chi_tiet]
    med_vu = sorted(x for x in med_vu if x is not None)
    med_khac = sorted(x for x in med_khac if x is not None)
    # Phép tính "cứu được bao nhiêu" — phải khớp đúng tiền đề (25 lần × giá một lần), không lẫn đơn vị.
    cuu_s = (ACCEPT_TRUOC - ACCEPT_SAU) * med_vu[0] / 1000.0
    con_s = (ACCEPT_TRUOC - ACCEPT_SAU) * med_vu[-1] / 1000.0
    # Tổng thời gian ENGINE của CẢ phiên (mọi dòng, không chỉ frozen) — mẫu số của "cứu được bao nhiêu %".
    tong_engine_s = [sum(float(r["latency_ms"] or 0) for r in _doc(n)[0]) / 1000.0 for n in LAN]
    payload = {
        "schema": 1,
        "ngay": "2026-12-02",
        "muc_dich": ("Hai nhánh VỨT kết quả model (`mask_thap`, `xac_minh_truot`) khai chi phí THẬT "
                     "vào `elapsed_ms` (đo từ ĐẦU BƯỚC) thay vì 0 — để `search_mean_ms` không loại "
                     "đúng những bước đắt nhất, và để 'cổng nghỉ tiết kiệm được bao nhiêu' có cơ sở."),
        "git_rev": chi_tiet[0]["git_rev"],
        "git_dirty": False,
        "git_dirty_code": bool(chi_tiet[0]["git_dirty_code"]),
        "do_luc": chi_tiet[0]["do_luc"],
        "lenh": ("tools/run_live.py --source data/clip_be2.mp4 --bbox 197,136,134,254 --max-frames 441 "
                 "--image-size 192 --mask-threshold -1.0 --reid --reid-cue object --reid-obj-ncc-min 0.40 "
                 "--reid-obj-threshold 0.75 (2 lần); CSV đã commit ở "
                 "data/chi_phi_bi_vu_2026-12-02_lan{1,2}_metrics.csv; dựng lại: "
                 "python scripts/gop_chi_phi_bi_vu.py"),
        "clip": "data/clip_be2.mp4",
        "o_chon_xywh": [197, 136, 134, 254],
        "chi_tiet": chi_tiet,
        "tom_tat": {
            # Dict theo LẦN CHẠY (không phải list `sorted`): `search_mean_ms` ngay dưới giữ thứ tự
            # lần chạy, ghép hai thứ theo chỉ số là đọc lan1 thành lan2 (review vòng 6, P3).
            "chi_phi_bi_vu_median_ms": {
                "theo_lan": {f"lan{r['lan']}": r["chi_phi_bi_vu"]["median_ms"] for r in chi_tiet},
                "n_moi_lan": chi_tiet[0]["chi_phi_bi_vu"]["n"]},
            "chi_phi_buoc_tim_khac_median_ms": {
                f"lan{r['lan']}": r["chi_phi_tim_khac"]["median_ms"] for r in chi_tiet},
            "search_mean_ms": [r["search_mean_ms"] for r in chi_tiet],
            "search_mean_ms_dinh_nghia_cu": [r["search_mean_ms_dinh_nghia_cu"] for r in chi_tiet],
            "cuu_duoc_s": {"thap_nhat": round(cuu_s, 2), "cao_nhat": round(con_s, 2),
                           "cong_thuc": f"({ACCEPT_TRUOC} - {ACCEPT_SAU}) lần × giá một lần "
                                        "(median) / 1000"},
            "tong_latency_engine_s": [round(x, 2) for x in tong_engine_s],
            "ty_le_tren_tong_latency_engine": (
                round(cuu_s / max(tong_engine_s), 3) if tong_engine_s else None),
        },
        "dinh_chinh": [
            ("Con số `engine.start()` **210–280 ms** (AGENTS §6 cũ, log 21-11, 2 dòng của log 02-12) "
             "KHÔNG tái lập được ở @192 trên máy này. Đo trực tiếp bằng `perf_counter` (2 khối × 6 mẫu, "
             "cây sạch `ff3657c`): 64,5–86,0 ms (mean 70,9 và 74,5). Số 210–280 ms có thể của "
             "`image_size 320` hoặc lúc máy bận (AGENTS §6 đã đo ms chênh 2–3× theo tải) — nhưng ghi "
             "260 ms cho cấu hình demo @192 là SAI."),
        ],
        "canh_bao": [
            ("`search_mean_ms` từ 02-12 KHÔNG so được với số trước 02-12: trước đó hai nhánh VỨT bị ép "
             "`elapsed_ms = 0` nên bị loại khỏi mẫu (`latency_ms > 0`). Cột "
             "`search_mean_ms_dinh_nghia_cu` là số SUY từ chính CSV này (loại hai nhánh đó) ⇒ chênh "
             "giữa hai cột = phần chi phí trước đây bị bỏ."),
            ("Cột `latency_ms` của MỌI dòng LOST nay đo từ **đầu BƯỚC** (cue MẶT + `_match_object` + "
             "`engine.start()` + `engine.reset()`), không phải riêng `engine.start()`. Trước commit "
             "`ff3657c` dòng `mask_thap` đo riêng `engine.start()` nên HỤT 31–45 % (review vòng 5) — "
             "con số của bản artifact đầu tiên (96,6 / 78,5 ms) là số của thang CŨ, đừng trộn."),
            ("`elapsed_ms` là chi phí ENGINE của bước (gồm cả tìm ứng viên), KHÔNG phải độ trễ hiển thị "
             "của phiên: không gồm đọc frame / vẽ / ghi, và **không** gồm `pre_ms`. ĐỒNG HỒ: artifact "
             "này đo tại `git_rev ff3657c`, khi `tracker_engine` còn dùng `time.time()`; từ `ed8f0e1` "
             "engine đo bằng `perf_counter()` ⇒ **giá trị không đổi** (cùng thang ms; chỉ khác là "
             "không còn nhảy theo đồng hồ hệ thống) nên vẫn so được hai bên."),
            ("`[kết quả] … mean/FPS` của `tools/run_live.py` dịch HAI lần: 02-12 nó tính trên MỌI "
             "frame (gồm bước nghỉ 0,0 ms), từ `ed8f0e1` chỉ tính bước ĐO ĐƯỢC (`SessionSummary.note`) "
             "⇒ đừng so trước/sau hai mốc đó. `phuc_hoi_ms` của `scripts/benchmark_reid_longterm.py` "
             "(tổng `latency_ms` trong cửa sổ phục hồi) dịch theo mốc 02-12. "
             "`summary.mean_latency_ms` (metrics_logger, chỉ frame `tracking`) KHÔNG đổi."),
            ("`search_n` vẫn gồm 2 frame CHUYỂN sang LOST (kết quả `process()` thật, `mask_area > 0`) — "
             "lỗi CÓ TRƯỚC 02-12, chưa sửa (đổi nghĩa metric phải làm riêng). Cột "
             "`search_mean_ms_chi_buoc_tim_lai` là số đã bỏ 2 frame đó; cấm trích lẫn hai cột."),
            ("Hành vi KHÔNG đổi: cả 6 lần chạy (2 trước + 4 sau khi sửa sổ sách) cho y nhau "
             "`mask_thap 9 · nghi_goi_lai 54 · cho_xac_nhan 12 · diem_thap 10 · nhan 2 · reacquired 2`."),
            ("`n = 2` lần chạy × 441 frame, mỗi lần 9 dòng `mask_thap`. Đo lúc `loadavg_1m` 2,8–3,3; một "
             "lô khác (loadavg 4,0–4,2) có ngoại lai tới 612 ms nên KHÔNG đưa vào artifact — vì thế "
             "dùng MEDIAN, và cấm trích một con số duy nhất làm hằng số."),
        ],
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("ghi", out)
    for r in chi_tiet:
        print(f"  lan{r['lan']}: mask_thap med {r['chi_phi_bi_vu']['median_ms']} ms "
              f"(n={r['chi_phi_bi_vu']['n']}) | search {r['search_mean_ms']} vs cũ "
              f"{r['search_mean_ms_dinh_nghia_cu']} | loadavg {r['loadavg_1m']}")
    print("  cứu được:", payload["tom_tat"]["cuu_duoc_s"], "s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
