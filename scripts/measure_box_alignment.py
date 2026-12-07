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
#: Sàn baseline: dưới ngưỡng này coi như 0 ⇒ KHÔNG suy tỉ lệ cải thiện.
#:
#: Vì sao KHÔNG phải 1e-9 (bản đầu): 1e-9 chỉ bắt được baseline ĐÚNG BẰNG 0. Đo được baseline
#: 0,001 (= 0,29 px) vẫn cho `pass` — đúng bẫy mà docstring của `so_cap` nói phải chặn.
#:
#: Căn cứ chọn 0,02: nhiễu TÂM của CHÍNH GT, đo bằng centroid THẬT của 2 mask tô lại trên cùng
#: frame của `clip_be2` (`docs/gt/vat_be_vaolai` vs `docs/gt/be2_lan2`, intra-labeler):
#:
#:   frame    tâm A          tâm B          lệch    hộp        chéo    chuẩn hoá
#:   0        (262,5;262,6)  (264,7;260,9)   2,8 px  134×254    287,2   0,0099
#:   344      (353,5;270,8)  (353,2;278,8)   8,0 px  285×414    502,6   0,0159
#:
#: ⇒ nhiễu tâm THẬT là **0,0099–0,0159**, KHÔNG phải 0,053. Bản trước suy tâm từ chênh DIỆN TÍCH
#: (9,1–9,7 %) → ra 0,053–0,097, **sai 4–6 lần**: diện tích lệch vì BIÊN mask khác nhau, centroid
#: gần như không đổi. Artifact `gt_noise_be2` không chứa toạ độ tâm nên không được suy ra từ nó.
#:
#: 0,02 = ~5,7 px trên ô clip_be2 = khoảng 2× nhiễu tâm tối đa (0,0159) — đủ lớn để chặn
#: baseline nằm trong dải nhiễu, đủ nhỏ để không chặn baseline thật (≥ 0,02 = ≥ 5,7 px vẫn phát
#: hiện được). Clip khác PHẢI đo `scripts/gt_noise.py` riêng rồi truyền `--san-baseline`
#: (AGENTS §6: nhiễu GT đo theo từng clip).
_SAN_BASELINE = 0.02
#: Sàn mẫu cho phép so cặp (plan 05-12 §"Quy tắc uncertainty"): dưới ngưỡng ⇒ `inconclusive`.
#: Vì sao 30: cùng ngưỡng `drift_samples.MIN_SAMPLES` của repo cho mọi p05/p95 công bố.
MIN_SLOTS = 30


# --------------------------------------------------------------------------- đọc dữ liệu


