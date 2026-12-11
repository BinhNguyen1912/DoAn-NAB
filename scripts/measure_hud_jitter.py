#!/usr/bin/env python3
"""Đo **cái người xem THẤY** trên video HUD của một phiên `demoip` — không đọc CSV.

Vì sao có script này (25-11): người dùng phàn nàn *"box đỏ hơi dựt lag"* và *"nó để nghi, nghi cũng
đúng vật, chưa cập nhật thành box đỏ"*. Cả hai là chuyện của **khung hình vẽ ra**, mà CSV chỉ ghi kết
quả **mỗi bước VOS** (`vos_every` bước mới có 1 dòng) ⇒ đọc CSV không thấy được "ô đứng yên 9 frame
rồi nhảy" (đo 25-11: CSV nói jitter med 10,2 px, video nói ô đứng yên med 9 frame rồi nhảy max 118 px).

Cách đo: dò **màu** trên từng frame hiển thị (không cần model, không cần GT). Bảng màu lấy TRỰC
TIẾP từ `src/hud_style.py`, không chép hằng số — chép tay đã làm phép đo sai **âm thầm** một lần
(11-12). Ba màu trạng thái:

| Màu | `hud_style` | Nghĩa |
|---|---|---|
| xanh lá | `MAU_BOX` | đang bám bình thường (TỪ 11-12; trước đó là đỏ) |
| đỏ | `MAU_CANH_BAO` | mất dấu / nghi đổi đối tượng / vùng bám trùng khuôn mặt |
| hổ phách | `MAU_XAC_NHAN` | "chưa xác minh" / "đang tìm lại" — cần người bấm `c`/`r` |

⚠ **Video TRƯỚC 11-12**: ô bình thường là **ĐỎ** `(0,0,255)`, nét đứt "nghi" là **VÀNG**
`(0,215,255)` ⇒ `pct_o_binh_thuong` của chúng bằng 0 và `pct_o_canh_bao` gộp phần lớn khung hình.
Payload ghi `bang_mau` (`"hud_style_11-12"` hay `"cu_truoc_11-12"`) ⇒ **đọc số phải đọc kèm ô đó**.

Chỉ số xuất ra:
- `giu_frame_med`  : số frame hiển thị ô **đứng yên** trước mỗi lần nhảy (med) ⇒ nhịp "dựt";
- `nhay_tam_med/p95/max` : bước nhảy tâm khi ô đổi vị trí (px);
- `pct_o_binh_thuong` / `pct_o_canh_bao` / `pct_o_ho_phach` : % frame hiển thị có ô xanh / đỏ /
  hổ phách. Ba cột này **KHÔNG cộng được** thành 100 % (một frame có thể có cả ô lẫn chip đỏ).
- `pct_net_dut` : **giữ để đọc video cũ** (nét đứt vàng trước 03-12). Video mới ⇒ `0` nghĩa là
  **không áp dụng**, không phải "không có nét đứt".
- `fps_video`, `so_frame`.

Cách dùng:
    python scripts/measure_hud_jitter.py data/demoip_1125-100334_web.mp4
    python scripts/measure_hud_jitter.py a_web.mp4 b_web.mp4 --out data/hud_jitter_..._metrics.json

Quy ước trung thực (AGENTS §6): mọi trường `*_n` = số mẫu; `None` = **chưa đo được** (không phải 0);
script thoát mã **1** nếu không đo được video nào (0 video ≠ "đã đo").
Artifact có `git_rev` / `git_dirty_code` / `lenh` / `do_luc` để số trích được vào báo cáo.
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.provenance import la_code_ban  # noqa: E402

# Ngưỡng dò màu (BGR) — LẤY TỪ `src/hud_style.py`, không chép hằng số.
#
# Vì sao (11-12, review độc lập P3-1): bản cũ hard-code `(r>170, g<90, b<90)` — khớp màu ĐỎ cũ
# nhưng KHÔNG khớp `MAU_BOX = (78,195,70)` xanh ⇒ `hop_tu_frame` trả `None` cho MỌI frame bình
# thường, `giu_frame_med`/`nhay_tam_*` thành `None`, còn `pct_o_do` đếm frame CẢNH BÁO trong khi
# nhãn in là "ô ĐỎ (bình thường)" — nhãn nói ngược giá trị. `MAU_XAC_NHAN` (g=168 < 170) trượt cả
# hai bộ dò ⇒ "chưa xác minh" vô hình với cả hai cột.
from src import hud_style  # noqa: E402

SU_DUNG_BANG_MAU = ("hud_style_11-12" if tuple(hud_style.MAU_BOX) != (0, 0, 255)
                    else "cu_truoc_11-12")
# Dung sai (Manhattan, tổng 3 kênh ≤ 3×ds). ĐO trên `demoip_1211-150723_web.mp4` frame 100:
#   ds = 10 → xanh 5 954 px · đỏ 0 · hổ phách 0
#   ds = 30 → xanh 9 176 px · đỏ 0 · hổ phách 0     ← chọn: ô thật ~9 000 px, cảnh báo đúng bằng 0
#   ds = 60 → xanh 183 492 px · **đỏ 21 291** · hổ phách 0
# ⇒ 60 (bản nháp đầu) gom cả da/vải vào "cảnh báo" ⇒ `pct_o_canh_bao` = 100 % trên phiên KHÔNG có
# cảnh báo nào. Đừng nâng lại mà chưa đo: dò-màu trên video nén chỉ tách được khi dung sai hẹp.
_DUNG_SAI_MAU = 30
_MIN_PIXEL_O = 80        # ít pixel hơn ⇒ coi như không có ô (nhiễu nén H.264)
_MIN_PIXEL_BANNER = 3000  # banner "MẤT DẤU" là khối đặc ⇒ nhiều pixel hơn hẳn một viền ô


def _mat_mau(frame, mau, dung_sai=None):
    """Mặt nạ pixel thuộc một màu HUD (BGR) — màu đích LẤY TỪ `hud_style`."""
    ds = _DUNG_SAI_MAU if dung_sai is None else int(dung_sai)
    d = np.abs(frame.astype(int) - np.array(mau, dtype=int)).sum(axis=2)
    return d <= 3 * ds


def _mat_na(frame):
    """Pixel màu ĐỎ (cảnh báo)."""
    return _mat_mau(frame, hud_style.MAU_CANH_BAO)


def _mat_xanh(frame):
    """Pixel màu XANH (đang bám bình thường) — có từ bảng màu 11-12."""
    return _mat_mau(frame, hud_style.MAU_BOX)


def _mat_ho_phach(frame):
    """Pixel HỔ PHÁCH (chưa xác minh / đang tìm lại)."""
    return _mat_mau(frame, hud_style.MAU_XAC_NHAN)


def _mat_vang(frame):
    """Nét đứt VÀNG `(0,215,255)` — CHỈ video trước 03-12 (giữ để đọc artifact cũ)."""
    return _mat_mau(frame, (0, 215, 255))


def hop_tu_frame(frame, bang_mau=None):
    """Trả `((x1,y1,x2,y2), n_pixel)` của **viền ô bình thường** hoặc `(None, n)`.

    Màu dò là **ô bình thường** theo bảng màu đang chạy: XANH `MAU_BOX` từ 11-12, ĐỎ `(0,0,255)`
    trước đó. Trước 11-12 hàm này hard-code đỏ ⇒ trên video mới nó trả `None` cho MỌI frame bình
    thường (đo được: `hop_tu_frame` = None toàn bộ), làm `giu_frame_med`/`nhay_tam_*` thành `None`.

    Banner/chip "MẤT DẤU" cũng là màu cảnh báo — nhưng đó là ĐỎ, **khác màu ô bình thường** kể từ
    11-12, nên với video mới không còn lẫn. Với video CŨ (ô đỏ) vẫn giữ phép loại "khối đặc".
    """
    bm = SU_DUNG_BANG_MAU if bang_mau is None else bang_mau
    m = _mat_xanh(frame) if bm == "hud_style_11-12" else _mat_mau(frame, (0, 0, 255))
    n = int(m.sum())
    if n < _MIN_PIXEL_O:
        return None, n
    ys, xs = np.nonzero(m)
    x1, y1, x2, y2 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
    # Banner "MẤT DẤU" = **khối đặc** đỏ có chữ trắng bên trong ⇒ tỉ lệ đỏ tính trên CẢ hộp chỉ ~14 %
    # (đo 25-11: 1 050/7 275 px) nên test "khối đặc" theo cả hộp KHÔNG bắt được — phải xét RUỘT hộp:
    # viền ô rỗng ruột (đỏ chỉ ở 2–3 px sát biên), banner thì ruột vẫn đỏ ~60–70 %.
    rx1, ry1, rx2, ry2 = x1 + 4, y1 + 4, x2 - 4, y2 - 4
    if (rx2 - rx1) >= 4 and (ry2 - ry1) >= 4:
        ruot = float(m[ry1:ry2, rx1:rx2].mean())
        # Đo 25-11 (frame 403 của phiên 100334): banner ruột đỏ **0,184**, ô thật ruột **0,000**;
        # còn "cả hộp" thì banner 0,139 < ô thật 0,308 ⇒ phải xét RUỘT, và ngưỡng 0,10 là ranh giới
        # quan sát được. Thêm điều kiện DẸT (rộng/cao > 5) để không loại oan một ô thật có vật đỏ bên
        # trong (banner 285×19 = 15:1).
        if ruot > 0.10 and (x2 - x1) / max(1, y2 - y1) > 5:
            return None, n        # khối đặc = banner, không phải ô
    return (x1, y1, x2, y2), n


def dem_vang(frame) -> int:
    """Số pixel nét-đứt VÀNG — chỉ có nghĩa với video trước 03-12."""
    return int(_mat_vang(frame).sum())


def _dai_nhay(v: float) -> str:
    """Chia dải bước nhảy — để A/B thấy ô làm mượt biến 1 cú nhảy thành nhiều bước nhỏ."""
    for nguong, ten in ((20, "<20px"), (50, "20-50px"), (100, "50-100px"), (200, "100-200px")):
        if v < nguong:
            return ten
    return ">=200px"


def do_video(path: Path, buoc_lay_mau: int = 1) -> dict:
    """Đo 1 video. `buoc_lay_mau=1` = mọi frame hiển thị (đúng thứ người xem thấy)."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"[loi] không mở được video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    # 11-12: bảng màu phải nhận theo TỪNG VIDEO, không theo code đang chạy — code hiện tại vẽ XANH
    # nhưng video quay 20-11 vẽ ĐỎ, nên dò-một-bảng-màu cho ra "ô bình thường 0 %" trên video cũ
    # (đo được: `demoip_1120-224057_web.mp4` ra 0/0/0 với cả ba cột). Dò cả hai rồi chọn.
    bang_mau_video = _nhan_bang_mau(path)
    o_theo_frame = []
    so_do = so_vang = so_frame = 0
    # 11-12: đếm theo BA màu trạng thái (bảng màu `hud_style`), không gộp làm một cột "đỏ".
    so_xanh = so_ho_phach = so_do_cu = 0
    i = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if i % buoc_lay_mau == 0:
            so_frame += 1
            hop, n_do = hop_tu_frame(fr, bang_mau_video)
            n_vang = dem_vang(fr)
            if hop is not None:
                so_do += 1
            if n_vang > 150:
                so_vang += 1
            if int(_mat_xanh(fr).sum()) > _MIN_PIXEL_O:
                so_xanh += 1
            if int(_mat_ho_phach(fr).sum()) > _MIN_PIXEL_O:
                so_ho_phach += 1
            if int(_mat_mau(fr, (0, 0, 255)).sum()) > _MIN_PIXEL_O:
                so_do_cu += 1
            o_theo_frame.append(hop if hop is not None else (None, n_do, n_vang))
        i += 1
    cap.release()
    if so_frame == 0:
        raise SystemExit(f"[loi] video không có frame: {path}")


    # chuỗi "ô đứng yên" (cùng tâm ±0.6 px) và bước nhảy khi đổi
    giu = []
    nhay = []            # bước nhảy KHI ĐANG BÁM liên tục (frame trước cũng có ô)
    dich_chuyen = []     # dịch chuyển tâm MỖI frame hiển thị (gồm cả 0) — đại lượng "trượt/giật"
    nhay_sau_gap = []    # bước nhảy ngay sau khi ô biến mất ≥1 frame (tái bám — KHÔNG phải jitter)
    run = 1
    prev = None
    truoc_co_o = False
    for o in o_theo_frame:
        co_o = isinstance(o, tuple) and len(o) == 4
        if not co_o:
            truoc_co_o = False
            if prev is not None:
                giu.append(run)
                run = 1
                prev = None
            continue
        c = ((o[0] + o[2]) / 2.0, (o[1] + o[3]) / 2.0)
        if prev is None:
            prev, truoc_co_o = c, True
            continue
        d = ((c[0] - prev[0]) ** 2 + (c[1] - prev[1]) ** 2) ** 0.5
        if truoc_co_o:
            dich_chuyen.append(d)
        if d < 0.6:
            run += 1
        else:
            giu.append(run)
            (nhay if truoc_co_o else nhay_sau_gap).append(d)
            run = 1
        prev, truoc_co_o = c, True
    if run:
        giu.append(run)

    def _p95(v):
        if not v:
            return None
        v = sorted(v)
        return v[min(len(v) - 1, int(0.95 * len(v)))]

    dai = {}
    for d in nhay:
        khoa = _dai_nhay(d)
        dai[khoa] = dai.get(khoa, 0) + 1

    return {
        "video": path.name,
        # Dịch chuyển tâm mỗi frame hiển thị: "0,00" = ô đứng yên rồi nhảy từng cục; "~1-2" = trượt đều.
        "dich_chuyen_frame_med": round(st.median(dich_chuyen), 2) if dich_chuyen else None,
        "dich_chuyen_frame_p95": round(_p95(dich_chuyen), 2) if dich_chuyen else None,
        "dich_chuyen_frame_n": len(dich_chuyen),
        "dai_buoc_nhay": dai,
        "fps_video": round(float(fps), 3),
        "so_frame": so_frame,
        "giu_frame_med": st.median(giu) if giu else None,
        # `*_n` bắt buộc: `None` = chưa đo được, không phải 0
        "giu_frame_med_n": len(giu),
        "nhay_tam_med": round(st.median(nhay), 2) if nhay else None,
        "nhay_tam_p95": round(_p95(nhay), 2) if nhay else None,
        "nhay_tam_max": round(max(nhay), 2) if nhay else None,
        "nhay_tam_n": len(nhay),
        # Tách riêng: nhảy NGAY SAU khi ô biến mất rồi hiện lại KHÁC bản chất với jitter khi đang bám.
        "nhay_sau_gap_n": len(nhay_sau_gap),
        "nhay_sau_gap_max": round(max(nhay_sau_gap), 2) if nhay_sau_gap else None,
        # Cột MỚI (11-12): ba màu trạng thái. `pct_o_do`/`o_do_n` GIỮ TÊN để artifact cũ so được,
        # nhưng nghĩa của nó đổi theo bảng màu ⇒ đọc kèm `bang_mau`.
        # `pct_o_binh_thuong` = % frame có Ô BÌNH THƯỜNG, theo bảng màu CỦA CHÍNH VIDEO đó.
        "pct_o_binh_thuong": round(100.0 * (so_xanh if bang_mau_video == "hud_style_11-12"
                                            else so_do_cu) / so_frame, 2),
        "pct_o_canh_bao": round(100.0 * so_do / so_frame, 2),
        "pct_o_ho_phach": round(100.0 * so_ho_phach / so_frame, 2),
        "o_binh_thuong_n": so_xanh if bang_mau_video == "hud_style_11-12" else so_do_cu,
        # `pct_o_do` GIỮ TÊN để artifact cũ so được: với video cũ nó = % frame ô đỏ bình thường
        # (71,37 % ở `demoip_1125-100334`); với video mới nó = % frame có ĐỎ **cảnh báo** ⇒ đọc kèm
        # `bang_mau`. Đây đúng cái bẫy đã gây lỗi, nên tên cột cũ không được "sửa cho đẹp".
        "pct_o_do": round(100.0 * so_do / so_frame, 2),
        "o_do_n": so_do,
        "o_ho_phach_n": so_ho_phach,
        "pct_net_dut": round(100.0 * so_vang / so_frame, 2),
        "bang_mau": bang_mau_video,
    }


