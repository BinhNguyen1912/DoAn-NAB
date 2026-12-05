#!/usr/bin/env python3
"""Chấm "ô có bám sát vật trên CHÍNH frame đang hiển thị" từ trace của `--smooth`.

Chức năng
    Đọc trace JSONL (`--box-trace`, xem `src/box_trace.py`) + bộ GT theo frame nguồn, rồi trả lời
    ba câu KHÁC nhau mà trước đây bị gộp làm một:
      1. ô MODEL lệch bao nhiêu so với vật trên ảnh mà model đã ăn (`bbox_model` vs GT input),
      2. ô ĐANG VẼ lệch bao nhiêu trên ảnh đang hiển thị (`bbox_draw` vs GT render),
      3. mất bao nhiêu thời gian giữa ảnh model ăn và ảnh người xem thấy (`result_data_age_ms`).

Input
    `--trace` (bắt buộc, 1 hoặc 2 file: file 1 = baseline, file 2 = candidate để so CẶP),
    `--gt` (JSON: {"frames": {"<input_seq>": [x1,y1,x2,y2] | "absent" | "occluded"}}).
    Trace lấy `input_seq` của MỖI lần render, nên GT gắn với ảnh NGƯỜI XEM THẤY, không phải với
    số thứ tự lần suy luận (hai thứ này khác nhau khi model chậm — xem ADR-0002).

Output
    Bảng in ra + JSON artifact (`--out`) có `git_rev`/`git_dirty`/`git_dirty_code`/`lenh`/`do_luc`.

Lưu ý
    - `None`/`nan` = CHƯA ĐO (không đủ mẫu). `0.0` chỉ khi thật sự đo được 0. Mẫu số mỗi metric
      được in kèm (`*_n`).
    - So cải thiện CHỈ trên GIAO các slot render có ô ở CẢ HAI nhánh: ẩn bớt ô xấu không được
      tính là "bám sát hơn" (plan 05-12, fixture ẩn 2/100 ô).
    - Không gọi đây là mIoU; mask phải chấm riêng.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics as st
import subprocess
import sys
from datetime import datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.provenance import BO_QUA, la_code_ban  # noqa: E402

_GIT_TIMEOUT_S = 60
#: Dưới ngưỡng này coi baseline là 0 ⇒ KHÔNG suy tỉ lệ cải thiện (0→0 không phải "giảm 30 %").
_SAN_BASELINE = 1e-9


# --------------------------------------------------------------------------- đọc dữ liệu


def doc_trace(path) -> tuple[dict, list]:
    """Đọc JSONL → `(publish theo vos_seq, danh sách render)`. Dòng hỏng bị BỎ và đếm."""
    pub, renders, hong = {}, [], 0
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                hong += 1
                continue
            if not isinstance(row, dict):
                hong += 1
            elif row.get("loai") == "publish":
                pub[row.get("vos_seq")] = row
            elif row.get("loai") == "render":
                renders.append(row)
    return pub, renders


def doc_gt(path) -> dict:
    """GT: {input_seq(int): bbox list | "absent" | "occluded"}. Chấp nhận {"frames": {...}} hoặc map trần."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    frames = data.get("frames", data) if isinstance(data, dict) else {}
    out = {}
    for key, val in frames.items():
        try:
            seq = int(key)
        except (TypeError, ValueError):
            continue
        if isinstance(val, str):
            if val not in ("absent", "occluded"):
                raise SystemExit(f"[LOI] GT frame {key}: chuỗi lạ {val!r} "
                                 "(chỉ 'absent' hoặc 'occluded')")
            out[seq] = val
        elif isinstance(val, (list, tuple)) and len(val) == 4:
            out[seq] = [float(v) for v in val]
        else:
            raise SystemExit(f"[LOI] GT frame {key}: phải là [x1,y1,x2,y2] hoặc 'absent'/'occluded'")
    return out


