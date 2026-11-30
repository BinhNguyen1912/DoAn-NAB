"""Chấm CỔNG MẶT (`src.face_guard.CongMat`) OFFLINE trên một CSV đã chạy + clip.

Vì sao có script này: cổng MẶT chỉ được dựng ở đường **có vẽ** (`--display --smooth`) và ở worker
(web), còn đường headless `tools/run_live.py` thì không dựng cổng ⇒ tới 29-11 **mọi** artifact có
`bam_mat` RỖNG (0/93 CSV) và `cong_mat = null`. Câu "cổng MẶT có thật sự chặn được ca bám sang mặt
không" vì thế **chưa từng đo được** (AGENTS §6, bullet `--cong-mat`).

Cổng là hàm của `(frame, bbox)` + YuNet, và `bbox` từng bước đã nằm trong CSV ⇒ chấm lại được offline
mà **không nạp SAM 2**. Script gọi **CHÍNH** `CongMat` (không chép lại luật `tam ∧ phu ∧ chua`), nối
trạng thái y như `src/smooth_display.py:389-403`:

- `chon()` một lần với Ô CHỌN ⇒ `cho_phep_bam_mat` (ô chọn phủ mặt thì cổng tự tắt cho cả phiên);
- mỗi bước: model trả mask ⇒ `kiem(frame, bbox)`; mask rỗng ⇒ `kiem(frame, None)` (zero-hoá nhịp
  "2 bước liên tiếp" — không được để `dat, ∅∅∅, dat` tính là liên tiếp);
- `moi_buoc = 2` (YuNet chỉ dò mỗi 2 bước) được giữ nguyên ⇒ chi phí và kết quả khớp runtime.

KHÔNG phải mIoU và không phải "bám đúng": nó trả lời đúng một câu — **cổng có ẨN mask ở đoạn bám
mặt không, và có ẩn oan ở đoạn bám vật không**. Hai cột dễ lẫn (AGENTS §6): `phu` ở đây = phần diện
tích **Ô** bị mặt phủ; cột `mat_phu` của CSV là cùng đại lượng, còn "ô phủ mặt ≥ 50 %" của
`scripts/cham_o_tren_chai.py` có mẫu số là **DIỆN TÍCH MẶT** ⇒ **cấm so trực tiếp** hai số đó.

Dùng:
    python scripts/cham_cong_mat.py --csv data/tmp_testbinh/demoip_base_head_metrics.csv \\
        --o-chon 474,258,113,242 --out data/tmp_testbinh/cong_mat_demoip_base.json
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO))

from src.face_guard import (CongMat, NGUONG_PHU_MAT, NGUONG_PHU_O,  # noqa: E402
                            SO_BUOC_XAC_NHAN)
from src.provenance import la_code_ban, mo_ta_bo_qua  # noqa: E402


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def ghi_provenance() -> dict:
    """`git_rev` + `git_dirty_code` (bool; bỏ `data/` + `.scratch/` — AGENTS §6/§8)."""
    porcelain = _git("status", "--porcelain")
    return {
        "git_rev": _git("rev-parse", "--short", "HEAD").strip(),
        "git_dirty": bool(porcelain.strip()),
        "git_dirty_code": la_code_ban(porcelain),
        "git_dirty_bo_qua": mo_ta_bo_qua(),
    }


def _so(v: str) -> float | None:
    v = (v or "").strip()
    return None if v == "" else float(v)


def doc_csv(duong: Path) -> list[dict]:
    with duong.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _trong_git(duong: Path) -> bool:
    """File có nằm trong git không (`git ls-files`) — clip 17 MB của phép đo 30-11 thì **không**.

    Vì sao phải khai: `git_dirty_code = false` + `lenh` đầy đủ vẫn KHÔNG có nghĩa "clone sạch tái lập
    được" khi chính clip nguồn bị `.gitignore` (bài học 25-11: test/artifact phụ thuộc file không commit
    thì xanh ở máy dev, đỏ ở CI).
    """
    try:
        rel = duong.resolve().relative_to(_REPO).as_posix()
    except ValueError:
        return False
    kq = subprocess.run(["git", "-C", str(_REPO), "ls-files", "--error-unmatch", rel],
                        capture_output=True, text=True)
    return kq.returncode == 0


def _doan(buoc: list[int]) -> list[dict]:
    """Gom các bước liên tiếp thành đoạn `[dau, cuoi]` (để báo cáo, không phải đại lượng đo)."""
    ra: list[dict] = []
    for b in buoc:
        if ra and b == ra[-1]["cuoi"] + 1:
            ra[-1]["cuoi"] = b
            ra[-1]["n"] += 1
        else:
            ra.append({"dau": b, "cuoi": b, "n": 1})
    return ra


def duong_cong(chi_tiet: list[dict], nguong_phu: float,
               nguong_chua: tuple[float, ...] = (0.5, 0.6, 0.7, 0.8, 0.9),
               nguong_runtime: float | None = None) -> list[dict]:
    """Đường cong ngưỡng của **chính luật cổng** (`tam ∧ phu ≥ nguong_phu ∧ chua ≥ X`).

    Vì sao có: mọi câu "cổng bắt được bao nhiêu %" đều phải nói **ngưỡng nào**, nếu không thì "32 bước
    ô phủ mặt" (tiêu chí `∩/diện tích MẶT ≥ 0,5` của `cham_o_tren_chai.py`) và "10 bước đạt luật cổng"
    (`chua ≥ 0,6`) bị đọc như hai con số của cùng một đại lượng. HÀM THUẦN, không I/O.

    `nguong_runtime` = ngưỡng `chua` **đang chạy**; nó được chèn vào lưới và đánh dấu `la_runtime`
    (review độc lập 30-11, P3: lưới cứng `0,5…0,9` làm người đọc tưởng `0,5` là luật đang chạy).
    """
    luoi = sorted({float(x) for x in nguong_chua} | ({float(nguong_runtime)}
                                                     if nguong_runtime is not None else set()))
    ra = []
    for x in luoi:
        dat = [c for c in chi_tiet
               if c["da_cham"] and c["tam"] and c["phu"] >= nguong_phu and c["chua"] >= x]
        ra.append({
            "nguong_chua": x,
            "la_runtime": nguong_runtime is not None and x == float(nguong_runtime),
            "dat_tho_n": len(dat),
            "dat_tho_moi_n": len([c for c in dat if c["moi"]]),
            "buoc": [c["buoc"] for c in dat],
        })
    return ra


def _doan_dai(buoc: list[int]) -> list[int]:
    """Độ DÀI từng đoạn ẩn liên tiếp — cột "đuôi" mà plan 29-11 đòi cho mọi thay đổi thêm ẩn.

    Đoạn càng dài thì hệ càng lâu không vẽ mask thật; đoạn 1–2 bước là "nhấp nháy" chứ không phải
    che thật. HÀM THUẦN.
    """
    return [d["n"] for d in _doan(buoc)]


def cham(clip: Path, rows: list[dict], o_chon_xywh: tuple[int, int, int, int],
         nguong_phu: float, nguong_phu_mat: float, so_buoc: int,
         moi_buoc: int = 2) -> dict:
    """Replay cổng trên từng bước. Trả `(tom_tat, chi_tiet)` — nguyên liệu đủ để chấm lại offline.

    `moi_buoc` = số bước dò mặt 1 lần (runtime = **2**: YuNet 28,9 ms/lần). Truyền `1` khi câu hỏi là
    "**LUẬT** `tam ∧ phu ∧ chua` có tách được vùng mặt không" — ở `2`, nửa số bước dùng danh sách mặt
    của bước TRƯỚC (`moi = 0`), nên một phần "bỏ sót"/"ẩn oan" có thể là artefact dán lại chứ không
    phải lỗi luật (ticket `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md`).
    """
    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        raise SystemExit(f"không mở được clip: {clip}")
    cong = CongMat(nguong_phu=nguong_phu, nguong_phu_mat=nguong_phu_mat, so_buoc=so_buoc,
                   moi_buoc=moi_buoc)

    # Ô CHỌN → `chon()` một lần, y như `smooth_display` lúc người dùng kéo xong ô.
    x, y, w, h = o_chon_xywh
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    ok0, f0 = cap.read()
    if not ok0:
        raise SystemExit(f"không đọc được frame 0 của {clip}")
    cho_phep_bam_mat = bool(cong.chon(f0, (x, y, x + w, y + h)))

    chi_tiet: list[dict] = []
    ms_tong = 0.0
    for i, r in enumerate(rows):
        mask_area = _so(r.get("mask_area", "")) or 0.0
        cx, cy = _so(r.get("center_x", "")), _so(r.get("center_y", ""))
        bw, bh = _so(r.get("bbox_w", "")), _so(r.get("bbox_h", ""))
        frame_idx = int(float(r["frame_idx"]))
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ok, frame = cap.read()
        if not ok:
            raise SystemExit(f"không đọc được frame {frame_idx} (bước {i})")
        if cx is None or cy is None or bw is None or bh is None:
            bbox = None
        else:
            bbox = (cx - bw / 2.0, cy - bh / 2.0, cx + bw / 2.0, cy + bh / 2.0)
        t0 = time.perf_counter()
        if bbox is not None and mask_area > 0:
            bam = bool(cong.kiem(frame, bbox))
        else:
            # Mask rỗng / không có ô: y như `smooth_display` gọi `kiem(frame, None)` (zero-hoá nhịp).
            bam = bool(cong.kiem(frame, None))
        ms = (time.perf_counter() - t0) * 1000.0
        ms_tong += ms
        nguyen_lieu = cong.do_gan_day()
        chi_tiet.append({
            "buoc": i,
            "frame_idx": frame_idx,
            "mask_area": mask_area,
            "bam_mat": bam,
            "da_cham": nguyen_lieu["phu"] is not None,
            "phu": nguyen_lieu["phu"],
            "chua": nguyen_lieu["chua"],
            "tam": nguyen_lieu["tam"],
            "n_mat": nguyen_lieu["n_mat"],
            # `1` = bước này YuNet DÒ THẬT; `0` = dùng lại danh sách mặt của bước TRƯỚC (`moi_buoc`)
            # ⇒ `phu/chua/tam` là số dán lại, không phải phép đo của frame này.
            "moi": nguyen_lieu["moi"],
            "cong_ms": round(ms, 3),
        })
    cap.release()

    da_cham = [c for c in chi_tiet if c["da_cham"]]
    moi = [c for c in da_cham if c["moi"]]
    dan_lai = [c for c in da_cham if c["moi"] is False]
    an = [c["buoc"] for c in chi_tiet if c["bam_mat"]]
    dat_tho = [c["buoc"] for c in da_cham
               if c["tam"] and c["phu"] >= nguong_phu and c["chua"] >= nguong_phu_mat]
    tom_tat = {
        "buoc": len(chi_tiet),
        "so_buoc_da_cham": len(da_cham),
        # Chấm LUẬT thì chỉ đếm bước dò tươi; `moi_buoc = 2` ⇒ nửa số bước là số dán lại.
        "moi_buoc": moi_buoc,
        "so_buoc_mat_moi": len(moi),
        "so_buoc_mat_dan_lai": len(dan_lai),
        "cho_phep_bam_mat": cho_phep_bam_mat,
        "nguong_phu": nguong_phu,
        "nguong_phu_mat": nguong_phu_mat,
        "so_buoc_xac_nhan": so_buoc,
        "dat_tho_n": len(dat_tho),
        "dat_tho_moi_n": len([c for c in moi
                              if c["tam"] and c["phu"] >= nguong_phu
                              and c["chua"] >= nguong_phu_mat]),
        "bam_mat_n": len(an),
        "bam_mat_moi_n": len([c for c in chi_tiet if c["bam_mat"] and c["moi"]]),
        "bam_mat_buoc": an,
        "bam_mat_doan": _doan(an),
        # "Đuôi": độ dài từng đoạn ẩn liên tiếp (plan 29-11 — mọi thay đổi thêm ẩn phải khai cột này).
        "bam_mat_doan_dai": _doan_dai(an),
        "bam_mat_pct": round(100.0 * len(an) / max(1, len(chi_tiet)), 2),
        # Đường cong ngưỡng của CHÍNH luật cổng: "cổng bắt bao nhiêu %" luôn phải nói ngưỡng nào.
        # `nguong_runtime` được chèn vào lưới + đánh dấu ⇒ không đọc nhầm 0,5 là luật đang chạy.
        "duong_cong_chua": duong_cong(chi_tiet, nguong_phu, nguong_runtime=nguong_phu_mat),
        "cong_ms_trung_binh": round(ms_tong / max(1, len(chi_tiet)), 3),
        "cong_ms_tong": round(ms_tong, 1),
    }
    return {"tom_tat": tom_tat, "chi_tiet": chi_tiet, "hieu_luc": cong.hieu_luc}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Chấm offline cổng MẶT (`CongMat`) trên CSV + clip")
    p.add_argument("--csv", required=True, help="CSV metrics của lần chạy (có center_x/bbox_w/mask_area)")
    p.add_argument("--clip", default="data/tmp_testbinh/chai_vaolai.mp4")
    p.add_argument("--o-chon", default="474,258,113,242", help="ô CHỌN ban đầu x,y,w,h")
    p.add_argument("--cau-hinh", default="")
    p.add_argument("--lenh", default="", help="lệnh ĐÃ chạy (để artifact truy ngược được)")
    p.add_argument("--nguong-phu", type=float, default=NGUONG_PHU_O)
    p.add_argument("--nguong-phu-mat", type=float, default=NGUONG_PHU_MAT)
    p.add_argument("--so-buoc", type=int, default=SO_BUOC_XAC_NHAN)
    p.add_argument("--moi-buoc", type=int, default=2,
                   help="dò mặt 1 lần mỗi N bước (runtime = 2 như `smooth_display`); `1` = dò MỌI "
                        "bước để chấm LUẬT, không lẫn artefact dán lại")
    p.add_argument("--out", default="")
    p.add_argument("--ghi-de", dest="ghi_de", action="store_true",
                   help="cho phép ghi đè file artifact đã tồn tại (mặc định TỪ CHỐI)")
    a = p.parse_args(argv)

    o_chon = tuple(int(v) for v in a.o_chon.replace(" ", "").split(","))
    if len(o_chon) != 4:
        raise SystemExit("--o-chon phải là x,y,w,h")
    clip = Path(a.clip)
    rows = doc_csv(Path(a.csv))
    # Kiểm TRƯỚC khi replay: quên `--ghi-de` thì không phải chờ xong cả lượt chấm mới biết bị từ chối.
    out = Path(a.out) if a.out else None
    if out is not None and out.exists() and not a.ghi_de:
        print(f"[LOI] {out} đã tồn tại — ghi đè artifact công bố phải nói rõ: thêm `--ghi-de`",
              file=sys.stderr)
        return 2
    if out is not None and not a.lenh:
        print("[CANH BAO] `--lenh` rỗng ⇒ artifact KHÔNG truy ngược được lệnh đã chạy "
              "(truyền `--lenh \"<lệnh thật>\"`)", file=sys.stderr)
    ket_qua = cham(clip, rows, o_chon, a.nguong_phu, a.nguong_phu_mat, a.so_buoc, a.moi_buoc)

    t = ket_qua["tom_tat"]
    print(f"[cổng MẶT] {a.cau_hinh or a.csv}")
    if ket_qua["hieu_luc"] is False:
        print("[CANH BAO] cổng MẶT **CÂM** (thiếu/hỏng `models/face/*.onnx`) ⇒ 'đã chấm 0 / ẩn 0 /"
              " đạt thô 0' là CHƯA ĐO ĐƯỢC, không phải số đo. Cài model mặt rồi chạy lại.",
              file=sys.stderr)
    print(f"  bước {t['buoc']} · đã chấm {t['so_buoc_da_cham']} · cho_phep_bam_mat {t['cho_phep_bam_mat']}")
    print(f"  dò mặt mỗi {t['moi_buoc']} bước ⇒ tươi {t['so_buoc_mat_moi']}"
          f" · dán lại {t['so_buoc_mat_dan_lai']}")
    print(f"  đạt thô {t['dat_tho_n']} (chỉ bước tươi: {t['dat_tho_moi_n']}) · ẨN (bam_mat)"
          f" {t['bam_mat_n']} bước (bước tươi: {t['bam_mat_moi_n']})"
          f" · YuNet {t['cong_ms_trung_binh']} ms/bước")
    if t["bam_mat_doan"]:
        for d in t["bam_mat_doan"]:
            print(f"    ẩn bước {d['dau']}–{d['cuoi']} ({d['n']} bước)")
    else:
        print("    KHÔNG ẩn bước nào")
    for d in t["duong_cong_chua"]:
        nhan = " (RUNTIME)" if d["la_runtime"] else ""
        print(f"    luật `tam ∧ phu ≥ {t['nguong_phu']} ∧ chua ≥ {d['nguong_chua']}`{nhan}:"
              f" đạt thô {d['dat_tho_n']} (bước tươi {d['dat_tho_moi_n']})")

    out = Path(a.out) if a.out else None
    if out is not None:
        payload = {
            "schema": 1,
            "cau_hinh": a.cau_hinh,
            "moi_buoc": a.moi_buoc,
            "clip": str(clip),
            "clip_trong_git": _trong_git(clip),
            "csv": a.csv,
            "csv_trong_git": _trong_git(Path(a.csv)),
            "o_chon_xywh": list(o_chon),
            "lenh": a.lenh,
            "do_luc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **ghi_provenance(),
            "gioi_han": [
                "Replay CHÍNH `CongMat` trên CSV đã chạy + clip: KHÔNG nạp SAM 2, không phải mIoU mask vs GT.",
                # Câu này phải ĐỘNG: bản đầu ghi cứng "moi_buoc = 2 ⇒ nửa số bước là dán lại" cho MỌI
                # lượt ⇒ 10/12 artifact tự mâu thuẫn với `tom_tat.so_buoc_mat_dan_lai = 0` của chính nó
                # (review độc lập 30-11 vòng 3, P1).
                (f"`moi_buoc = {a.moi_buoc}`" + (
                    " (như runtime) ⇒ nửa số bước là số DÁN LẠI (`moi = 0`), nên chỉ bước `moi = 1` được"
                    " dùng để chấm LUẬT." if a.moi_buoc > 1 else
                    " ⇒ YuNet dò MỌI bước, không có số dán lại; đây là lượt chấm LUẬT."
                )),
                "`phu` = phần diện tích Ô bị mặt phủ; `chua` = phần diện tích MẶT nằm trong ô ⇒ `chua` KHÁC "
                "`buoc_o_phu_mat_50` của `cham_o_tren_chai.py` (cùng tử số, khác mẫu số).",
                "YuNet @0,6 sót mặt nghiêng/khuất ⇒ `phu`/`chua` là CẬN DƯỚI.",
                "MỘT clip, một ô chọn ⇒ không phải tỉ lệ của hệ.",
            ],
            # Cổng CÂM (thiếu `models/face/*.onnx`) ⇒ mọi bước `da_cham = False`; thiếu cờ này thì
            # "0 đã chấm / 0 ẩn / 0 đạt thô" bị đọc như SỐ ĐO (bẫy "0 ≠ đã đo" — review vòng 3, P2).
            "cong_mat_hieu_luc": ket_qua["hieu_luc"],
            "tom_tat": t,
            "chi_tiet": ket_qua["chi_tiet"],
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
