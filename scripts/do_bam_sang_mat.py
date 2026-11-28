"""Đo TRIỆU CHỨNG GỐC: ô bám có đang phủ MẶT người hay không — trên video HUD đã quay.

Vì sao có (đêm 28-11): người dùng báo *"đưa vật ra khỏi khung thì nó tự focus vào mặt tôi"*. Cổng MẶT
(`src/cong_mat.py`) đã ẩn mask khi ô phủ mặt, nhưng **chưa ai ĐO tần suất triệu chứng đó** trên các
phiên thật ⇒ không biết nó chiếm 1 % hay 30 % thời gian, và không có mốc nào để nói cổng có ích hay
chỉ che triệu chứng. Artifact của script này là mốc đó. Nó **không** trả lời "bám đúng hay sai" —
muốn thế phải chấm mIoU mask vs GT (`./run miou`).

Đầu vào: cặp `<phiên>_metrics.csv` + `<phiên>_web.mp4` (video HUD 640×480 @30 fps do `--record` ghi).
Ô được **dựng lại** từ `center_x/center_y/bbox_w/bbox_h` (CSV không lưu 4 mép), rồi so với mặt do
YuNet dò trên chính frame HUD đó.

Ánh xạ bước VOS → giây phải CỘNG DỒN `latency_ms` rồi NHÂN hệ số bù (AGENTS §6): chia đều lệch tới
7,4 s ở một phiên 98 s (nửa sau phiên chấm vào frame khác). Hệ số bù = `thời lượng video / tổng
latency`; artifact ghi `ti_le_bu` để người đọc biết đã bù chưa. Phiên có `ti_le_bu` ra ngoài
[0,3 · 3,0] thì **không cộng vào tổng** (hai file lệch phiên ⇒ số rác), chỉ liệt kê.

Đại lượng:
  - `phu_mat`: (diện tích ô ∩ mặt) / (diện tích MẶT) ≥ `--nguong-phu` (mặc định 0,5) — tức ô che
    **quá nửa** một khuôn mặt. Ngưỡng theo diện tích MẶT (không theo diện tích ô) vì ô bám vật nhỏ
    nằm trên má thì không phải "bám vào mặt".
  - `phu_mat_co_mask`: như trên **và** `mask_area > 0` **và** không ở trạng thái nghi ⇒ đây mới là ca
    "hệ vẽ mask trên mặt" (ca người dùng thấy); `phu_mat` khi đang nghi chỉ là "ô nét đứt trên mặt".

Chạy:

    python scripts/do_bam_sang_mat.py --glob 'data/demoip_*_metrics.csv' --chi-csv-da-commit \
        --out data/do_bam_sang_mat_2026-11-28_metrics.json

Giới hạn phải nói khi trích: (a) chỉ đo trên **bước VOS** được lấy mẫu (`--max-mau`), không phải mọi
frame phát; (b) mặt dò bằng YuNet @0,6 nên mặt quay nghiêng/khuất có thể sót ⇒ số là **cận dưới**
của triệu chứng; (c) `_web.mp4` ghi theo nhịp đồng hồ thực nên hệ số bù chỉ xấp xỉ (sai lệch đo được
4,6 % sau khi sửa 23-11).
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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from provenance_csv import loc_da_commit_chi_tiet  # noqa: E402

MAT_MODEL_MAC_DINH = "models/face/face_detection_yunet_2023mar.onnx"
# Hai mép của khoảng "ánh xạ tin được" (xem docstring). Ngoài khoảng này thì KHÔNG cộng vào tổng.
BU_MIN, BU_MAX = 0.3, 3.0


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


def _loadavg_1m():
    try:
        return round(float(Path("/proc/loadavg").read_text().split()[0]), 2)
    except (OSError, ValueError, IndexError):
        return None


def _so(x):
    """Đọc số từ CSV; trả None thay vì ném (CSV cũ hay có ô rỗng)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if v != v else v  # NaN