def doc_trace(path) -> tuple[dict, list, int]:
    """Đọc JSONL → `(publish theo vos_seq, danh sách render, số dòng hỏng)`.

    Số dòng hỏng PHẢI trả ra (P1 review 05-12): trace bị hai thread ghi; nếu file hỏng mà im lặng
    thì scorer báo "thiếu slot" và người đọc tưởng model bỏ frame, thay vì "trace hỏng".
    """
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
    return pub, renders, hong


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
    slot_occluded = 0
    so_net_dut = 0
    slot_gt_suy_bien = 0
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
                continue        # KHÔNG reset streak ở đây: chuỗi absent liền nhau phải nối tiếp
            else:
                # Bị che mà vẫn vẽ ô: KHÔNG phải "báo sai" (vật vẫn ở đó) nhưng cũng KHÔNG chấm
                # được vị trí ⇒ đếm riêng và cắt chuỗi false-overlay (P2#8 review 05-12).
                slot_occluded += 1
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
            # Lỗi MODEL phải chấm với GT của CHÍNH ảnh mà model đã ăn (`p["input_seq"]`), không
            # phải `g` của frame đang render. Model trễ 3 frame ⇒ dùng `g` sẽ cộng lag vào lỗi model
            # và đọc thành "model tệ" (P1 review 05-12).
            mb = p.get("bbox")
            g_in = gt.get(int(p["input_seq"])) if p.get("input_seq") is not None else None
            if mb and tuple(mb) != (0, 0, 0, 0) and isinstance(g_in, list):
                err_model.append(sai_so_tam(mb, g_in))
        # Ô NÉT LIỀN (`drawn_tin_cay`) mới được tính vào phép "bám sát"; nét đứt "nghi"/"chưa xác
        # minh" vẫn là một ô ĐƯỢC VẼ (vào `all_vis`/false-overlay) nhưng KHÔNG phải ô đã kiểm
        # (P2#6 vòng 2 review 05-12). Trace cũ/thiếu khoá ⇒ rơi về `drawn`.
        tin_cay = bool(row.get("drawn_tin_cay", drawn))
        if drawn and body:
            co_o += 1          # mẫu số "có ô vẽ ra" — gồm cả nét đứt
        if drawn and body and not tin_cay:
            so_net_dut += 1        # có vẽ nhưng là ô nét đứt (chưa kiểm) — phải báo riêng
        if tin_cay and body:
            e = sai_so_tam(body, g)
            err_ve.append(e)
            all_vis.append(1.0 - iou(body, g))
            # CHỈ slot có ô mới vào `_per_slot` ⇒ phép so cặp tự động chạy trên giao "có ô ở cả
            # hai nhánh". Ẩn ô sẽ KHÔNG làm nó rơi khỏi mẫu số chung mà chỉ làm mất slot đó.
            # Khoá slot theo `render_seq` (một LẦN VẼ) khi có, để p50 (đếm mỗi lần vẽ) và phép so
            # cặp dùng CÙNG đơn vị mẫu. Khoá theo `input_seq` thì nguồn chậm hơn nhịp vẽ (frame bị
            # lặp) làm p50 nặng ký mà `slot_chung_n` thì không (P3#6 vòng 2 review 05-12).
            # Khoá slot = (input_seq, lần vẽ thứ k của frame đó). Dùng MỘT mình `render_seq` thì
            # hai phiên không đồng bộ nhịp (SAM 2 không tất định) ghép "lần vẽ thứ i" của A với
            # frame NGUỒN khác của B ⇒ so cặp so hai ảnh khác nhau (P2 vòng 3 review 05-12).
            _lan_ve = row.get("render_seq")
            _khoa = (int(seq), int(_lan_ve) if _lan_ve is not None else None)
            # GT suy biến (ô rộng/cao 0) cho `sai_so_tam = nan`; để lọt vào `per_slot` thì `mean_delta`
            # thành NaN và artifact ghi literal `NaN` (JSON không chuẩn). Bỏ slot đó, đếm riêng.
            if math.isnan(e):
                slot_gt_suy_bien += 1
            else:
                per_slot[_khoa] = {"err": e, "iou": iou(body, g), "input_seq": int(seq)}
        else:
            # Không có ô TIN CẬY khi GT CÓ vật ⇒ phạt đúng 1 cho all-visible loss (KHÔNG lấy khỏi
            # mẫu số), nhưng KHÔNG vào `_per_slot` — nếu vào, ẩn ô sẽ "cải thiện" phép so cặp.
            all_vis.append(1.0)

    p50, n50 = _pct([e for e in err_ve if not math.isnan(e)], 0.50)
    p95, n95 = _pct([e for e in err_ve if not math.isnan(e)], 0.95)
    gap_am = [g for g in frame_gap if g < 0]
    return {
        "so_render": len(renders),
        "so_render_co_o": co_o,
        "slot_thieu_gt": slot_thieu_gt,
        "slot_gt_absent": slot_absent,
        "slot_gt_occluded": slot_occluded,
        # Ô NÉT ĐỨT (nghi/chưa xác minh): hiện bị chấm `all_vis = 1.0` như "không vẽ gì" ⇒ phải
        # công bố số này, nếu không "vẽ nét đứt đúng vật" không phân biệt được với "không vẽ".
        "so_render_net_dut": so_net_dut,
        # GT có diện tích 0 ⇒ khoảng cách tâm không định nghĩa; đếm để không mất dấu âm thầm.
        "slot_gt_suy_bien": slot_gt_suy_bien,
        # `None` khi KHÔNG có frame absent nào — "0 lần vẽ nhầm" trên 0 frame absent là 0 GIẢ
        # (AGENTS §6). Muốn đọc 0 thật thì phải có `slot_gt_absent > 0`.
        "false_overlay_n": false_overlay if slot_absent else None,
        "false_overlay_streak_max": longest if slot_absent else None,
        "center_error_p50": p50,
        "center_error_p50_n": n50,
        "center_error_p95": p95,
        "center_error_p95_n": n95,
        # Lọc NaN ở ĐÂY nữa: `sai_so_tam` trả NaN khi GT suy biến (đường chéo 0) và GT đó CHẠM TỚI
        # được nhánh model — để lọt thì `_pct` trả NaN và `json.dumps(allow_nan=False)` NÉM ở cuối
        # phiên, mất cả artifact sau một lượt A/B dài (P2-1 vòng 5 review 05-12).
        "center_error_model_p50": _pct([e for e in err_model if not math.isnan(e)], 0.50)[0],
        "center_error_model_n": sum(1 for e in err_model if not math.isnan(e)),
        "center_error_model_nan_n": sum(1 for e in err_model if math.isnan(e)),
        "alignment_loss_all_visible": round(st.mean(all_vis), 6) if all_vis else None,
        "alignment_loss_n": len(all_vis),
        "result_data_age_ms_p50": _pct(age_data, 0.50)[0],
        "result_data_age_ms_p95": _pct(age_data, 0.95)[0],
        "result_data_age_ms_n": len(age_data),
        "result_publish_age_ms_p50": _pct(age_pub, 0.50)[0],
        "result_publish_age_ms_n": len(age_pub),
        "frame_pair_gap_ms_p50": _pct(frame_gap, 0.50)[0],
        "frame_pair_gap_ms_n": len(frame_gap),
        # Gap âm = ảnh đang vẽ CŨ hơn ảnh input của kết quả ⇒ bình thường khi kết quả tươi hơn frame
        # đang hiển thị, KHÔNG tự là "mapping sai". Chỉ đếm, không clamp về 0; xem `frame_pair_gap_am_n`
        # cùng dấu với `vos_seq`/`input_seq` để phán đoán.
        "frame_pair_gap_am_n": len(gap_am),
        "frame_pair_gap_am_min": round(min(gap_am), 3) if gap_am else None,
        "_per_slot": per_slot,
    }


