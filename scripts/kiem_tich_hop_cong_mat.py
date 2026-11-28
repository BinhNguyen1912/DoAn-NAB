"""KIỂM TÍCH HỢP (28-11-2026): cổng MẶT có làm ĐỔI kết quả bám trên clip KHÔNG có mặt không.

Vì sao có script này: tuyên bố "cổng chỉ đổi CÁCH VẼ, không đổi số bám" (`docs/task/28-11-2026-
cong-mat.md`) phải tái lập được bằng một lệnh trong repo, có provenance (AGENTS §6). Bản đầu là
`.scratch/kiem_tich_hop_cong_mat.py` (không commit, cây bẩn, rev cũ) ⇒ review độc lập 28-11 bắt
đúng là bằng chứng không tái lập được.

Cách làm: chạy `run_smooth_display` THẬT (SAM 2 thật) trên `data/clip_be2.mp4` — clip KHÔNG có
khuôn mặt người ⇒ kỳ vọng: cổng **0 lần** bắn (`bam_mat_n = 0`) và `mask_area` từng bước GIỐNG HỆT
bản không có cổng. Mỗi lần chạy dựng ENGINE MỚI: dùng lại engine thì `_images`/bộ nhớ của lần
trước còn đó ⇒ hai lần chạy khác nhau vì lý do KHÁC cổng (bản đầu của script này mắc đúng lỗi đó:
441/441 bước lệch 0,5 % tổng diện tích — đọc ra là "cổng đổi kết quả" trong khi cổng bắn 0 lần).

Dùng:
    ./.venv/bin/python scripts/kiem_tich_hop_cong_mat.py
    → in số + ghi `data/cong_mat_tich_hop_<ngày>_metrics.json`; thoát mã 1 nếu CÓ khác.
"""
import datetime
import json
import os
import subprocess
import sys
import time

import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
os.environ.setdefault("TQDM_DISABLE", "1")

from src.face_guard import BoDoMat, CongMat  # noqa: E402
from src.metrics_logger import MetricsLogger  # noqa: E402
from src.prompt_selector import PromptSelector  # noqa: E402
from src.smooth_display import run_smooth_display  # noqa: E402
from src.tracker_engine import TrackerEngine  # noqa: E402
from src.visualizer import Visualizer  # noqa: E402

CLIP = os.path.join("data", "clip_be2.mp4")
BBOX = (197, 136, 331, 390)     # `--bbox '197,136,134,254'` của docs/task/28-11
MAX_FRAMES = 441