def _ti_le_bu(n_frame_video, fps, tong_latency_ms):
    """`thời lượng video / tổng latency` — hệ số bù cho ánh xạ bước → giây (AGENTS §6).

    Trả `None` khi thiếu dữ liệu dùng được (không có frame/fps/latency) — **không** trả 1.0, vì 1.0
    là một phép bù "đã làm" (bẫy 0/None ≠ đã đo).
    """
    if not n_frame_video or not fps or not tong_latency_ms:
        return None
    if n_frame_video <= 0 or fps <= 0 or tong_latency_ms <= 0:
        return None
    return round((n_frame_video / fps) / (tong_latency_ms / 1000.0), 4)


def _bu_tin_duoc(bu):
    """`ti_le_bu` có nằm trong khoảng ánh xạ tin được không (ngoài ⇒ CSV/video lệch phiên)."""
    return bu is not None and BU_MIN <= bu <= BU_MAX


def _thoi_diem_buoc(latency_ms, bu):
    """Cộng dồn `latency_ms` rồi nhân hệ số bù ⇒ danh sách giây (video) của từng bước."""
    out = []
    tich_luy = 0.0
    for ms in latency_ms:
        tich_luy += ms or 0.0
        out.append(tich_luy / 1000.0 * bu)
    return out


def _ti_le_phu(o, m):
    """Diện tích giao / diện tích `m` (mặt) — 0.0 khi ô hoặc mặt suy biến."""
    ox1, oy1, ox2, oy2 = o
    mx1, my1, mx2, my2 = m
    if ox2 <= ox1 or oy2 <= oy1 or mx2 <= mx1 or my2 <= my1:
        return 0.0
    rong = min(ox2, mx2) - max(ox1, mx1)
    cao = min(oy2, my2) - max(oy1, my1)
    if rong <= 0 or cao <= 0:
        return 0.0
    return round((rong * cao) / ((mx2 - mx1) * (my2 - my1)), 4)


def _o_tu_tam(cx, cy, w, h):
    """Dựng `(x1, y1, x2, y2)` từ tâm + kích thước (CSV chỉ lưu center/wh)."""
    if None in (cx, cy, w, h) or w <= 0 or h <= 0:
        return None
    return (cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0)


def _chon_mau(n, toi_da):
    """Chỉ số bước được lấy mẫu, rải đều khắp phiên (giữ cả bước đầu và cuối).

    `toi_da <= 0` = **lấy MỌI bước** (review vòng 2, 29-11: bản trước trả `[]` ⇒ `--max-mau 0` cho
    **0 mẫu** và in "không frame nào lấy được mẫu", đọc ra như "không có ca bệnh" — đúng bẫy
    "0/None ≠ đã đo"). Mọi bước là bắt buộc khi chấm theo tiêu chí của cổng: cổng cần **2 bước
    liền** nên mẫu 1/40 bước **không phân giải nổi** nó.
    """
    if n <= 0:
        return []
    if toi_da <= 0 or n <= toi_da:
        return list(range(n))
    if toi_da == 1:
        return [0]
    return sorted({round(i * (n - 1) / (toi_da - 1)) for i in range(toi_da)})


def _doc_buoc(csv_path):
    """Đọc CSV metrics → list bước có ô hợp lệ (giữ `latency_ms` để cộng dồn)."""
    buoc = []
    with Path(csv_path).open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            o = _o_tu_tam(_so(row.get("center_x")), _so(row.get("center_y")),
                          _so(row.get("bbox_w")), _so(row.get("bbox_h")))
            nghi = (row.get("nghi_doi_tuong") or "").strip().lower() in ("1", "1.0", "true", "yes")
            buoc.append({
                "o": o,
                "latency_ms": _so(row.get("latency_ms")) or 0.0,
                "mask_area": _so(row.get("mask_area")),
                "nghi": nghi,
            })
    return buoc


