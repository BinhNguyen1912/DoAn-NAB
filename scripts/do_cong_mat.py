"""Đo cổng MẶT (`src/face_guard.CongMat`, 28-11-2026) trên các phiên ĐÃ GHI.

Vì sao có script này: con số "cổng bắt đúng ca bám mặt / báo oan bao nhiêu" trong
`docs/task/28-11-2026-cong-mat.md` phải tái lập được (AGENTS §6) — mà nguồn gốc các phiên là
relay snapshot HTTP (đã tắt), nên chỉ còn bản ghi màn hình `data/<phiên>.mp4` + `_metrics.csv`.

Cách làm (KHÔNG cần SAM 2, không cần model segment):
  1. `_metrics.csv` cho ô từng bước (`center_x/center_y/bbox_w/bbox_h`) — đúng `result.bbox`.
  2. `data/<phiên>.mp4` cho ảnh; dò mặt bằng YuNet trên TỪNG frame (ảnh đã bị vẽ overlay của
     phiên gốc ⇒ số dưới đây là CẬN DƯỚI: mặt bị mask tô/ô đè có thể không dò được).
  3. Ánh xạ bước → frame video bằng CỘNG DỒN `latency_ms` rồi × 30 fps (AGENTS §6: chia đều
     lệch tới 12 s ở phiên có bước dài).

Dùng:
    ./.venv/bin/python scripts/do_cong_mat.py demoip_1127-220109 demoip_1127-220002 …
    → in bảng theo phiên + ghi `data/cong_mat_<ngày>_metrics.json` (CHỈ tổng hợp)
    Thêm `--chi-tiet` để ghi cả từng bước (`f`, `phu`, `chua`, `tam`) — cần khi soi một đoạn.
"""
import csv
import datetime
import json
import os
import sys

import cv2

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.face_guard import (NGUONG_PHU_MAT, NGUONG_PHU_O,  # noqa: E402
                            SO_BUOC_XAC_NHAN, phan_bi_phu)

MODEL = os.path.join(REPO_ROOT, "models", "face", "face_detection_yunet_2023mar.onnx")
RECORD_FPS = 30.0


