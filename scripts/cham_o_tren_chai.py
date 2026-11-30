"""Chấm MỘT lần chạy: ô của model có nằm trên CHAI (blob HSV) và có phủ MẶT (YuNet) không.

Vì sao có script này: triệu chứng "đưa vật ra khỏi khung thì ô bám sang mặt" chỉ được nói bằng SỐ nếu
ta chấm được từng bước của một phiên đã chạy. Đây là **proxy**, KHÔNG phải mIoU:

- `tren_chai` = ô model giao blob **màu nhãn tím** (HSV 118..168) > 30 % diện tích nhỏ hơn;
- `buoc_o_phu_mat_50` = ô model phủ ≥ 50 % diện tích **mặt** do YuNet tìm được (mẫu số là DIỆN TÍCH
  MẶT, khác cột `mat_phu` của cổng MẶT trong CSV — mẫu số là DIỆN TÍCH Ô ⇒ cấm so trực tiếp hai cột).

Cạm bẫy phải đọc kèm (AGENTS §6): HSV **chỉ** thấy chai khi nhãn tím hướng về camera ⇒
`chai_trong_khung` là **cận dưới**; các đoạn bị gọi là "vắng" gồm cả lúc chai quay mặt sau.

Dùng:
    python scripts/cham_o_tren_chai.py --cau-hinh demoip-base \
        --csv data/tmp_testbinh/demoip_base_metrics.csv --lenh "<lệnh đã chạy>" \
        --out data/tmp_testbinh/cham_demoip_base.json
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO))

from src.provenance import la_code_ban, mo_ta_bo_qua  # noqa: E402

# Dải HSV của NHÃN TÍM trên chai (đo trên clip test-binh, không phải màu chai).
LO = np.array([118, 60, 40], dtype=np.uint8)
HI = np.array([168, 255, 255], dtype=np.uint8)
# Ngưỡng coi "ô nằm trên chai": giao > 30 % diện tích nhỏ hơn (ô hoặc blob).
NGUONG_GIAO = 0.3
# Ngưỡng coi "ô phủ mặt": giao / diện tích Ô.
NGUONG_PHU_MAT = 0.5


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def ghi_provenance() -> dict:
    """`git_rev` + `git_dirty_code` (bool, bỏ `data/` + `.scratch/` — AGENTS §6/§8)."""
    porcelain = _git("status", "--porcelain")
    return {
        "git_rev": _git("rev-parse", "--short", "HEAD").strip(),
        "git_dirty": bool(porcelain.strip()),
        "git_dirty_code": la_code_ban(porcelain),
        "git_dirty_bo_qua": mo_ta_bo_qua(),
    }


def blob_chai(frame) -> tuple[int, int, int, int, int] | None:
    """Blob nhãn tím lớn nhất trông như THÂN CHAI (dài hơn rộng 1,3 lần)."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, LO, HI)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    tot = None
    for c in cnts:
        x, y, bw, bh = cv2.boundingRect(c)
        a = int(cv2.contourArea(c))
        if 5000 <= a <= 45000 and bh >= bw * 1.3:
            if tot is None or a > tot[0]:
                tot = (a, x, y, bw, bh)
    return tot