# --------------------------------------------------------------------------- so cặp


def so_cap(a: dict, b: dict, san_baseline: float | None = None) -> dict:
    """So CẶP trên GIAO slot có ô ở cả hai nhánh — chống "ẩn ô xấu cho median đẹp".

    Ngưỡng tương đối dùng **decision margin** `C − 0,70×B` (plan 05-12): đo `Δ` một mình thì hai
    bản GT có cùng Δ nhưng baseline khác nhau lại cho kết luận trái ngược. Baseline ≈ 0 ⇒ tỉ lệ
    KHÔNG định nghĩa (0 → 0 không phải "giảm 30 %") ⇒ `inconclusive`, không phải `pass`.
    """
    sa, sb = a["_per_slot"], b["_per_slot"]
    # Giao theo CÙNG frame nguồn. Với khoá (input_seq, lần vẽ) thì `set & set` đã đủ; nếu trace cũ
    # chỉ có `input_seq` thì điều kiện dưới vẫn đúng, còn nếu khoá lệch kiểu thì lọc thêm cho chắc.
    chung = sorted(k for k in (set(sa) & set(sb))
                   if sa[k]["input_seq"] == sb[k]["input_seq"])
    if not chung:
        return {"slot_chung_n": 0, "p50_baseline": None, "p50_candidate": None, "mean_delta": None,
                "delta_cung_dau_n": 0, "p50_margin_30": None, "ket_luan": "inconclusive",
                "ly_do": "không có slot nào có ô ở CẢ hai nhánh"}
    ea = [sa[k]["err"] for k in chung]
    eb = [sb[k]["err"] for k in chung]
    da = [sb[k]["err"] - sa[k]["err"] for k in chung
          if not (math.isnan(sa[k]["err"]) or math.isnan(sb[k]["err"]))]
    base_p50, _ = _pct(ea, 0.50)
    cand_p50, _ = _pct(eb, 0.50)
    margin = None if base_p50 is None else round(cand_p50 - 0.70 * base_p50, 6)
    out = {
        "slot_chung_n": len(chung),
        "p50_baseline": base_p50,
        "p50_candidate": cand_p50,
        "mean_delta": round(st.mean(da), 6) if da else None,
        "delta_cung_dau_n": sum(1 for d in da if d < 0),
        "p50_margin_30": margin,
    }
    if len(chung) < MIN_SLOTS:
        out["ket_luan"] = "inconclusive"
        out["ly_do"] = f"chỉ {len(chung)} slot chung (< {MIN_SLOTS}) ⇒ chưa đủ mẫu, không pass"
        return out
    _san = _SAN_BASELINE if san_baseline is None else float(san_baseline)
    if base_p50 is None or base_p50 <= _san:
        out["ket_luan"] = "inconclusive"
        out["ly_do"] = (f"baseline ≤ sàn {_san:g} ⇒ không phân biệt được với nhiễu GT, "
                        f"tỉ lệ KHÔNG định nghĩa (KHÔNG phải 'đã giảm 30 %')")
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


