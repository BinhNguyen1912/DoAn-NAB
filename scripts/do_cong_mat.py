"""Đo cổng MẶT (`src/face_guard.CongMat`, 28-11-2026) trên các phiên ĐÃ GHI.

Vì sao có script này: con số "cổng bắt đúng ca bám mặt / báo oan bao nhiêu" trong
`docs/task/28-11-2026-cong-mat.md` phải tái lập được (AGENTS §6) — mà nguồn gốc các phiên là
relay snapshot HTTP (đã tắt), nên chỉ còn bản ghi màn hình `data/<phiên>.mp4` + `_metrics.csv`.

Cách làm (KHÔNG cần SAM 2, không cần model segment):
  1. `_metrics.csv` cho ô từng bước (`center_x/center_y/bbox_w/bbox_h`) — đúng `result.bbox`.
  2. `data/<phiên>.mp4` cho ảnh; dò mặt bằng YuNet trên TỪNG frame (ảnh đã bị vẽ overlay của
     phiên gốc ⇒ số dưới đây là CẬN DƯỚI: mặt bị mask tô/ô đè có thể không dò được).
  3. Ánh xạ bước → frame video bằng CỘNG DỒN `latency_ms`, rồi NHÂN hệ số bù
     `ti_le_bu = n_frames / (tổng latency × 30)` (AGENTS §6: chia đều lệch tới 12 s ở phiên có
     bước dài; còn cộng dồn mà không bù thì hụt 1,8–7,4 s vì `latency_ms` không gồm đọc/vẽ/ghi).

Dùng:
    ./.venv/bin/python scripts/do_cong_mat.py demoip_1127-220109 demoip_1127-220002 …
    → in bảng theo phiên + ghi `data/cong_mat_<ngày>_metrics.json` (CHỈ tổng hợp)
    Thêm `--chi-tiet` để ghi cả từng bước (`f`, `phu`, `chua`, `tam`) — cần khi soi một đoạn.
    Thêm `--out <đường_dẫn>` để ghi chỗ khác (mặc định `data/cong_mat_<ngày>_metrics.json`).
    Artifact LUÔN có provenance (`git_rev`, `git_dirty_code`, `lenh`, `do_luc`, `loadavg_1m`) —
    AGENTS §6: thiếu `git_rev` thì số không được trích vào báo cáo.
"""
import csv
import datetime
import json
import os
import subprocess
import sys
import time

import cv2

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.face_guard import (NGUONG_PHU_MAT, NGUONG_PHU_O,  # noqa: E402
                            SO_BUOC_XAC_NHAN, phan_bi_phu)

MODEL = os.path.join(REPO_ROOT, "models", "face", "face_detection_yunet_2023mar.onnx")
RECORD_FPS = 30.0

# Khoá provenance BẮT BUỘC của artifact số đo (AGENTS §6): thiếu `git_rev` thì con số không được
# trích vào báo cáo, vì không ai biết nó sinh ra từ mã nào.
PROVENANCE_KEYS = ("git_rev", "git_dirty", "git_dirty_code", "lenh", "do_luc", "loadavg_1m")