def _nhan_bang_mau(path: Path, so_frame_lay_mau: int = 12) -> str:
    """Đoán video vẽ ô bình thường bằng XANH (>= 11-12) hay ĐỎ (cũ) — đếm pixel trên vài frame.

    Vì sao phải làm: bảng màu của code đang chạy KHÔNG nói gì về video đã quay trước đó. Đo bằng
    một bảng màu sai cho ra "ô bình thường 0 %" — trông như "phiên không có ô" chứ không như lỗi.
    """
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return SU_DUNG_BANG_MAU
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    buoc = max(1, n // so_frame_lay_mau) if n else 1
    xanh = do_cu = 0
    i = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if i % buoc == 0:
            xanh += int(_mat_xanh(fr).sum())
            do_cu += int(_mat_mau(fr, (0, 0, 255)).sum())
        i += 1
    cap.release()
    return "hud_style_11-12" if xanh >= do_cu else "old_red"


def _git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=_REPO_ROOT, capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _git_dirty_code() -> bool | None:
    """Bẩn **bỏ qua `data/` và `.scratch/`** — đo lại thì chính artifact bị sửa (AGENTS §6).

    `None` = không hỏi được git (không phải repo/hỏng), KHÔNG phải "sạch".
    """
    out = _git("status", "--porcelain")
    if out is None or out == "" and _git("rev-parse", "HEAD") == "":
        return None
    return la_code_ban(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Đo jitter/chế độ vẽ ô trên video HUD của `demoip`.")
    ap.add_argument("videos", nargs="+", help="đường dẫn `*_web.mp4` (hoặc video HUD bất kỳ)")
    ap.add_argument("--out", default=None, help="ghi JSON (mặc định chỉ in bảng)")
    ap.add_argument("--buoc-lay-mau", type=int, default=1,
                    help="lấy mẫu mỗi N frame hiển thị (mặc định 1 = mọi frame)")
    args = ap.parse_args(argv)

    ket_qua = []
    for v in args.videos:
        p = Path(v)
        if not p.is_file():
            print(f"[loi] không thấy {p}")
            continue
        r = do_video(p, buoc_lay_mau=max(1, args.buoc_lay_mau))
        ket_qua.append(r)
        print(f"\n=== {r['video']} ===")
        print(f"  {r['so_frame']} frame hiển thị @ {r['fps_video']} fps")
        if r["giu_frame_med"] is None and r["nhay_tam_med"] is None:
            print("  [canh bao] KHÔNG thấy ô đỏ nào ⇒ video này không phải bản có HUD ô đỏ"
                  " (0 mẫu ≠ 'jitter = 0')")
        else:
            print(f"  ô đứng yên: med {r['giu_frame_med']} frame (n={r['giu_frame_med_n']})"
                  f" ⇒ nhảy mỗi ~{(r['giu_frame_med'] or 0) / max(r['fps_video'], 1e-6) * 1000:.0f} ms")
            print(f"  bước nhảy tâm (đang bám liên tục): med {r['nhay_tam_med']} px"
                  f" · p95 {r['nhay_tam_p95']} · max {r['nhay_tam_max']} px (n={r['nhay_tam_n']})")
            if r["dich_chuyen_frame_n"]:
                print(f"  dịch chuyển/frame hiển thị: med {r['dich_chuyen_frame_med']} px"
                      f" · p95 {r['dich_chuyen_frame_p95']} (n={r['dich_chuyen_frame_n']})"
                      "  [0,00 = ô ĐỨNG YÊN rồi nhảy; ~1-2 = trượt đều]")
            if r["dai_buoc_nhay"]:
                tong = sum(r["dai_buoc_nhay"].values())
                phan = " · ".join(f"{k}: {v} ({100 * v / tong:.0f} %)"
                                  for k, v in sorted(r["dai_buoc_nhay"].items()))
                print(f"  phân bố bước nhảy ({tong} lần): {phan}")
            if r["nhay_sau_gap_n"]:
                print(f"  nhảy sau khi ô biến mất rồi hiện lại (tái bám, KHÔNG phải jitter):"
                      f" max {r['nhay_sau_gap_max']} px (n={r['nhay_sau_gap_n']})")
        # Nhãn phải KHỚP giá trị (bản cũ in "ô ĐỎ (bình thường)" trong khi đếm frame CẢNH BÁO).
        if r["bang_mau"] == "hud_style_11-12":
            print(f"  ô XANH (bình thường): {r['pct_o_binh_thuong']} % frame"
                  f" · ô/chip ĐỎ (cảnh báo): {r['pct_o_canh_bao']} %"
                  f" · HỔ PHÁCH (chưa xác minh): {r['pct_o_ho_phach']} %")
        else:
            print(f"  ô ĐỎ (bình thường, bảng màu CŨ): {r['pct_o_do']} % frame"
                  f" · nét đứt vàng (nghi/chưa xác minh): {r['pct_net_dut']} %")

    if not ket_qua:
        print("[loi] không đo được video nào ⇒ KHÔNG phải 'đã đo'")
        return 1

    if args.out:
        payload = {
            "lenh": "python scripts/measure_hud_jitter.py " + " ".join(args.videos),
            "do_luc": datetime.now().astimezone().isoformat(timespec="seconds"),
            "git_rev": _git("rev-parse", "--short", "HEAD") or None,
            "git_dirty_code": _git_dirty_code(),
            "buoc_lay_mau": args.buoc_lay_mau,
            "bang_mau": SU_DUNG_BANG_MAU,
            "ket_qua": ket_qua,
            "ghi_chu": "Số đo trên KHUNG HÌNH VẼ RA (dò màu), không phải CSV mỗi bước VOS.",
            # 11-12: phép dò đổi từ "ngưỡng TỪNG KÊNH" sang "khoảng cách Manhattan ≤ 3×30", nên số
            # của video cũ KHÔNG so trực tiếp được với artifact trước 11-12. Đo `demoip_1125-100334`:
            # artifact cũ 71,37 % → nay 82,02 % (dung sai mới bắt thêm pixel viền mảnh). Ghi thẳng
            # vào payload để không ai trích chéo hai định nghĩa.
            "dinh_nghia": {
                "phuong_phap": "Manhattan 3 kenh <= 3*_DUNG_SAI_MAU",
                "dung_sai_mau": _DUNG_SAI_MAU,
                "so_sanh_voi_artifact_truoc_11_12":
                    "KHÔNG so trực tiếp — phép dò đổi định nghĩa (xem docstring)",
            },
        }
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
        print(f"\n[artifact] {args.out} (git_rev={payload['git_rev']},"
              f" git_dirty_code={payload['git_dirty_code']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