# --------------------------------------------------------------------------- hình học


def _tam(b):
    return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0


def _dien_tich(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    giao = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    hop = _dien_tich(a) + _dien_tich(b) - giao
    return 0.0 if hop <= 0 else giao / hop


def sai_so_tam(a, b) -> float:
    """Khoảng cách tâm chia ĐƯỜNG CHÉO của GT — đại lượng không phụ thuộc kích thước vật."""
    cheo = math.hypot(b[2] - b[0], b[3] - b[1])
    if cheo <= 0:
        return float("nan")
    ax, ay = _tam(a)
    bx, by = _tam(b)  # noqa: F841 — giữ tên đối xứng cho dễ đọc
    return math.hypot(ax - bx, ay - by) / cheo


def _pct(vals, q):
    if not vals:
        return None, 0
    v = sorted(vals)
    idx = min(len(v) - 1, int(q * len(v)))
    return round(v[idx], 6), len(v)


# --------------------------------------------------------------------------- chấm 1 nhánh


def cham(renders, pub, gt) -> dict:
    """Chấm MỘT nhánh trace. Trả dict số + danh sách lỗi/độ tuổi theo slot để so cặp."""
    err_ve, err_model, all_vis, age_data, age_pub, frame_gap = [], [], [], [], [], []
    co_o = 0
    slot_thieu_gt = 0
    slot_absent = 0
    false_overlay = 0
    streak = longest = 0
    per_slot = {}
    for row in renders:
        seq = row.get("input_seq")
        if seq is None:
            continue
        g = gt.get(int(seq))
        if g is None:
            slot_thieu_gt += 1
            continue
        drawn = bool(row.get("drawn"))
        body = row.get("bbox_draw")
        if g in ("absent", "occluded"):
            if g == "absent":
                slot_absent += 1
                if drawn and body:
                    false_overlay += 1
                    streak += 1
                    longest = max(longest, streak)
                else:
                    streak = 0
            continue
        streak = 0
        # Độ tuổi dữ liệu (chỉ có nghĩa khi dòng render trỏ tới một kết quả suy luận).
        p = pub.get(row.get("vos_seq"))
        if p is not None:
            r_ns, i_ts = row.get("render_ns"), p.get("input_ts_ns")
            p_ns = p.get("publish_ns")
            if r_ns is not None and i_ts is not None:
                age_data.append((r_ns - i_ts) / 1e6)
            if r_ns is not None and p_ns is not None:
                age_pub.append((r_ns - p_ns) / 1e6)
            if row.get("input_ts_ns") is not None and i_ts is not None:
                frame_gap.append((row["input_ts_ns"] - i_ts) / 1e6)
            mb = p.get("bbox")
            if mb and tuple(mb) != (0, 0, 0, 0):
                err_model.append(sai_so_tam(mb, g))
        if drawn and body:
            co_o += 1
            e = sai_so_tam(body, g)
            err_ve.append(e)
            all_vis.append(1.0 - iou(body, g))
            # CHỈ slot có ô mới vào `_per_slot` ⇒ phép so cặp tự động chạy trên giao "có ô ở cả
            # hai nhánh". Ẩn ô sẽ KHÔNG làm nó rơi khỏi mẫu số chung mà chỉ làm mất slot đó.
            per_slot[int(seq)] = {"err": e, "iou": iou(body, g)}
        else:
            # Không vẽ ô khi GT CÓ vật ⇒ phạt đúng 1 cho all-visible loss (KHÔNG lấy khỏi mẫu số),
            # nhưng KHÔNG vào `_per_slot` — nếu vào, ẩn ô sẽ "cải thiện" phép so cặp.
            all_vis.append(1.0)

    p50, n50 = _pct([e for e in err_ve if not math.isnan(e)], 0.50)
    p95, n95 = _pct([e for e in err_ve if not math.isnan(e)], 0.95)
    gap_am = [g for g in frame_gap if g < 0]
    return {
        "so_render": len(renders),
        "so_render_co_o": co_o,
        "slot_thieu_gt": slot_thieu_gt,
        "slot_gt_absent": slot_absent,
        "false_overlay_n": false_overlay,
        "false_overlay_streak_max": longest,
        "center_error_p50": p50,
        "center_error_p50_n": n50,
        "center_error_p95": p95,
        "center_error_p95_n": n95,
        "center_error_model_p50": _pct(err_model, 0.50)[0],
        "center_error_model_n": len(err_model),
        "alignment_loss_all_visible": round(st.mean(all_vis), 6) if all_vis else None,
        "alignment_loss_n": len(all_vis),
        "result_data_age_ms_p50": _pct(age_data, 0.50)[0],
        "result_data_age_ms_p95": _pct(age_data, 0.95)[0],
        "result_data_age_ms_n": len(age_data),
        "result_publish_age_ms_p50": _pct(age_pub, 0.50)[0],
        "result_publish_age_ms_n": len(age_pub),
        "frame_pair_gap_ms_p50": _pct(frame_gap, 0.50)[0],
        "frame_pair_gap_ms_n": len(frame_gap),
        # Gap ÂM = ảnh đang vẽ CŨ hơn ảnh model ăn ⇒ mapping sai thứ tự. Không clamp về 0.
        "frame_pair_gap_am_n": len(gap_am),
        "frame_pair_gap_am_min": round(min(gap_am), 3) if gap_am else None,
        "_per_slot": per_slot,
    }


# --------------------------------------------------------------------------- so cặp


def so_cap(a: dict, b: dict) -> dict:
    """So CẶP trên GIAO slot có ô ở cả hai nhánh — chống "ẩn ô xấu cho median đẹp".

    Ngưỡng tương đối dùng **decision margin** `C − 0,70×B` (plan 05-12): đo `Δ` một mình thì hai
    bản GT có cùng Δ nhưng baseline khác nhau lại cho kết luận trái ngược. Baseline ≈ 0 ⇒ tỉ lệ
    KHÔNG định nghĩa (0 → 0 không phải "giảm 30 %") ⇒ `inconclusive`, không phải `pass`.
    """
    sa, sb = a["_per_slot"], b["_per_slot"]
    chung = sorted(set(sa) & set(sb))
    if not chung:
        return {"slot_chung_n": 0, "p50_baseline": None, "p50_candidate": None, "p50_delta": None,
                "delta_cung_dau_n": 0, "p50_margin_30": None, "ket_luan": "inconclusive",
                "ly_do": "không có slot nào có ô ở CẢ hai nhánh"}
    ea = [sa[k]["err"] for k in chung]
    eb = [sb[k]["err"] for k in chung]
    da = [sb[k]["err"] - sa[k]["err"] for k in chung]
    base_p50, _ = _pct(ea, 0.50)
    cand_p50, _ = _pct(eb, 0.50)
    margin = None if base_p50 is None else round(cand_p50 - 0.70 * base_p50, 6)
    out = {
        "slot_chung_n": len(chung),
        "p50_baseline": base_p50,
        "p50_candidate": cand_p50,
        "p50_delta": round(st.mean(da), 6),
        "delta_cung_dau_n": sum(1 for d in da if d < 0),
        "p50_margin_30": margin,
    }
    if base_p50 is None or base_p50 <= _SAN_BASELINE:
        out["ket_luan"] = "inconclusive"
        out["ly_do"] = "baseline≈0 ⇒ tỉ lệ không định nghĩa (KHÔNG phải 'đã giảm 30 %')"
        return out
    out["ket_luan"] = "pass" if margin <= 0 else "fail"
    out["ly_do"] = "margin≤0 ⇒ đạt ngưỡng giảm 30 %" if margin <= 0 else "margin>0 ⇒ chưa đạt"
    return out


# --------------------------------------------------------------------------- provenance


def _git(*args) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=_REPO_ROOT, capture_output=True, text=True,
                              timeout=_GIT_TIMEOUT_S).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _provenance() -> dict:
    """`git status` gọi ĐÚNG MỘT lần cho cả cặp (AGENTS §6: hai lần gọi có thể ra cặp lệch)."""
    status = _git("status", "--porcelain")
    rev = _git("rev-parse", "HEAD")
    if status is None or (status == "" and not rev):
        return {"git_rev": None, "git_dirty": None, "git_dirty_code": None}
    return {
        "git_rev": rev or None,
        "git_dirty": bool(status),
        "git_dirty_code": la_code_ban(status),
        "git_dirty_bo_qua": [x.rstrip("/") for x in BO_QUA],
    }