def nap_buoc(csv_path):
    """Các dòng CSV (giữ nguyên chuỗi) — đơn vị dữ liệu của script."""
    with open(csv_path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def he_so_bu(rows, n_frames, fps=RECORD_FPS):
    """Hệ số bù `latency_ms` → thời lượng video: `n_frames / (tổng_latency × fps)`.

    `latency_ms` chỉ là thời gian ENGINE, không gồm đọc frame / vẽ overlay / ghi ⇒ tổng latency
    LUÔN nhỏ hơn thời lượng bản ghi, nên cộng dồn thuần vẫn HỤT (đo trên 7 phiên của artifact
    28-11: hụt 1,8 s ở `1127-220109` … **7,4 s** ở `1128-074451` = 6,4 % phiên) ⇒ nửa sau phiên
    chấm mặt trên frame lệch. Đây đúng luật đã dùng ở `tools/label_ui.py` (nhân hệ số bù), chỉ khác
    là ở đây hệ số suy từ `n_frames` của video đã ghi. `1.0` = không bù được (không có latency).
    """
    tong_s = sum(float(r["latency_ms"] or 0.0) for r in rows) / 1000.0
    if tong_s <= 0 or n_frames <= 0:
        return 1.0
    return n_frames / (tong_s * fps)


def map_frame_idx(rows, n_frames, fps=RECORD_FPS):
    """Bước VOS → chỉ số frame trong video ghi: CỘNG DỒN `latency_ms` rồi NHÂN HỆ SỐ BÙ.

    Hai lần sai đã đo (AGENTS §6): chia đều `i/n × n_frames` lệch tới **12 s** ở phiên có bước dài
    (`demoip_1125-121456`, review nhãn 25-11); và cộng dồn mà không bù thì hụt 1,8–7,4 s (xem
    `he_so_bu`). Bước cuối phải chạm `n_frames - 1`, không được kẹp sớm.
    """
    bu = he_so_bu(rows, n_frames, fps)
    ra, t = [], 0.0
    for r in rows:
        t += float(r["latency_ms"] or 0.0) / 1000.0
        ra.append(min(n_frames - 1, max(0, int(round(t * fps * bu)))))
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
    """`co` sau luật "phải `so_buoc` bước LIÊN TIẾP thoả mới ẩn" — y như `CongMat.kiem`.

    `CongMat.kiem` chỉ ẩn từ bước THỨ `so_buoc` của mỗi đoạn (bước đầu mới đếm nhịp, xem
    `face_guard.CongMat.kiem`) ⇒ đoạn `[a, b]` dài ≥ `so_buoc` chỉ đánh dấu `a + so_buoc - 1 … b`.
    Bản đầu đánh dấu CẢ đoạn nên bảng số cao hơn thực tế đúng bằng số đoạn (review độc lập 28-11
    bắt; `tests/test_do_cong_mat.py::TestChopKhopCongMat` chấm TỪNG bước bằng chính `CongMat`).
    """
    ra = [False] * len(co)
    for a, b in doan_lien_tiep(co):
        if b - a + 1 >= so_buoc:
            for i in range(a + so_buoc - 1, b + 1):
                ra[i] = True
    return ra


def do_phien(session, model=MODEL):
    """Đo 1 phiên: `{"buoc": [{f, phu, chua, tam}], "ti_le_bu": float, "frames_video": int}`.

    `None` khi video hỏng/rỗng. `ti_le_bu` nằm trong KẾT QUẢ (không chỉ trong log) vì số đo này
    từng công bố trên frame lệch 1,8–7,4 s mà artifact không có trường nào cho thấy đã bù.
    """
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
    return {"buoc": ra, "ti_le_bu": round(he_so_bu(rows, len(faces)), 4),
            "frames_video": len(faces)}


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
        # Số ĐOẠN bám mặt: `sau_chop_n` thấp hơn `moi_n` đúng bằng `so_doan_moi` vì mỗi đoạn mất
        # bước đầu để đếm nhịp ⇒ đọc kèm cột này, đừng đọc chênh lệch thành "cổng bỏ sót".
        "so_doan_moi": len(doan_lien_tiep(moi)),
        "doan_moi": [(buoc[a]["f"], buoc[b]["f"]) for a, b in doan_lien_tiep(moi)],
        "doan_sau_chop": [(buoc[a]["f"], buoc[b]["f"]) for a, b in doan_lien_tiep(sau_chop)],
    }