def _do_phien(csv_path, video_path, det, nguong_phu, mat_score, toi_da_mau, max_frames=None):
    """Đo một phiên: trả dict kết quả (kèm `ly_do_bo_qua` khi không đo được)."""
    import cv2

    buoc = _doc_buoc(csv_path)
    co_o = [i for i, b in enumerate(buoc) if b["o"] is not None]
    if not co_o:
        return {"ten": Path(csv_path).name, "ly_do_bo_qua": "không bước nào có ô hợp lệ"}

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"ten": Path(csv_path).name, "ly_do_bo_qua": "không mở được video HUD"}
    n_video = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    tong_latency = sum(b["latency_ms"] for b in buoc)
    bu = _ti_le_bu(n_video, fps, tong_latency)
    if bu is None:
        cap.release()
        return {"ten": Path(csv_path).name,
                "ly_do_bo_qua": f"không ánh xạ được (n_frame={n_video}, fps={fps}, "
                                f"tổng latency={tong_latency:.0f} ms)"}
    if not _bu_tin_duoc(bu):
        cap.release()
        return {"ten": Path(csv_path).name, "ti_le_bu": bu,
                "ly_do_bo_qua": f"ti_le_bu {bu} ngoài [{BU_MIN}, {BU_MAX}] — CSV và video lệch phiên?"}

    giay = _thoi_diem_buoc([b["latency_ms"] for b in buoc], bu)
    mau = _chon_mau(len(buoc), toi_da_mau)
    # Bước không có ô vẫn chiếm thời gian (cộng dồn), nhưng không đo được ⇒ bỏ khỏi mẫu.
    mau = [i for i in mau if buoc[i]["o"] is not None] or co_o[:toi_da_mau]
    dich = {}
    for i in mau:
        fi = int(round(giay[i] * fps))
        dich.setdefault(max(0, min(fi, n_video - 1)), []).append(i)

    hang = []
    fi = 0
    con_lai = sorted(dich)
    while con_lai and (max_frames is None or fi < max_frames):
        ok, frame = cap.read()
        if not ok:
            break
        if con_lai and fi == con_lai[0]:
            cao, rong = frame.shape[:2]
            det.setInputSize((rong, cao))
            _, mat = det.detect(frame)
            hop_mat = [] if mat is None else [(float(m[0]), float(m[1]),
                                               float(m[0] + m[2]), float(m[1] + m[3]))
                                              for m in mat if float(m[14]) >= mat_score]
            for i in dich[fi]:
                b = buoc[i]
                ti_le = max((_ti_le_phu(b["o"], m) for m in hop_mat), default=0.0)
                hang.append({
                    "buoc": i,
                    "frame_video": fi,
                    "t_video": round(giay[i], 3),
                    "o_xyxy": [round(v, 1) for v in b["o"]],
                    "mask_area": b["mask_area"],
                    "nghi": b["nghi"],
                    "n_mat": len(hop_mat),
                    "ti_le_phu_mat": ti_le,
                    "phu_mat": bool(ti_le >= nguong_phu),
                })
            con_lai.pop(0)
        fi += 1
    cap.release()

    if not hang:
        return {"ten": Path(csv_path).name, "ti_le_bu": bu,
                "ly_do_bo_qua": "không frame nào lấy được mẫu (video ngắn hơn ánh xạ?)"}
    phu = sum(1 for h in hang if h["phu_mat"])
    phu_co_mask = sum(1 for h in hang if h["phu_mat"] and (h["mask_area"] or 0) > 0 and not h["nghi"])
    return {
        "ten": Path(csv_path).name,
        "ti_le_bu": bu,
        "n_frame_video": n_video,
        "fps": round(fps, 2),
        "n_step": len(buoc),
        "n_mau": len(hang),
        # Bước ĐẦU là mốc "người dùng chọn gì". Nếu ô đầu đã phủ mặt thì đó là phiên **chọn mặt**
        # (hợp lệ, không phải triệu chứng) ⇒ phải tách khỏi "tự trôi sang mặt", nếu không con số
        # "ô phủ mặt" chỉ đang đếm những phiên cố tình bám mặt.
        "buoc_dau_phu_mat": bool(hang[0]["phu_mat"]),
        "so_buoc_phu_mat": phu,
        "pct_phu_mat": round(100.0 * phu / len(hang), 2),
        "so_buoc_phu_mat_co_mask": phu_co_mask,
        "pct_phu_mat_co_mask": round(100.0 * phu_co_mask / len(hang), 2),
        "chi_tiet": hang,
    }