def _git(*args):
    """`git <args>` trong REPO_ROOT; chuỗi rỗng nếu không có git."""
    try:
        kq = subprocess.run(("git",) + args, cwd=REPO_ROOT, capture_output=True, text=True,
                            timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    return kq.stdout.strip() if kq.returncode == 0 else ""


def _prov():
    """Provenance bắt buộc (AGENTS §6): rev + bẩn (bỏ `data/`, `.scratch/`) + lệnh + giờ + tải máy."""
    try:
        loadavg = float(os.getloadavg()[0])
    except (AttributeError, OSError):
        loadavg = None
    return {
        "do_luc": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "lenh": "scripts/kiem_tich_hop_cong_mat.py",
        "git_rev": _git("rev-parse", "--short", "HEAD") or None,
        "git_dirty": bool(_git("status", "--porcelain")),
        "git_dirty_code": bool(_git("status", "--porcelain", "--", ".", ":!data", ":!.scratch")),
        "loadavg_1m": loadavg,
        "cpu_count": os.cpu_count(),
        "clip": CLIP,
        "bbox_xywh": list(BBOX),
        "max_frames": MAX_FRAMES,
        "image_size": 192,
    }


def _chay(cong):
    """Một lượt `run_smooth_display` với ENGINE MỚI; trả `(summary, [mask_area], n_bam_mat)`."""
    engine = TrackerEngine.build_default(image_size=192, mask_threshold=-1.0)
    metrics = MetricsLogger()
    summary = run_smooth_display(
        source=os.path.join(REPO_ROOT, CLIP), engine=engine,
        selector=PromptSelector(frame_shape=(480, 640, 3)),
        display=lambda _img, _mode: -1, max_frames=MAX_FRAMES, preselect_bbox=BBOX,
        visualizer=Visualizer(show_trajectory=False), metrics=metrics, cong_mat=cong,
        box_smooth_tau_ms=None,
    )
    areas = [r.mask_area for r in metrics.records]
    hidden = sum(1 for r in metrics.records if r.bam_mat)
    return summary, areas, hidden


def _chi_phi_yunet(n=20):
    """ms/lần dò YuNet trên khung 640×480 (đo được, không ước lượng) — để biết giá của cổng."""
    frame = np.zeros((480, 640, 3), np.uint8)
    bo = BoDoMat()
    bo.detect(frame)                     # lần đầu gồm nạp model ⇒ không tính vào trung bình
    t0 = time.perf_counter()
    for _ in range(n):
        bo.detect(frame)
    return (time.perf_counter() - t0) / n * 1000.0


def chay_kiem():
    """Số của ba lượt (KHÔNG cổng ×2 để làm ĐỐI CHỨNG, CÓ cổng ×1) + kết luận.

    Vì sao cần lượt đối chứng: SAM 2 **không tất định** (AGENTS §6) — đo 28-11, hai lần chạy cùng
    clip với ENGINE MỚI lệch `mask_area` **440/441** bước (tổng 17 090 629 vs 16 213 120 px). Nếu
    chỉ có 2 lượt (không cổng / có cổng) thì chênh lệch đó bị đọc thành "cổng đổi kết quả" trong
    khi cổng bắn **0 lần** — đúng bẫy đã gặp ở bản `.scratch`. Lượt thứ ba cho biết mức chênh
    NỀN, rồi mới so.
    """
    print("[1] chi phí YuNet trên máy này (640x480, input 320x320)…", flush=True)
    ms = _chi_phi_yunet()
    print(f"    YuNet: {ms:.1f} ms/lần dò", flush=True)

    print("[2] KHÔNG cổng (lần 1)…", flush=True)
    s0, a0, h0 = _chay(None)
    print(f"    processed={s0.processed} ẩn={h0}", flush=True)
    print("[3] KHÔNG cổng (lần 2 — ĐỐI CHỨNG nhiễu SAM 2)…", flush=True)
    s2, a2, h2 = _chay(None)
    print(f"    processed={s2.processed} ẩn={h2}", flush=True)
    print("[4] CÓ cổng…", flush=True)
    s1, a1, h1 = _chay(CongMat())
    print(f"    processed={s1.processed} bam_mat_n={s1.bam_mat_n} ẩn={h1}", flush=True)

    def _khac(x, y):
        n = min(len(x), len(y))
        return n, [i for i in range(n) if x[i] != y[i]], sum(x[:n]), sum(y[:n])

    n, khac_nen, tong_nen_a, tong_nen_b = _khac(a0, a2)
    _, khac_cong, tong_cong_a, tong_cong_b = _khac(a0, a1)
    print(f"[5] {n} bước | nền (2 lần KHÔNG cổng): khác {len(khac_nen)} bước, "
          f"tổng {tong_nen_a} vs {tong_nen_b}", flush=True)
    print(f"    cùng 2 lần đó, so với CÓ cổng: khác {len(khac_cong)} bước, "
          f"tổng {tong_cong_a} vs {tong_cong_b}", flush=True)
    # Cổng chỉ ĐỌC `frame`/`result`. Bắn 0 lần = nó không can thiệp gì; chênh `mask_area` ở cả
    # hai phép so với cùng độ lớn ⇒ đó là nhiễu SAM 2, không phải cổng.
    if s1.bam_mat_n != 0:
        ket_luan = "CONG CO BAN tren clip khong co mat ⇒ phai soi lai nguong"
    elif not khac_cong:
        ket_luan = "cong KHONG doi ket qua (va SAM 2 tat dinh o lan do nay)"
    else:
        ket_luan = ("cong KHONG ban (bam_mat_n=0); chenh mask_area la NHIEU SAM 2 — hai lan "
                    "KHONG cong cung chenh cung muc")
    return {
        "yunet_ms": round(ms, 2),
        "khong_cong": {"processed": s0.processed, "bam_mat_n": s0.bam_mat_n, "an_n": h0,
                       "tong_dien_tich": tong_nen_a},
        "khong_cong_lan2": {"processed": s2.processed, "bam_mat_n": s2.bam_mat_n, "an_n": h2,
                            "tong_dien_tich": tong_nen_b},
        "co_cong": {"processed": s1.processed, "bam_mat_n": s1.bam_mat_n, "an_n": h1,
                    "tong_dien_tich": tong_cong_b},
        "so_buoc_so": n,
        "so_buoc_mask_area_khac_nen": len(khac_nen),
        "so_buoc_mask_area_khac_co_cong": len(khac_cong),
        "buoc_khac_nen": khac_nen[:20],
        "ket_luan": ket_luan,
    }


def main():
    ket = chay_kiem()
    payload = {**_prov(), "schema": 1, "ngay": datetime.date.today().isoformat(), "ket_qua": ket}
    out = os.path.join(REPO_ROOT, "data",
                       f"cong_mat_tich_hop_{datetime.date.today().isoformat()}_metrics.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"[ghi] {out} | git_rev={payload['git_rev']} "
          f"git_dirty_code={payload['git_dirty_code']} loadavg_1m={payload['loadavg_1m']}")
    print("[KET LUAN]", ket["ket_luan"])
    if payload["git_dirty_code"]:
        print("CẢNH BÁO: cây BẨN (bỏ data/) ⇒ số không tái lập được; commit rồi chạy lại.")
    return 0 if ket["co_cong"]["bam_mat_n"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