def git(*args):
    """`git <args>` chạy trong REPO_ROOT; chuỗi rỗng nếu không có git/không phải repo."""
    try:
        kq = subprocess.run(("git",) + args, cwd=REPO_ROOT, capture_output=True,
                            text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    return kq.stdout.strip() if kq.returncode == 0 else ""


def loadavg_1m(sources=("/proc/loadavg",)):
    """Tải trung bình 1 phút; `None` nếu hệ không có `os.getloadavg`/`/proc/loadavg` (Windows)."""
    try:
        return float(os.getloadavg()[0])
    except (AttributeError, OSError):
        return None


def provenance(so_phien, chi_tiet, nguong, do_luc=None):
    """Khối provenance của artifact (AGENTS §6): rev + bẩn + lệnh + giờ + tải máy.

    `git_dirty_code` trả lời "mã đang chạy có phải bản đã commit không", nên nó bỏ qua **hai** thứ
    không phải mã: `data/` (lần chạy thứ hai ghi đè chính artifact ⇒ `git_dirty` luôn `true` một cách
    vô nghĩa) và `.scratch/` (bãi làm việc của agent: bản dump mask, CSV nháp — bẩn ở đó không làm
    sai số, mà đòi commit chúng thì chính artifact số đo bị chôn trong rác).
    """
    lenh = ["scripts/do_cong_mat.py", *so_phien] + (["--chi-tiet"] if chi_tiet else [])
    return {
        "do_luc": do_luc or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "lenh": " ".join(lenh),
        "git_rev": git("rev-parse", "--short", "HEAD") or None,
        "git_dirty": bool(git("status", "--porcelain")),
        "git_dirty_code": bool(git("status", "--porcelain", "--", ".", ":!data", ":!.scratch")),
        "loadavg_1m": loadavg_1m(),
        "cpu_count": os.cpu_count(),
        "nguong": nguong,
        "chi_tiet_buoc": bool(chi_tiet),
        "chiet_giai": ("`phu` = phần Ô bị mặt phủ, `chua` = phần MẶT nằm trong ô, `tam` = tâm ô nằm "
                       "trong ô mặt. Ảnh dò mặt là bản ghi ĐÃ VẼ overlay ⇒ số là CẬN DƯỚI. Bước → frame "
                       "video bằng CỘNG DỒN `latency_ms` rồi NHÂN `ti_le_bu` (= n_frames / (tổng "
                       "latency × fps); `1.0` = không có latency để bù). `--chi-tiet` mới ghi từng bước."),
    }


def tao_payload(ket, hong, prov):
    """Payload cuối = provenance + tổng hợp theo phiên (tách khỏi `main` để test được)."""
    return {**prov, "schema": 1, "ngay": datetime.date.today().isoformat(),
            "phien": ket, "video_hong": hong}


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    out_path = None
    if "--out" in argv:
        i = argv.index("--out")
        out_path = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    chi_tiet = "--chi-tiet" in argv
    sessions = [a for a in argv if a != "--chi-tiet"]
    if not sessions:
        print(__doc__)
        return 1
    ket, hong = {}, []
    for s in sessions:
        do = do_phien(s)
        if do is None:
            hong.append(s)
            print(f"{s}: video HỎNG/rỗng — bỏ (không phải 0 lần bắt)")
            continue
        buoc = do["buoc"]
        kh = tong_hop(buoc)
        # Mặc định CHỈ ghi tổng hợp: 3 425 bước × 5 trường làm file 340 KB toàn số lẻ, trong khi
        # thứ cần tái lập là "bắt bao nhiêu bước, ở đoạn nào". `--chi-tiet` khi cần soi từng bước.
        # `ti_le_bu` + `frames_video` LUÔN ghi: thiếu chúng thì người đọc không biết bước→frame đã
        # được bù thời gian hay chưa (review độc lập 28-11, P1).
        ket[s] = {**kh, "ti_le_bu": do["ti_le_bu"], "frames_video": do["frames_video"],
                  **({"buoc": buoc} if chi_tiet else {})}
        n = max(1, kh["n"])
        print(f"{s}: n={kh['n']} | thô {kh['tho_n']} ({100.0*kh['tho_n']/n:.1f}%)"
              f" | cổng {kh['moi_n']} ({100.0*kh['moi_n']/n:.1f}%)"
              f" | chớp-{SO_BUOC_XAC_NHAN} {kh['sau_chop_n']} ({100.0*kh['sau_chop_n']/n:.1f}%)")
        print(f"   đoạn bắt sau chớp: {kh['doan_sau_chop']}")
    stamp = datetime.date.today().isoformat()
    nguong = {"phu": NGUONG_PHU_O, "chua": NGUONG_PHU_MAT, "so_buoc": SO_BUOC_XAC_NHAN}
    payload = tao_payload(ket, hong, provenance(sessions, chi_tiet, nguong))
    out = out_path or os.path.join(REPO_ROOT, "data", f"cong_mat_{stamp}_metrics.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"[ghi] {out} | git_rev={payload['git_rev']} git_dirty_code={payload['git_dirty_code']}"
          f" loadavg_1m={payload['loadavg_1m']}")
    if payload["git_dirty_code"]:
        print("CẢNH BÁO: cây BẨN (bỏ data/) ⇒ số không tái lập được; commit rồi chạy lại.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
