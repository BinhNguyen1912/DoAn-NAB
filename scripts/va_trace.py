#!/usr/bin/env python3
"""In sẵn lệnh A/B cho trace ô bám (`--box-trace`), KHÔNG chạy model và KHÔNG mở camera.

Chức năng
    Đọc một video, in ra:
      1. geometry thật (kích thước, fps, số frame) để chọn `--he-so`;
      2. hai dòng lệnh A/B: baseline `--box-smooth-tau-ms 60` và `--box-smooth-tau-ms 0`, cùng
         nguồn PHÁT THEO NHỊP (`scripts/replay_paced.py`) và cùng `--box-trace`;
      3. dòng chấm điểm (`scripts/measure_box_alignment.py`) sau khi có GT.

Input
    `video` (bắt buộc), `--bbox x,y,w,h` (nếu không có thì in nhắc), `--fps`/`--he-so` tuỳ chọn.

Output
    Chỉ stdout. Không ghi file, không đụng camera, không nạp torch.

Lưu ý
    Script KHÔNG tự chạy pipeline: A/B phải chạy CHÈN KẼ và do người dùng quyết định, vì nó tốn
    ~9 phút/clip (model CPU). Mục đích ở đây là loại bỏ lỗi "chạy file bằng vòng latest-frame rồi
    tưởng là đo live" — đúng lỗi đã gặp khi A/B trên nguồn file (AGENTS §6).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2

_REPO_ROOT = Path(__file__).resolve().parents[1]


def do_geometry(path) -> dict:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"[LOI] không mở được video: {path}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise SystemExit(f"[LOI] video không đọc được frame đầu: {path}")
    return {"fps": fps, "frames": n, "w": int(frame.shape[1]), "h": int(frame.shape[0])}


def lenh_ab(video, bbox=None, fps=None, he_so=1.0) -> list[str]:
    """Sinh 2 dòng lệnh A/B (baseline τ60 vs τ0) — hàm THUẦN, test được không cần model."""
    bbox_arg = f" --bbox {bbox}" if bbox else " --bbox x,y,w,h"
    fps_arg = f" --fps {fps}" if fps else ""
    ra = []
    for ten, tau in (("baseline", 60), ("tat_lam_muot", 0)):
        ra.append(" ".join([
            "PYTHONPATH=. python scripts/replay_paced.py",
            f"--source {video}{fps_arg} --he-so {he_so}",
            "--",
            f"--source {video} --display --smooth --no-reid --image-size 192",
            f"{bbox_arg} --box-smooth-tau-ms {tau}",
            f"--box-trace data/{ten}_trace.jsonl",
            f"--metrics-csv data/{ten}_metrics.csv --metrics-summary data/{ten}_summary.json",
        ]))
    return ra


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="In lệnh A/B trace cho một video (không chạy model).")
    ap.add_argument("video")
    ap.add_argument("--bbox", default=None, help="x,y,w,h ô chọn frame 0")
    ap.add_argument("--fps", type=float, default=None, help="nhịp phát (mặc định: fps của file)")
    ap.add_argument("--he-so", type=float, default=1.0,
                    help="1.0 = thật; 0.5 = chậm gấp đôi (mô phỏng máy chậm)")
    args = ap.parse_args(argv)
    if not Path(args.video).exists():
        raise SystemExit(f"[LOI] không thấy file: {args.video}")
    g = do_geometry(args.video)
    print(f"[video] {args.video} · {g['w']}x{g['h']} · {g['fps']:.2f} fps · {g['frames']} frame "
          f"· {(g['frames'] / g['fps'] if g['fps'] else 0):.1f} s")
    print(f"[nhịp] phát theo thời gian thực (he_so={args.he_so}); nguồn file thuần "
          f"(`--source {args.video}`) KHÔNG dùng được cho A/B hiển thị")
    print("\n# 1) Chạy CHÈN KẼ hai lệnh dưới (mỗi lệnh xong rồi mới chạy lệnh kia), 3 vòng:")
    for i, dong in enumerate(lenh_ab(args.video, args.bbox, args.fps, args.he_so), 1):
        print(f"#   vòng {i}\n{dong}")
    print("\n# 2) Chấm điểm sau khi có GT theo input_seq:")
    print("PYTHONPATH=. python scripts/measure_box_alignment.py "
          "--trace data/baseline_trace.jsonl data/tat_lam_muot_trace.jsonl "
          "--gt data/gt_<clip>.json --out data/box_alignment_<clip>.json")
    print("\n# Lưu ý: trace ghi `input_seq` (lần ĐỌC nguồn), nên GT phải đánh theo frame nguồn "
          "đó — không phải theo số thứ tự lần suy luận.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