def nap_buoc(csv_path):
    """Các dòng CSV (giữ nguyên chuỗi) — đơn vị dữ liệu của script."""
    with open(csv_path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def map_frame_idx(rows, n_frames, fps=RECORD_FPS):
    """Bước VOS → chỉ số frame trong video ghi (CỘNG DỒN `latency_ms`, không chia đều)."""
    ra, t = [], 0.0
    for r in rows:
        t += float(r["latency_ms"] or 0.0) / 1000.0
        ra.append(min(n_frames - 1, max(0, int(round(t * fps)))))
    return ra


def o_tu_dong(r):
    """`(x, y, w, h)` của ô đang bám ở một dòng CSV; `None` = dòng không có ô."""
    try:
        cx, cy = float(r["center_x"]), float(r["center_y"])
        bw, bh = float(r["bbox_w"]), float(r["bbox_h"])
    except (TypeError, ValueError):
        return None
    if bw <= 0 or bh <= 0:
        return None
    return (cx - bw / 2.0, cy - bh / 2.0, bw, bh)


def doan_lien_tiep(co: list) -> list:
    """`[(chỉ_số_đầu, chỉ_số_cuối), …]` của các đoạn `True` LIÊN TIẾP trong `co`."""
    ra, start = [], None
    for i, v in enumerate(co):
        if v and start is None:
            start = i
        elif not v and start is not None:
            ra.append((start, i - 1))
            start = None
    if start is not None:
        ra.append((start, len(co) - 1))
    return ra


def chop(co: list, so_buoc: int = SO_BUOC_XAC_NHAN) -> list:
    """Giữ lại đoạn dài ≥ `so_buoc` (mô phỏng luật "2 bước liên tiếp mới ẩn" của `CongMat`)."""
    ra = [False] * len(co)
    for a, b in doan_lien_tiep(co):
        if b - a + 1 >= so_buoc:
            for i in range(a, b + 1):
                ra[i] = True
    return ra


def do_phien(session, model=MODEL):
    """Đo 1 phiên: `[{f, phu, chua, tam}, …]` hoặc `None` nếu video hỏng/rỗng."""
    rows = nap_buoc(os.path.join(REPO_ROOT, "data", f"{session}_metrics.csv"))
    det = cv2.FaceDetectorYN_create(model, "", (320, 320), score_threshold=0.6,
                                    nms_threshold=0.3, top_k=5000)
    cap = cv2.VideoCapture(os.path.join(REPO_ROOT, "data", f"{session}.mp4"))
    faces = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        det.setInputSize((frame.shape[1], frame.shape[0]))
        _, found = det.detect(frame)
        faces.append([] if found is None else
                     [(float(b[0]), float(b[1]), float(b[2]), float(b[3])) for b in found])
    cap.release()
    if not faces:
        return None
    ra = []
    for r, idx in zip(rows, map_frame_idx(rows, len(faces))):
        o = o_tu_dong(r)
        phu, chua, tam = phan_bi_phu(o, faces[idx]) if o else (0.0, 0.0, False)
        ra.append({"f": int(r["frame_idx"]), "fr": idx, "phu": round(phu, 3),
                   "chua": round(chua, 3), "tam": bool(tam)})
    return ra


def tong_hop(buoc) -> dict:
    """Đếm số bước từng luật bắt + trước/sau luật "chớp 2 bước"."""
    tho = [b["phu"] >= NGUONG_PHU_O for b in buoc]
    moi = [b["tam"] and b["phu"] >= NGUONG_PHU_O and b["chua"] >= NGUONG_PHU_MAT for b in buoc]
    sau_chop = chop(moi)
    return {
        "n": len(buoc),
        "tho_n": sum(tho),
        "moi_n": sum(moi),
        "sau_chop_n": sum(sau_chop),
        "doan_moi": [(buoc[a]["f"], buoc[b]["f"]) for a, b in doan_lien_tiep(moi)],
        "doan_sau_chop": [(buoc[a]["f"], buoc[b]["f"]) for a, b in doan_lien_tiep(sau_chop)],
    }


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    chi_tiet = "--chi-tiet" in argv
    sessions = [a for a in argv if a != "--chi-tiet"]
    if not sessions:
        print(__doc__)
        return 1
    ket, hong = {}, []
    for s in sessions:
        buoc = do_phien(s)
        if buoc is None:
            hong.append(s)
            print(f"{s}: video HỎNG/rỗng — bỏ (không phải 0 lần bắt)")
            continue
        kh = tong_hop(buoc)
        # Mặc định CHỈ ghi tổng hợp: 3 425 bước × 5 trường làm file 340 KB toàn số lẻ, trong khi
        # thứ cần tái lập là "bắt bao nhiêu bước, ở đoạn nào". `--chi-tiet` khi cần soi từng bước.
        ket[s] = {**kh, **({"buoc": buoc} if chi_tiet else {})}
        n = max(1, kh["n"])
        print(f"{s}: n={kh['n']} | thô {kh['tho_n']} ({100.0*kh['tho_n']/n:.1f}%)"
              f" | cổng {kh['moi_n']} ({100.0*kh['moi_n']/n:.1f}%)"
              f" | chớp-{SO_BUOC_XAC_NHAN} {kh['sau_chop_n']} ({100.0*kh['sau_chop_n']/n:.1f}%)")
        print(f"   đoạn bắt sau chớp: {kh['doan_sau_chop']}")
    stamp = datetime.date.today().isoformat()
    out = os.path.join(REPO_ROOT, "data", f"cong_mat_{stamp}_metrics.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"ngay": stamp, "nguong": {"phu": NGUONG_PHU_O, "chua": NGUONG_PHU_MAT,
                                             "so_buoc": SO_BUOC_XAC_NHAN},
                   "phien": ket, "video_hong": hong}, f, ensure_ascii=False, indent=1)
    print(f"[ghi] {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