# --------------------------------------------------------------------------- CLI


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Chấm bám sát ô vẽ ra từ trace --box-trace + GT.")
    ap.add_argument("--trace", nargs="+", required=True, help="1 file (chấm) hoặc 2 file (so cặp)")
    ap.add_argument("--gt", required=True, help="JSON GT theo input_seq")
    ap.add_argument("--out", default=None, help="ghi artifact JSON")
    args = ap.parse_args(argv)
    if len(args.trace) not in (1, 2):
        raise SystemExit("[LOI] --trace nhận 1 hoặc 2 file (2 file = so cặp)")

    gt = doc_gt(args.gt)
    ket_qua = []
    for path in args.trace:
        pub, renders = doc_trace(path)
        cham_nhanh = cham(renders, pub, gt)
        cham_nhanh["trace"] = Path(path).name
        ket_qua.append(cham_nhanh)

    bang = {k: v for k, v in ket_qua[0].items() if k != "_per_slot"}
    cap = None
    if len(ket_qua) == 2:
        cap = so_cap(ket_qua[0], ket_qua[1])
        bang["candidate"] = {k: v for k, v in ket_qua[1].items() if k != "_per_slot"}
        bang["so_cap"] = cap

    for row in ket_qua:
        print(f"[{row['trace']}] {row['so_render']} lần vẽ · có ô {row['so_render_co_o']} · "
              f"GT thiếu {row['slot_thieu_gt']} · absent {row['slot_gt_absent']}")
        print(f"    lỗi tâm p50 {row['center_error_p50']} (n={row['center_error_p50_n']}) · "
              f"p95 {row['center_error_p95']} (n={row['center_error_p95_n']}) · "
              f"loss all-visible {row['alignment_loss_all_visible']} (n={row['alignment_loss_n']})")
        print(f"    tuổi dữ liệu p50/p95 {row['result_data_age_ms_p50']}/"
              f"{row['result_data_age_ms_p95']} ms (n={row['result_data_age_ms_n']}) · "
              f"tuổi publish p50 {row['result_publish_age_ms_p50']} · "
              f"gap ảnh-model p50 {row['frame_pair_gap_ms_p50']} ms "
              f"(âm: {row['frame_pair_gap_am_n']})")
        print(f"    vẽ ô khi vật VẮNG {row['false_overlay_n']} (chuỗi dài nhất "
              f"{row['false_overlay_streak_max']})")
    if cap is not None:
        print(f"[so cặp] slot chung {cap['slot_chung_n']} · p50 {cap['p50_baseline']} → "
              f"{cap['p50_candidate']} · margin30% {cap['p50_margin_30']} ⇒ {cap['ket_luan']}")
    if bang["center_error_p50_n"] == 0 and bang["slot_gt_absent"] == 0:
        print("[LOI] không có slot nào chấm được (thiếu GT khớp input_seq) — artifact không dùng được")
        return 1

    if args.out:
        payload = {"schema": 1, "lenh": sys.argv, "do_luc": datetime.now().isoformat(timespec="seconds"),
                   **_provenance(), "gt": str(args.gt), "ket_qua": bang}
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[artifact] {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
