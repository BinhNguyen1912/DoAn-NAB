#!/usr/bin/env python3
"""So sánh `min_obj_score_logits` −1 (hiện tại) vs 0 trên ĐÚNG thao tác "vật rời khung → mặt vào".

Vì sao cần (04-12, phiên `demoip_1204-083301`): người dùng báo *"khi mất dấu nó lại focus vào mặt"*.
Đọc CSV phiên đó: **23/201** frame có mask vẽ lại là ô phủ MẶT; `score` của chúng nằm trong **(−1, 0]**
— đúng vùng mà `min_obj_score_logits = -1` KHÔNG zero-hoá mask. Ngưỡng 0 sẽ zero hoá và gắn
`no_obj_embed` vào ký ức thay vì đặc trưng khuôn mặt (`sam2_base._encode_new_memory`).

Nhưng `AGENTS.md` đã ghi ngưỡng 0 từng làm clip tổng hợp **bịa mask 1/5 frame** (so với 0/5 ở −1)
⇒ KHÔNG được tuyên bố trước khi đo. Script này là phép đo đó.

Hai giai đoạn, cố ý tách ra: nguồn LIVE không replay được, mà bắt người dùng diễn lại thao tác nhiều
lần là cách chắc chắn nhất để hai lần chạy không còn so sánh được.

  # 1) CHỈ MỘT LẦN diễn: chọn remote → đưa ra khỏi khung → để MẶT trong khung ~5 s → đưa remote về
  ./run dien-tap-mat            # hoặc: <python> scripts/ab_min_obj_score.py --ghi

  # 2) chạy 3 cặp chèn kẽ trên clip vừa ghi (headless, không cần webcam)
  <python> scripts/ab_min_obj_score.py --chay

Đọc kết quả cho đúng (AGENTS §6):
- `o_phu_mat` = số FRAME có mask vẽ mà ô bị MẶT phủ ≥ ngưỡng. Đây là triệu chứng người dùng thấy.
- `bam_dung` = số frame có mask và ô KHÔNG phủ mặt. **Không** chứng minh bám đúng vật (cần GT), chỉ
  nói "không bám vào mặt"; muốn nói "bám đúng" phải chấm mIoU.
- `mat_dau_ke_tiep` = sau mỗi đợt mask rỗng, lần có mask kế tiếp có phủ mặt không. Đây mới là câu
  "mất dấu rồi nó bám vào đâu".
- Cùng một clip ⇒ so CẶP theo frame được; vẫn phải nêu 3 lần/cấu hình và đọc `±`.
"""

from __future__ import annotations

import argparse
import json
import statistics as st
import subprocess
import sys
from pathlib import Path

import cv2

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.face_guard import BoDoMat  # noqa: E402
from src.provenance import la_code_ban  # noqa: E402

PY = sys.executable
#: Hai mức phải so. `-1` = mặc định của config SAMURAI đang ship; `0` = ứng viên.
MUC = (-1, 0)
#: Số cặp chèn kẽ. 1 cặp chỉ là n=1 — §6 cấm kết luận.
SO_CAP = 3
NGUONG_PHU = 0.5     # phần diện tích MẶT bị ô phủ (cùng ngưỡng `do_bam_sang_mat.py`)
#: Khung lấy mẫu mặt trên video đã ghi. Dò YuNet mọi frame rất đắt (~11 ms × n); mỗi 2 frame là đủ để
#: bắt "ô phủ mặt" vì mask được vẽ lặp vài frame hiển thị cho mỗi bước VOS.
MOI_FRAME_MAT = 2


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=_REPO, capture_output=True, text=True,
                              timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _provenance() -> dict:
    rev = _git("rev-parse", "--short", "HEAD") or None
    return {"git_rev": rev, "git_dirty_code": la_code_ban(_git("status", "--porcelain"))}