def _ghi_artifact(args, payload) -> None:
    """Ghi artifact JSON. `allow_nan=False`: thà NÉM còn hơn ghi literal `NaN` (không phải JSON
    chuẩn; `jq`/pandas đọc thành NA và mất dấu "chưa đo"). Mọi chỗ sinh NaN đã lọc."""
    if not args.out:
        return
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(f"[artifact] {args.out}")


# --------------------------------------------------------------------------- không cần GT


def tre_do_lam_muot(renders, pub) -> dict:
    """Độ lệch giữa ô VẼ và ô MODEL của cùng kết quả — KHÔNG cần GT.

    Vì sao có: muốn biết "τ có làm ô đuổi sau vật" thì phải chấm với vật thật (cần GT, tốn công
    tô). Nhưng có một phần trả lời được ngay: bộ làm mượt (EMA) cố tình vẽ một ô **nằm giữa** ô cũ
    và ô mới ⇒ lệch so với ô model chính là cái giá của làm mượt. Số này **không** nói ô có bám đúng
    vật hay không (model có thể sai sẵn), chỉ nói làm mượt thêm bao nhiêu trễ. Đừng trích nó như
    "độ chính xác" (AGENTS §6).
    """
    diffs, goc = [], []
    for row in renders:
        body = row.get("bbox_draw")
        mb = row.get("bbox_model")
        if not body or not mb or tuple(mb) == (0, 0, 0, 0):
            continue
        cheo = math.hypot(mb[2] - mb[0], mb[3] - mb[1])
        if cheo <= 0:
            continue
        d = sai_so_tam(body, mb)
        if math.isnan(d):
            continue
        diffs.append(d)
        # Lệch TRUNG VỊ khi ô vẽ != ô model ⇒ chắc chắn do bộ lọc, không do model
        goc.append(0.0 if tuple(body) == tuple(mb) else d)
    p50, n = _pct(diffs, 0.50)
    return {
        "lech_ve_vs_model_p50": p50,
        "lech_ve_vs_model_p95": _pct(diffs, 0.95)[0],
        "lech_ve_vs_model_n": n,
        "so_lan_ve_bang_model": sum(1 for g in goc if g == 0.0),
        "so_lan_ve_lech_model": sum(1 for g in goc if g > 0.0),
    }