def _giao(o: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix = max(0.0, min(o[0] + o[2], b[0] + b[2]) - max(o[0], b[0]))
    iy = max(0.0, min(o[1] + o[3], b[1] + b[3]) - max(o[1], b[1]))
    return ix * iy


def cham(clip: Path, csv_path: Path, cau_hinh: str, lenh: str, model_mat: Path | None) -> dict:
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    want = {}
    for r in rows:
        want.setdefault(int(float(r["frame_idx"])), r)

    det = (cv2.FaceDetectorYN.create(str(model_mat), "", (720, 1280), 0.6, 0.3, 5000)
           if model_mat else None)

    kiem = []
    cap = cv2.VideoCapture(str(clip))
    idx = 0
    while want:
        ok, frame = cap.read()
        if not ok:
            break
        r = want.pop(idx, None)
        if r is not None:
            blob = blob_chai(frame)
            co_mask = float(r.get("mask_area") or 0) > 0
            if not r["center_x"]:
                kiem.append((idx, co_mask, False, blob is not None, None))
                idx += 1
                continue
            bw, bh = float(r["bbox_w"]), float(r["bbox_h"])
            o = (float(r["center_x"]) - bw / 2, float(r["center_y"]) - bh / 2, bw, bh)
            tren_chai = False
            if blob is not None:
                _, mx, my, mw, mh = blob
                inter = _giao(o, (mx, my, mw, mh))
                tren_chai = inter > NGUONG_GIAO * min(bw * bh, mw * mh)
            phu = None
            if det is not None:
                _, faces = det.detect(frame)
                if faces is not None:
                    best = 0.0
                    for f in faces:
                        if bw > 0:
                            best = max(best, _giao(o, tuple(f[:4])) / (bw * bh))
                    phu = best
            kiem.append((idx, co_mask, tren_chai, blob is not None, phu))
        idx += 1
    cap.release()

    co_mask = sum(1 for k in kiem if k[1])
    phu = [k[4] for k in kiem if k[4] is not None]
    buoc_phu = [int(k[0]) for k in kiem if (k[4] or 0) >= NGUONG_PHU_MAT]
    doan = []
    for k in kiem:
        trang_thai = ("chai+mask" if k[3] and k[1] and k[2] else
                      "chai,MASK_SAI" if k[3] and k[1] and not k[2] else
                      "chai,khong_mask" if k[3] and not k[1] else
                      "vang,co_mask" if k[1] else "vang,khong_mask")
        if doan and doan[-1][2] == trang_thai:
            doan[-1][1] = k[0]
        else:
            doan.append([k[0], k[0], trang_thai])

    return {
        "schema": 1,
        "cau_hinh": cau_hinh,
        **ghi_provenance(),
        "do_luc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "lenh": lenh,
        "csv": str(csv_path),
        "clip": str(clip),
        "buoc": len(kiem),
        "co_mask": co_mask,
        "chai_trong_khung": sum(1 for k in kiem if k[3]),
        "tren_chai": sum(1 for k in kiem if k[2]),
        "tren_chai_khi_co_mask": sum(1 for k in kiem if k[1] and k[2]),
        "buoc_o_phu_mat_50": buoc_phu,
        "buoc_o_phu_mat_n": len(buoc_phu),
        # BẮT BUỘC có mẫu số: `buoc_o_phu_mat_50` chỉ đếm được trên các bước CÓ ô (bước không có
        # `center_x` thì không chấm). Thiếu `phu_mat_n` thì "33/215" và "33/320" là hai tỉ lệ khác
        # nhau mà cùng một con số (AGENTS §6: 0/None ≠ đã đo).
        "phu_mat_n": len(phu),
        "phu_mat_max": float(max(phu)) if phu else None,
        "doan": [{"dau": a, "cuoi": b, "trang_thai": t} for a, b, t in doan],
        "cach_cham": (f"o model vs blob TIM (HSV 118..168, giao > {NGUONG_GIAO} dien tich nho hon) = "
                      "'tren_chai'; o model vs mat (YuNet 2023mar, 0.6) = 'phu_mat' voi mau so la "
                      "DIEN TICH O (khac cot mat_phu cua cong MAT trong CSV)"),
        "canh_bao": ("HSV chi thay chai khi NHAN TIM huong ve camera => 'chai_trong_khung' la CAN "
                     "DUOI; cac doan 'vang' gom ca luc chai bi quay mat sau (nhan trang). "
                     "Day la PROXY, khong phai mIoU mask vs GT"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Chấm ô model có nằm trên chai / có phủ mặt không.")
    ap.add_argument("--cau-hinh", required=True, help="nhãn cho lần chạy (khoá để gộp)")
    ap.add_argument("--csv", type=Path, required=True, help="metrics CSV của chính lần chạy đó")
    ap.add_argument("--clip", type=Path, default=Path("data/tmp_testbinh/chai_vaolai.mp4"))
    ap.add_argument("--lenh", default="", help="lệnh đã chạy (ghi nguyên văn vào artifact)")
    ap.add_argument("--model-mat", type=Path, default=None, help="ONNX YuNet (mặc định: models/face/*.onnx)")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()

    model = a.model_mat
    if model is None:
        ung = sorted(Path("models/face").glob("*.onnx")) if Path("models/face").exists() else []
        model = ung[0] if ung else None
        if model is None:
            print("[cham] KHONG co model mat => cot 'phu_mat' se la None (chua do, khong phai 0)",
                  file=sys.stderr)

    payload = cham(a.clip, a.csv, a.cau_hinh, a.lenh, model)
    out = a.out or Path(f"data/tmp_testbinh/cham_{a.cau_hinh}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"buoc={payload['buoc']} co_mask={payload['co_mask']} chai_trong_khung={payload['chai_trong_khung']}")
    print(f"tren_chai={payload['tren_chai']} khi co mask={payload['tren_chai_khi_co_mask']}/{payload['co_mask']}")
    if payload["phu_mat_max"] is not None:
        print(f"o phu mat >= {NGUONG_PHU_MAT}: {len(payload['buoc_o_phu_mat_50'])}/{payload['phu_mat_n']}"
              f" buoc cham duoc (tong {payload['buoc']})  max={payload['phu_mat_max']:.2f}")
    print(f"artifact: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