# --------------------------------------------------------------------------- giai đoạn 1: ghi
def ghi(args) -> int:
    """Ghi clip diễn tập từ relay/webcam. KHÔNG nạp model ⇒ nhanh, và giữ được khung 640×480 gốc."""
    nguon = args.source
    if nguon is None:
        # Dùng đúng nguồn mà `./run demoip` dùng: ảnh JPEG rời từ relay.
        try:
            nguon = subprocess.run(["bash", "scripts/cam_relay.sh", "snapurl"], cwd=_REPO,
                                   capture_output=True, text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            nguon = ""
    if not nguon:
        print("[loi] không lấy được URL relay. Chạy `./run relay start` trước, hoặc truyền "
              "--source <0|URL|file>.", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [PY, "scripts/record_raw.py", "--source", str(nguon), "--seconds",
           str(args.seconds), "--out", str(out)]
    print("[ghi] lệnh:", " ".join(cmd), flush=True)
    print("""
=== HƯỚNG DẪN DIỄN (một lần, ~25 giây) ===
 1. Giơ remote trắng trước camera, giữ yên 3-4 s (để chọn ô ở bước sau).
 2. Đưa remote RA KHỎI KHUNG (xuống dưới hoặc sang bên).
 3. Để KHUÔN MẶT của bạn trong khung ~5 s  ← đây là phần đang gây lỗi.
 4. Đưa remote VÀO LẠI, giữ yên ~4 s.
 5. Hết giờ thì đứng yên cho script tự dừng.
KHÔNG cần bấm gì trong lúc diễn — clip thô được ghi, model chạy sau.
""", flush=True)
    rc = subprocess.run([*cmd[:-4], "--out", str(out)], cwd=_REPO).returncode
    if rc != 0:
        print(f"[loi] ghi thất bại (mã {rc})", file=sys.stderr)
        return rc
    print(f"[ghi] xong: {out}")
    print("[ghi] bước tiếp: chạy `--chay --clip " + str(out) + "`")
    print("[ghi] Nhớ CHỌN Ô trên frame đầu của clip này bằng `./run demoip --source <clip>` "
          "(hoặc truyền --bbox x,y,w,h) — hộp của phiên cũ không dùng lại được vì cảnh đã khác.")
    return 0


# --------------------------------------------------------------------------- giai đoạn 2: chạy
def _chay_mot(clip: Path, bbox: str, muc: int, outdir: Path, max_frames: int) -> Path:
    """Một lần chạy headless. Trả đường dẫn CSV."""
    csv_path = outdir / "metrics.csv"
    if csv_path.is_file():
        print(f"  [bỏ qua] đã có {csv_path}")
        return csv_path
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = [
        PY, "tools/run_live.py",
        "--source", str(clip),
        "--bbox", bbox,
        "--image-size", "192",
        "--mask-threshold", "-1.0",       # cùng cấu hình với `./run demoip`
        "--no-reid",                       # đường demo đang ship
        "--min-obj-score-logits", str(muc),
        "--max-frames", str(max_frames),
        "--metrics-csv", str(csv_path),
        "--metrics-summary", str(outdir / "summary.json"),
    ]
    print("  [chạy]", " ".join(cmd[1:]), flush=True)
    with (outdir / "run.log").open("w", encoding="utf-8") as fh:
        rc = subprocess.run(cmd, cwd=_REPO, stdout=fh, stderr=subprocess.STDOUT).returncode
    if rc != 0 or not csv_path.is_file():
        raise SystemExit(f"[loi] lần chạy thất bại (mã {rc}); xem {outdir/'run.log'}")
    return csv_path


def _do_mat(clip: Path, moi: int = MOI_FRAME_MAT):
    """Dò mặt trên video đã ghi. Trả dict {frame_idx: faces}."""
    bo = BoDoMat()
    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        raise SystemExit(f"[loi] không mở được {clip}")
    ra, i, n = {}, 0, 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if i % moi == 0:
            ra[i] = list(bo.detect(fr) or ())
            n += 1
        i += 1
    cap.release()
    if n == 0:
        raise SystemExit(f"[loi] {clip} không có frame")
    return ra, i


def _phu_mat(bbox_xywh, faces, nguong=NGUONG_PHU) -> float:
    """Phần diện tích MẶT bị ô phủ (0..1) — cùng đại lượng `do_bam_sang_mat.py`."""
    x, y, w, h = (float(v) for v in bbox_xywh[:4])
    if w <= 0 or h <= 0 or not faces:
        return 0.0
    tot = 0.0
    for fx, fy, fw, fh in faces:
        ix = max(0.0, min(x + w, fx + fw) - max(x, fx))
        iy = max(0.0, min(y + h, fy + fh) - max(y, fy))
        if fw * fh > 0:
            tot = max(tot, (ix * iy) / (fw * fh))
    return tot


def _doc_csv(p: Path) -> list[dict]:
    import csv
    with p.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _so(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _do_mot_lan(csv_path: Path, mat_theo_frame: dict) -> dict:
    """Chỉ số của MỘT lần chạy. `mat_theo_frame` theo frame của CLIP."""
    rows = _doc_csv(csv_path)
    co_mask, phu_mat, bam_dung = 0, 0, 0
    phu_list = []
    plist = sorted(mat_theo_frame)
    for r in rows:
        area = _so(r.get("mask_area")) or 0
        if area <= 0:
            continue
        co_mask += 1
        w, h = _so(r.get("bbox_w")) or 0, _so(r.get("bbox_h")) or 0
        cx, cy = _so(r.get("center_x")), _so(r.get("center_y"))
        if w <= 0 or h <= 0 or cx is None or cy is None:
            continue
        x, y = cx - w / 2, cy - h / 2
        idx = int(float(r["frame_idx"]))
        # mặt dò mỗi MOI frame ⇒ lấy mốc gần nhất ≤ idx
        khoa = min(plist, key=lambda k: abs(k - idx)) if plist else None
        faces = mat_theo_frame.get(khoa, []) if khoa is not None else []
        phu = _phu_mat((x, y, w, h), faces)
        phu_list.append(phu)
        if phu >= NGUONG_PHU:
            phu_mat += 1
        else:
            bam_dung += 1

    # "mất dấu rồi bám vào đâu": sau mỗi đợt mask rỗng, frame CÓ mask kế tiếp
    dot, cur = [], 0
    for r in rows:
        area = _so(r.get("mask_area")) or 0
        if area <= 0:
            cur += 1
            continue
        if cur:
            dot.append((int(float(r["frame_idx"])), cur))
        cur = 0
    vao_mat = 0
    for idx, _ in dot:
        w, h = 0, 0
        for r in rows:
            if int(float(r["frame_idx"])) == idx:
                w, h = _so(r.get("bbox_w")) or 0, _so(r.get("bbox_h")) or 0
                cx, cy = _so(r.get("center_x")), _so(r.get("center_y"))
                if w > 0 and h > 0 and cx is not None and cy is not None:
                    khoa = min(plist, key=lambda k: abs(k - idx)) if plist else None
                    if _phu_mat((cx - w / 2, cy - h / 2, w, h),
                                mat_theo_frame.get(khoa, [])) >= NGUONG_PHU:
                        vao_mat += 1
                break

    return {
        "co_mask": co_mask,
        "o_phu_mat": phu_mat,
        "bam_dung": bam_dung,
        "ti_le_o_phu_mat": round(100.0 * phu_mat / co_mask, 1) if co_mask else None,
        "phu_mat_med": round(st.median(phu_list), 3) if phu_list else None,
        "so_dot_mat_dau": len(dot),
        "nhan_lai_vao_mat": vao_mat,
        "tong_frame": len(rows),
    }


def chay(args) -> int:
    clip = Path(args.clip)
    if not clip.is_file():
        print(f"[loi] không thấy clip {clip}. Chạy `--ghi` trước.", file=sys.stderr)
        return 1
    goc = Path(args.out_dir)
    goc.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(clip))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    if n <= 0:
        raise SystemExit(f"[loi] không đọc được số frame của {clip}")

    bbox = args.bbox
    if not bbox:
        raise SystemExit(
            "[loi] thiếu --bbox x,y,w,h ở frame 0. Mở clip bằng `./run demoip --source "
            f"{clip}` để chọn ô, hoặc tự đọc toạ độ rồi truyền vào. KHÔNG dùng lại hộp của phiên "
            "cũ — cảnh đã khác.")
    print(f"[chay] clip={clip} frames={n} bbox={bbox}")
    print(f"[chay] dò mặt mỗi {MOI_FRAME_MAT} frame (YuNet) …", flush=True)
    mat_theo_frame, so_frame = _do_mat(clip)
    print(f"[chay] dò mặt xong: {len(mat_theo_frame)} mốc / {so_frame} frame", flush=True)

    ket_qua = []
    for cap_i in range(1, SO_CAP + 1):
        for muc in MUC:
            outdir = goc / f"cap{cap_i}_muc{muc}"
            csv_path = _chay_mot(clip, bbox, muc, outdir, n)
            r = _do_mot_lan(csv_path, mat_theo_frame)
            r.update({"cap": cap_i, "muc": muc, "outdir": str(outdir)})
            ket_qua.append(r)
            print(f"  [kết quả] cặp {cap_i} muc={muc}: o_phu_mat={r['o_phu_mat']}/{r['co_mask']} "
                  f"({r['ti_le_o_phu_mat']}%) · bam_dung={r['bam_dung']} · "
                  f"nhận lại vào mặt {r['nhan_lai_vao_mat']}/{r['so_dot_mat_dau']}")
            Path(goc / "ket_qua.json").write_text(
                json.dumps({"clip": str(clip), "bbox": bbox, "muc": list(MUC),
                            "so_cap": SO_CAP, "nguong_phu": NGUONG_PHU,
                            "moi_frame_mat": MOI_FRAME_MAT,
                            "ket_qua": ket_qua, **_provenance()}, indent=2),
                encoding="utf-8")

    print()
    print(f"{'cấu hình':<14}{'ô phủ mặt':>12}{'tỉ lệ':>9}{'bám không-mặt':>16}{'nhận lại→mặt':>15}")
    for muc in MUC:
        sub = [r for r in ket_qua if r["muc"] == muc]
        o = [r["o_phu_mat"] for r in sub]
        b = [r["bam_dung"] for r in sub]
        v = [r["nhan_lai_vao_mat"] for r in sub]
        tong_mask = sum(r["co_mask"] for r in sub) or 1
        print(f"muc={muc:<10}{st.mean(o):>12.1f}{100*sum(o)/tong_mask:>8.1f}%"
              f"{st.mean(b):>16.1f}{sum(v):>15d}")
        if len(sub) > 1 and len(set(o)) > 1:
            print(f"{'':14}  ± theo cặp: ô phủ mặt {min(o)}–{max(o)} · bám không-mặt {min(b)}–{max(b)}")
    print()
    print("Đọc cho đúng: 'ô phủ mặt' là triệu chứng người dùng thấy; 'bám không-mặt' KHÔNG chứng minh")
    print("bám đúng vật (cần GT mask). Muốn nói 'bám đúng' phải chấm mIoU. Chênh lệch nhỏ hơn mức")
    print("dao động giữa 3 cặp ⇒ viết 'không phân biệt được', không viết 'tốt hơn'.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ghi", action="store_true", help="ghi clip diễn tập (một lần, không nạp model)")
    ap.add_argument("--chay", action="store_true", help="chạy 3 cặp chèn kẽ trên clip đã ghi")
    ap.add_argument("--source", default=None, help="nguồn để ghi (mặc định: URL snapshot của relay)")
    ap.add_argument("--seconds", type=float, default=25.0, help="ghi bao nhiêu giây (mặc định 25)")
    ap.add_argument("--out", default="data/dien_tap_mat/replay.mp4", help="file clip ghi ra")
    ap.add_argument("--clip", default="data/dien_tap_mat/replay.mp4", help="clip để chạy A/B")
    ap.add_argument("--bbox", default="", help="x,y,w,h ở frame 0 (BẮT BUỘC khi --chay)")
    ap.add_argument("--out-dir", default="data/dien_tap_mat/ab", help="thư mục kết quả")
    args = ap.parse_args(argv)
    if args.ghi == args.chay:
        ap.error("chọn ĐÚNG MỘT trong --ghi hoặc --chay")
    return ghi(args) if args.ghi else chay(args)


if __name__ == "__main__":
    sys.exit(main())