# --------------------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    """Dựng parser — tách khỏi `main()` để test được cờ mà không cần chạy chấm điểm.

    Cùng lý do `tools/run_live.build_parser`: test gọi `build_parser().parse_args([...])` thay vì
    `main()` (main đọc file trace/GT thật).
    """
    ap = argparse.ArgumentParser(description="Chấm bám sát ô vẽ ra từ trace --box-trace + GT.")
    ap.add_argument("--trace", nargs="+", required=True, help="1 file (chấm) hoặc 2 file (so cặp)")
    ap.add_argument("--gt", default=None,
                    help="JSON GT theo input_seq. BỎ TRỐNG ⇒ chỉ chạy phần không cần GT "
                         "(trễ do làm mượt + tuổi dữ liệu, KHÔNG phải độ chính xác)")
    ap.add_argument("--out", default=None, help="ghi artifact JSON")
    ap.add_argument("--san-baseline", type=float, default=_SAN_BASELINE,
                    help=f"sàn baseline (đơn vị: lỗi tâm chuẩn hoá). Dưới ngưỡng ⇒ inconclusive "
                         f"vì không phân biệt được với nhiễu GT. Mặc định {_SAN_BASELINE} = nhiễu "
                         f"tâm của chính clip_be2; clip khác dùng `scripts/gt_noise.py` để đo")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if len(args.trace) not in (1, 2):
        raise SystemExit("[LOI] --trace nhận 1 hoặc 2 file (2 file = so cặp)")

    gt = doc_gt(args.gt) if args.gt else None
    ket_qua = []
    for path in args.trace:
        pub, renders, hong = doc_trace(path)
        cham_nhanh = (cham(renders, pub, gt) if gt is not None
                      else tre_do_lam_muot(renders, pub))
        cham_nhanh["trace"] = Path(path).name
        cham_nhanh["so_dong_hong"] = hong
        if hong:
            print(f"[canh-bao] {Path(path).name}: bỏ {hong} dòng JSON hỏng — số slot dưới đây THIẾU "
                  f"theo đúng số đó, không phải model bỏ frame")
        ket_qua.append(cham_nhanh)

    bang = {k: v for k, v in ket_qua[0].items() if k != "_per_slot"}
    cap = None
    if len(ket_qua) == 2:
        cap = so_cap(ket_qua[0], ket_qua[1], san_baseline=args.san_baseline)
        bang["candidate"] = {k: v for k, v in ket_qua[1].items() if k != "_per_slot"}
        bang["so_cap"] = cap

    if gt is None:
        for row in ket_qua:
            print(f"[{row['trace']}] ô vẽ vs ô model: p50 {row['lech_ve_vs_model_p50']} "
                  f"(n={row['lech_ve_vs_model_n']}) · p95 {row['lech_ve_vs_model_p95']} · "
                  f"vẽ đúng model {row['so_lan_ve_bang_model']} / lệch "
                  f"{row['so_lan_ve_lech_model']} lần")
        print("[lưu ý] đây là TRỄ DO LÀM MƯỢT (không cần GT), KHÔNG phải độ chính xác bám vật.")
        _ghi_artifact(args, {"schema": 1, "lenh": sys.argv,
                            "do_luc": datetime.now().isoformat(timespec="seconds"),
                            **_provenance(), "gt": None,
                            "ket_qua": [{k: v for k, v in r.items() if k != "_per_slot"}
                                        for r in ket_qua]})
        return 0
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
        _ghi_artifact(args, {"schema": 1, "lenh": sys.argv,
                             "do_luc": datetime.now().isoformat(timespec="seconds"),
                             **_provenance(), "gt": str(args.gt), "ket_qua": bang})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