def main(argv=None):
    import cv2

    ap = argparse.ArgumentParser(description="Đo tỉ lệ ô bám phủ MẶT trên video HUD (KHÔNG nạp SAM).")
    ap.add_argument("--glob", default="data/demoip_*_metrics.csv", help="glob CSV metrics")
    ap.add_argument("--max-mau", type=int, default=40, help="số bước lấy mẫu mỗi phiên")
    ap.add_argument("--nguong-phu", type=float, default=0.5,
                    help="diện tích giao / diện tích MẶT để coi là 'ô phủ mặt'")
    ap.add_argument("--mat-model", default=MAT_MODEL_MAC_DINH, help="file ONNX YuNet")
    ap.add_argument("--mat-score", type=float, default=0.6, help="ngưỡng điểm YuNet")
    ap.add_argument("--chi-csv-da-commit", action="store_true",
                    help="chỉ dùng CSV đã commit (artifact công bố PHẢI bật)")
    ap.add_argument("--out", default=None, help="file JSON artifact")
    args = ap.parse_args(argv)

    paths = sorted(Path(REPO_ROOT).glob(args.glob))
    if not paths:
        print(f"[LOI] không CSV nào khớp `{args.glob}` — KHÔNG đo được", file=sys.stderr)
        return 1
    loc = loc_da_commit_chi_tiet(paths, REPO_ROOT, bat=args.chi_csv_da_commit)
    paths, bi_loc, nguon_loc = loc["giu"], loc["bo"], loc["nguon_loc"]
    if loc["sua"]:
        # ticket #57: file ĐÃ COMMIT mà bị sửa tay vẫn làm `lenh` không tái lập được, mà
        # `git_dirty_code` bỏ qua `data/` nên không có tín hiệu nào khác ⇒ phải in TÊN.
        print(f"[bam-mat] CẢNH BÁO: loại {len(loc['sua'])} CSV ĐANG BỊ SỬA (đã commit nhưng khác HEAD): "
              f"{', '.join(sorted(p.name for p in loc['sua'])[:5])}")
    if not paths:
        print("[LOI] sau khi lọc còn 0 CSV — KHÔNG đo được (không công bố số từ pool rỗng)",
              file=sys.stderr)
        return 1

    mat_file = REPO_ROOT / args.mat_model
    if not mat_file.exists():
        print(f"[LOI] không có model mặt `{args.mat_model}` — cổng đo sẽ CÂM, không đo tiếp",
              file=sys.stderr)
        return 1
    det = cv2.FaceDetectorYN.create(str(mat_file), "", (640, 480), args.mat_score)

    phien = []
    for csv_path in paths:
        video = csv_path.with_name(csv_path.name.replace("_metrics.csv", "_web.mp4"))
        if not video.exists():
            phien.append({"ten": csv_path.name, "ly_do_bo_qua": "không có video HUD cùng tên"})
            print(f"[bam-mat] BỎ {csv_path.name}: không có {video.name}")
            continue
        kq = _do_phien(csv_path, video, det, args.nguong_phu, args.mat_score, args.max_mau)
        phien.append(kq)
        if "ly_do_bo_qua" in kq:
            print(f"[bam-mat] BỎ {csv_path.name}: {kq['ly_do_bo_qua']}")
        else:
            print(f"[bam-mat] {csv_path.name}: {kq['so_buoc_phu_mat']}/{kq['n_mau']} mẫu phủ mặt "
                  f"({kq['pct_phu_mat']} %), có mask: {kq['so_buoc_phu_mat_co_mask']} "
                  f"({kq['pct_phu_mat_co_mask']} %), ti_le_bu {kq['ti_le_bu']}")

    do_duoc = [p for p in phien if "ly_do_bo_qua" not in p]
    if not do_duoc:
        print("[LOI] 0 phiên ĐO ĐƯỢC — không công bố số (0/None không phải 'đã đo')", file=sys.stderr)
        return 1
    n_mau = sum(p["n_mau"] for p in do_duoc)
    phu = sum(p["so_buoc_phu_mat"] for p in do_duoc)
    phu_cm = sum(p["so_buoc_phu_mat_co_mask"] for p in do_duoc)

    def _dem(nhom, bo_buoc_dau):
        """Đếm mẫu phủ mặt của một nhóm phiên; `bo_buoc_dau` = bỏ mẫu đầu (mốc "đã chọn gì")."""
        mau = so_phu = so_phu_cm = 0
        for p in nhom:
            dau = p["chi_tiet"][0]["buoc"]
            for h in p["chi_tiet"]:
                if bo_buoc_dau and h["buoc"] == dau:
                    continue
                mau += 1
                if h["phu_mat"]:
                    so_phu += 1
                    if (h["mask_area"] or 0) > 0 and not h["nghi"]:
                        so_phu_cm += 1
        return mau, so_phu, so_phu_cm

    chon_mat = [p for p in do_duoc if p.get("buoc_dau_phu_mat")]
    chon_vat = [p for p in do_duoc if not p.get("buoc_dau_phu_mat")]
    m_vat, p_vat, c_vat = _dem(chon_vat, bo_buoc_dau=True)
    rev, dirty, dirty_code = _provenance()
    payload = {
        "schema": 1,
        "git_rev": rev, "git_dirty": dirty, "git_dirty_code": dirty_code,
        "git_loi": None if rev else "không đọc được git (rev-parse thất bại)",
        "do_luc": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "lenh": " ".join(sys.argv),
        "loadavg_1m": _loadavg_1m(),
        "nguon_loc": nguon_loc,
        "so_csv_bi_loc": len(bi_loc),
        # ticket #57: hai lý do loại phải tách — "chưa commit" (không tái lập được) khác
        # "đã commit nhưng bị sửa" (lenh trên clone ra pool khác dù file có trong git).
        "so_csv_sua": len(loc["sua"]),
        "ten_csv_sua": sorted(p.name for p in loc["sua"])[:50],
        "nguong_phu": args.nguong_phu,
        "mat_model": args.mat_model,
        "mat_score": args.mat_score,
        "max_mau": args.max_mau,
        "tong": {
            "so_phien_do_duoc": len(do_duoc),
            "so_phien_bo_qua": len(phien) - len(do_duoc),
            "n_mau": n_mau,
            "so_mau_phu_mat": phu,
            "pct_mau_phu_mat": round(100.0 * phu / n_mau, 2),
            "so_mau_phu_mat_co_mask": phu_cm,
            "pct_mau_phu_mat_co_mask": round(100.0 * phu_cm / n_mau, 2),
            # Tách "chọn mặt" (hợp lệ) khỏi "tự trôi sang mặt" (triệu chứng người dùng báo). Số
            # `chon_vat` mới là số để trích; nó BỎ mẫu đầu của mỗi phiên (mốc "đã chọn gì").
            "so_phien_chon_mat": len(chon_mat),
            "so_phien_chon_vat": len(chon_vat),
            "chon_vat": {
                "n_mau": m_vat,
                "so_mau_phu_mat": p_vat,
                "pct_mau_phu_mat": round(100.0 * p_vat / m_vat, 2) if m_vat else None,
                "so_mau_phu_mat_co_mask": c_vat,
                "pct_mau_phu_mat_co_mask": round(100.0 * c_vat / m_vat, 2) if m_vat else None,
            },
        },
        "phien": phien,
    }
    print(f"\n[bam-mat] TỔNG: {len(do_duoc)}/{len(phien)} phiên · {n_mau} mẫu · phủ mặt {phu} "
          f"({payload['tong']['pct_mau_phu_mat']} %) · có mask {phu_cm} "
          f"({payload['tong']['pct_mau_phu_mat_co_mask']} %)")
    print(f"[bam-mat] TÁCH: {len(chon_mat)} phiên CHỌN MẶT (ô đầu đã phủ mặt — hợp lệ) · "
          f"{len(chon_vat)} phiên chọn VẬT ⇒ sau bước đầu: {p_vat}/{m_vat} mẫu trôi sang mặt "
          f"({payload['tong']['chon_vat']['pct_mau_phu_mat']} %), trong đó có mask {c_vat} "
          f"({payload['tong']['chon_vat']['pct_mau_phu_mat_co_mask']} %)")
    print(f"[bam-mat] git_rev={rev} git_dirty_code={dirty_code} loadavg_1m={payload['loadavg_1m']}")
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[bam-mat] artifact: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
