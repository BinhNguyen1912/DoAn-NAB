"""Đo HIỆU QUẢ của cổng MẶT: nó ẩn ĐÚNG chỗ (ô bám phủ mặt) hay ẩn OAN, và ẩn được bao nhiêu mask.

Vì sao có (đêm 29-11): `scripts/do_bam_sang_mat.py` đo **triệu chứng** (ô bám phủ mặt 3,90 % các mẫu)
nhưng **không** trả lời được "cổng MẶT 28-11 có ích hay chỉ che" — vì mọi CSV lúc đó sinh **trước**
28-11 nên **không có cột `bam_mat`** (kiểm: 0/93 file). Cột đó đã có trong `CSV_HEADER` từ 28-11
(`src/metrics_logger.py`, cột cuối) ⇒ chỉ cần **quay phiên mới có cổng** rồi chấm chéo.

Câu hỏi script trả lời, trên **cùng một bước**:
  - `phu_mat`    : (diện tích ô ∩ mặt) / (diện tích **MẶT**) ≥ `--nguong-phu` (0,5) — tức ô che quá
    nửa một khuôn mặt. Đây là tiêu chí của baseline `do_bam_sang_mat.py` (con số 3,90 %/4,04 % sinh
    từ nó) để **so được với baseline**; nó **KHÔNG** phải tiêu chí của cổng.
  - `bam_mat`    : cổng MẶT có quyết định ẩn bước đó (cột CSV).
  ⇒ `cong_bat_dung` (ẩn + phủ mặt) / `cong_bo_sot` (phủ mặt mà không ẩn) / `cong_bat_oan` (ẩn mà ô
  KHÔNG phủ mặt) + `dien_tich_mask_bi_an` (px mask mà cổng đã chặn vẽ).

**Hai tiêu chí, đừng trộn** (`src/face_guard.py:80-81`): cổng ẩn khi `tam ∧ phu ≥ 0,5 ∧ chua ≥ 0,6`,
trong đó `phu` = phần **Ô** bị mặt phủ, `chua` = phần **MẶT** nằm trong ô. Trên cùng 820 mẫu đã đo:
`chua ≥ 0,5` → 32 mẫu; `chua ≥ 0,6` → 29; chồng mặt bất kỳ (> 0) → **123** ⇒ "3,90 %" là **một điểm
trên đường cong**, không phải "tỉ lệ". Cột `mat_phu/mat_chua/mat_tam` trong CSV (từ 29-11) mới là
tiêu chí CỦA CỔNG; script này in thêm `mat_phu_csv` để đối chiếu hai đường.

Vì sao ánh xạ bước → frame ở đây KHÔNG dùng "cộng dồn `latency_ms` × `ti_le_bu`" (ngược với
`do_bam_sang_mat.py`): nguồn ở đây là **file đọc tuần tự** nên `FrameRecord.frame_idx` chính là chỉ số
frame nguồn — chính xác tuyệt đối; `latency_ms` chỉ là thời gian ENGINE (thiếu cả thời gian đọc frame/
vẽ) nên cộng dồn chỉ là xấp xỉ, và với nguồn file tốc độ đọc không khớp thời lượng clip. Script tự
kiểm `frame_idx` tăng dần; nếu bất thường thì mới rơi về ánh xạ theo `latency` và khai `anh_xa` để
người đọc biết số được dựng bằng cách nào.

Giới hạn phải nói khi trích:
  (a) đây là **recall của cổng** trên đúng MỘT clip ⇒ không phải "tỉ lệ đúng của hệ";
  (b) YuNet @0,6 sót mặt nghiêng/khuất ⇒ `o_phu_mat` là **cận dưới**, nên `cong_bo_sot` cũng là cận dưới;
  (c) `CongMat(moi_buoc=2)` chỉ dò mỗi 2 bước ⇒ `bam_mat` có thể "cũ" 1 bước;
  (d) KHÔNG phải mIoU mask vs GT — muốn thế phải có GT (`./run miou`).

Chạy:

    python scripts/do_hieu_qua_cong_mat.py --clip data/demoip_1127-220002_web.mp4 \
        --bbox 300,84,224,316 --frames 60 --out data/cong_mat_hieu_qua_2026-11-29_metrics.json
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Dùng lại helper của script đo triệu chứng (một nguồn cho 3 phép tính: dựng ô từ tâm, tỉ lệ phủ, provenance).
from do_bam_sang_mat import (  # noqa: E402
    MAT_MODEL_MAC_DINH, _git, _loadavg_1m, _o_tu_tam, _so, _ti_le_phu, _ti_le_bu,
    _thoi_diem_buoc,
)
from src.provenance import la_code_ban, mo_ta_bo_qua  # noqa: E402


def _ghi_chu(phu_mat, bam_mat, mask_area, nghi):
    """Một bước có phải "hệ ĐANG VẼ mask trên mặt" không (ca người dùng thấy) — cùng định nghĩa
    `phu_mat_co_mask` của `do_bam_sang_mat.py`: phủ mặt + mask còn + không ở trạng thái nghi."""
    return bool(phu_mat) and bool(mask_area) and not bool(nghi)


def _buoc_chi_tiet(i, r, o, phu, co_mat):
    """Một bước → dict để chấm. HÀM THUẦN, và là **nguồn duy nhất** của bộ khoá.

    Vì sao tách ra: bản trước `_do()` tự dựng dict với khoá `mat_moi_csv` còn `_tong_hop()` đọc khoá
    `mat_moi` ⇒ trên đường chạy thật `tuoi` luôn `True`, tức **việc "chỉ chấm bước dò tươi" là no-op**
    mà test vẫn xanh (test tự dựng dict bằng khoá khác). Nay `_do()` và test dùng **cùng** hàm này.
    """
    mat_moi = getattr(r, "mat_moi", None)
    return {
        "buoc": i, "frame_idx": int(r.frame_idx),
        "co_o": o is not None, "co_mat": co_mat, "phu_mat": phu,
        "bam_mat": None if r.bam_mat is None else bool(r.bam_mat),
        "mask_area": _so(r.mask_area), "nghi": bool(r.nghi_doi_tuong),
        "latency_ms": round(float(r.latency_ms or 0.0), 1),
        # Nguyên liệu cổng ghi trong CSV (29-11): có ⇒ chấm lại được offline, KHÔNG cần dò mặt lại.
        "mat_phu_csv": _so(getattr(r, "mat_phu", None)),
        # 30-11: `False` = bước đó cổng dùng lại danh sách mặt của lần dò TRƯỚC (cách 1…`moi_buoc-1`
        # bước) ⇒ `mat_phu_csv`/`bam_mat` không phải phép đo của frame này (xem `_tong_hop`).
        "mat_moi": None if mat_moi is None else bool(mat_moi),
        # 30-11: số thứ tự lần SUY LUẬN sinh ra số liệu của dòng (cột `buoc_seq`, ở CUỐI CSV). Dùng để
        # biết "dòng thuộc BƯỚC nào" (trước 30-11 dòng của bước N từng mang số của bước N+1 — ticket
        # `lech-buoc-smooth-display`). TRỐNG = CSV sinh trước cột này / đường không khai.
        "buoc_seq": getattr(r, "buoc_seq", None),
    }


def _kiem_seq(buoc: list) -> dict:
    """Đếm xem cột `buoc_seq` có **NHẢY BƯỚC** không — HÀM THUẦN.

    `buoc_seq` là `StampedResult.seq`, chốt **cùng khoá** với `bam_mat`/`mat_*` lúc publish ⇒ nó chứng
    minh "4 cột cổng MẶT của dòng này đến từ CÙNG một lần suy luận", nhưng nó **KHÔNG** tự phát hiện
    được race `lech-buoc-smooth-display`: nếu dòng mang số của bước N+1 thì `buoc_seq` cũng là N+1
    (cùng một stamp) ⇒ `lech = 0`. Vì thế khoá hồi quy của race là test ở tầng worker
    (`tests/test_smooth_display.py::TestCongMatChotTheoBuoc`), **không** phải hàm này.

    Cái hàm này đo được: vòng hiển thị có BỎ lần publish nào không (`lech > 0` = một dòng không liền
    kề dòng trước — chuyện bình thường khi vẽ chậm hơn suy luận, vd 250 ms/bước). `n < 2` ⇒ **chưa kết
    luận** (cùng bẫy `n < 2` của §6).
    """
    co = [b.get("buoc_seq") for b in buoc if b.get("buoc_seq") is not None]
    return {
        "buoc_seq_co_cot": bool(co),
        "buoc_seq_n": len(co),
        "buoc_seq_lech": sum(1 for a, b in zip(co, co[1:]) if b != a + 1),
        # `True` = chưa đủ mẫu để nói gì (n < 2) — đừng đọc `buoc_seq_lech = 0` thành "đã kiểm, khớp".
        "buoc_seq_chua_ket_luan": len(co) < 2,
    }


def _ap_cong_cam(tong: dict, co_cong: bool, hieu_luc) -> dict:
    """Cổng MẶT **CÂM** cả phiên (thiếu `models/face/*.onnx` ⇒ `BoDoMat.hieu_luc is False`).

    Ca này nguy hiểm vì nó TRÔNG như "cổng bật mà không bắt được gì": mọi bước đều có `bam_mat` trống,
    `mat_*` = 0 ⇒ `recall = 0,0` và `cong_bo_sot = N` — đọc thành "cổng bỏ sót N bước". Thực tế là
    **chưa đo được gì** (bẫy `0/None ≠ đã đo`). Nay: `recall`/`chinh_xac`/bản GỘP = `None`, cờ
    `cong_cam = True` để chỗ in cảnh báo. HÀM THUẦN (test được, không I/O).
    """
    tong["cong_cam"] = bool(co_cong and hieu_luc is False)
    if tong["cong_cam"]:
        for k in ("recall", "chinh_xac", "recall_gop", "chinh_xac_gop"):
            tong[k] = None
    return tong


def _tong_hop(buoc, nguong_phu=0.5, co_cong=True):
    """Gộp danh sách bước → bảng đếm. HÀM THUẦN (test được, không I/O).

    `buoc` = list dict có `phu_mat` (float|None), `bam_mat` (bool|None), `mask_area` (float|None),
    `nghi` (bool), `mat_moi` (bool|None). `co_cong` = phiên này CÓ cổng MẶT hay không (đối chứng).

    Ngữ nghĩa `bam_mat` (đoc từ `metrics_logger.CSV_HEADER`: "Trống = không ẩn"): ô **trống nghĩa là
    cổng im lặng**, KHÔNG phải "chưa chấm". Chỉ phiên ĐỐI CHỨNG (không cổng) mới thật sự "chưa chấm"
    ⇒ `recall`/`chinh_xac` = `None` (chưa đo được), không phải 0.

    **`mat_moi` (30-11):** `False` = bước đó cổng KHÔNG dò mặt lại (`moi_buoc = 2`) ⇒ `bam_mat` là
    phán quyết dựa trên danh sách mặt của **bước trước**, và `phu_mat` (dò tươi) so với nó là so hai
    frame khác nhau. Vì thế bước dán lại **không** vào mẫu số `buoc_phu_mat_do_duoc` và **không** đếm
    thành `cong_bo_sot`; đếm riêng `*_dan_lai` + `recall_gop` (gộp cả hai loại, để so được với số công
    bố trước 30-11). CSV cũ không có cột ⇒ `mat_moi = None` ở mọi bước ⇒ **hành vi y cũ** (`mat_moi_co_cot`).
    """
    d = {
        "buoc_tong": len(buoc),
        "buoc_co_o": 0,            # có ô hợp lệ (dựng được từ tâm + wh)
        "buoc_co_mat": 0,          # YuNet thấy ≥ 1 mặt trên frame đó
        "buoc_phu_mat": 0,         # ô che > nguong_phu diện tích một mặt
        "buoc_phu_mat_do_duoc": 0,  # ...có cổng để chấm VÀ mặt dò tươi (mẫu số của `recall`)
        "buoc_phu_mat_dan_lai": 0,  # ...nhưng số của cổng là mặt DÁN LẠI ⇒ không dùng chấm recall
        "buoc_phu_mat_khong_cham": 0,  # ...hoặc bước đó cổng KHÔNG chấm (mask rỗng / cổng tắt)
        "buoc_phu_mat_co_mask": 0,  # ca người dùng thấy: mask vẫn được vẽ trên mặt
        "cong_bat": 0,             # `bam_mat = 1`
        "cong_bat_moi": 0,         # ...và mặt dò tươi (mẫu số của `chinh_xac`)
        "cong_bat_dung": 0,        # ẩn VÀ ô phủ mặt  (recall, chỉ bước dò tươi)
        "cong_bat_dung_dan_lai": 0,  # ...trên bước dán lại (chỉ dùng cho `recall_gop`)
        "cong_bat_oan": 0,         # ẩn mà ô KHÔNG phủ mặt (false alarm, chỉ bước dò tươi)
        "cong_bat_oan_dan_lai": 0,  # ...trên bước dán lại (chỉ dùng cho `chinh_xac_gop`)
        "cong_bat_khong_cham": 0,  # ...ở bước cổng KHÔNG chấm ⇒ KHÔNG vào bất kỳ tử/mẫu số nào
        "cong_bo_sot": 0,          # ô phủ mặt mà KHÔNG ẩn, ở bước dò tươi
        "cong_bo_sot_dan_lai": 0,  # ...ở bước dán lại: KHÔNG phải bằng chứng cổng bỏ sót
        "cong_bo_sot_khong_cham": 0,  # ...ở bước cổng KHÔNG chấm (mask rỗng / cổng tắt)
        "cong_chua_cham": 0,       # KHÔNG có cổng ⇒ không có phán quyết nào để chấm
        "buoc_mat_moi": 0,         # số bước YuNet dò THẬT
        "buoc_mat_dan_lai": 0,     # số bước dùng lại danh sách mặt của bước trước
        "mat_moi_co_cot": any(b.get("mat_moi") is not None for b in buoc),
        "dien_tich_mask_bi_an": 0.0,
        "buoc_bi_an_con_mask": 0,  # ẩn nhưng model vẫn trả mask (⇒ cổng đã chặn việc VẼ)
    }
    for b in buoc:
        phu = b.get("phu_mat")
        bat = bool(b.get("bam_mat")) if co_cong else None
        mask = b.get("mask_area")
        mat_moi = b.get("mat_moi")
        # CSV **có** cột `mat_moi` ⇒ chỉ bước `mat_moi is True` là phép đo của frame đó. `None` ở đây
        # nghĩa là bước đó cổng KHÔNG chấm (mask rỗng / cổng tắt do ô chọn) ⇒ không dùng làm mẫu số
        # (bẫy `0/None ≠ đã đo`). CSV **không** có cột (trước 30-11) ⇒ coi như tươi, giữ hành vi cũ.
        if d["mat_moi_co_cot"]:
            loai = "tuoi" if mat_moi is True else ("dan_lai" if mat_moi is False else "khong_cham")
        else:
            loai = "tuoi"
        tuoi = loai == "tuoi"
        if mat_moi is True:
            d["buoc_mat_moi"] += 1
        elif mat_moi is False:
            d["buoc_mat_dan_lai"] += 1
        co_phu = phu is not None and phu >= nguong_phu
        if b.get("co_o"):
            d["buoc_co_o"] += 1
        if b.get("co_mat"):
            d["buoc_co_mat"] += 1
        if co_phu:
            d["buoc_phu_mat"] += 1
            if co_cong:
                d["buoc_phu_mat_" + {"tuoi": "do_duoc", "dan_lai": "dan_lai",
                                     "khong_cham": "khong_cham"}[loai]] += 1
            if _ghi_chu(True, bat, mask, b.get("nghi")):
                d["buoc_phu_mat_co_mask"] += 1
        if bat is None:
            d["cong_chua_cham"] += 1
            continue
        if bat:
            d["cong_bat"] += 1
            if tuoi:
                d["cong_bat_moi"] += 1
            if loai == "khong_cham":
                # Ba trạng thái phải có BA nhánh: bước cổng không chấm mà `bam_mat = 1` (đọc
                # `bam_mat()` và `do_gan_day()` ở hai thời điểm — ticket `lech-buoc-smooth-display`)
                # không được rơi vào `*_dan_lai`, nếu không `recall_gop`/`chinh_xac_gop` có thể > 1.
                d["cong_bat_khong_cham"] += 1
            elif co_phu:
                d["cong_bat_" + ("dung" if tuoi else "dung_dan_lai")] += 1
            else:
                d["cong_bat_" + ("oan" if tuoi else "oan_dan_lai")] += 1
            if mask:
                d["dien_tich_mask_bi_an"] += float(mask)
                d["buoc_bi_an_con_mask"] += 1
        elif co_phu:
            d[{"tuoi": "cong_bo_sot", "dan_lai": "cong_bo_sot_dan_lai",
               "khong_cham": "cong_bo_sot_khong_cham"}[loai]] += 1
    d["dien_tich_mask_bi_an"] = round(d["dien_tich_mask_bi_an"], 1)
    # Mẫu số của recall = số bước phủ mặt MÀ CÓ CỔNG ĐỂ CHẤM. Phiên đối chứng (không cổng) ⇒ `None`
    # ("chưa đo"), không phải 0 — bẫy "0/None ≠ đã đo" đã gặp 3 lần trong repo.
    n_phu = d["buoc_phu_mat_do_duoc"]
    d["recall"] = round(d["cong_bat_dung"] / n_phu, 4) if n_phu else None
    d["recall_n"] = n_phu
    n_bat = d["cong_bat_moi"]
    d["chinh_xac"] = round(d["cong_bat_dung"] / n_bat, 4) if n_bat else None
    d["chinh_xac_n"] = n_bat
    # Số GỘP (cả bước dán lại) = đại lượng mà mọi artifact trước 30-11 thật sự đã in ⇒ chỉ dùng để
    # so với số cũ, KHÔNG dùng để tuyên bố recall.
    n_phu_gop = n_phu + d["buoc_phu_mat_dan_lai"]
    d["recall_gop"] = (round((d["cong_bat_dung"] + d["cong_bat_dung_dan_lai"]) / n_phu_gop, 4)
                       if n_phu_gop else None)
    d["recall_gop_n"] = n_phu_gop
    n_bat_gop = d["cong_bat"]
    d["chinh_xac_gop"] = (round((d["cong_bat_dung"] + d["cong_bat_dung_dan_lai"]) / n_bat_gop, 4)
                          if n_bat_gop else None)
    return d


def _chay(clip, bbox, frames, image_size, cong_mat, min_score):
    """Chạy pipeline THẬT (SAM 2) trên clip với `preselect_bbox`; trả `metrics.records`."""
    from src.face_guard import BoDoMat, CongMat
    from src.metrics_logger import MetricsLogger
    from src.prompt_selector import PromptSelector
    from src.smooth_display import run_smooth_display
    from src.tracker_engine import TrackerEngine
    from src.visualizer import Visualizer

    import cv2

    cap = cv2.VideoCapture(str(clip))
    ok, f0 = cap.read()
    cap.release()
    if not ok:
        raise SystemExit(f"[LOI] không đọc được frame đầu của {clip}")

    cong = CongMat(bo_do=BoDoMat(min_score=min_score), moi_buoc=2) if cong_mat else None
    engine = TrackerEngine.build_default(image_size=image_size, mask_threshold=-1.0)
    metrics = MetricsLogger()
    summary = run_smooth_display(
        source=str(clip), engine=engine, selector=PromptSelector(frame_shape=f0.shape),
        display=lambda _img, _mode: -1, max_frames=frames, preselect_bbox=bbox,
        visualizer=Visualizer(show_trajectory=False), metrics=metrics, cong_mat=cong,
        box_smooth_tau_ms=None,
    )
    return summary, metrics, (f0.shape[0], f0.shape[1]), cong


def _do(clip, bbox, frames, image_size, cong_mat, nguong_phu, mat_model, min_score):
    """Chạy + chấm từng bước. Trả `(payload, bang_in)`."""
    import cv2

    from src.face_guard import BoDoMat

    t0 = time.perf_counter()
    summary, metrics, shape, cong = _chay(clip, bbox, frames, image_size, cong_mat, min_score)
    # `cho_phep_bam_mat = True` nghĩa là người dùng CỐ Ý chọn ô phủ mặt ở `chon()` (28-11) ⇒ cổng
    # TẮT cho cả phiên. Khi đó KHÔNG có phán quyết nào để chấm ⇒ `recall` phải là None ("cổng
    # tắt"), KHÔNG được đếm thành "bỏ sót": `binh2` từng báo bỏ sót 44/360 trong khi cổng đã tắt
    # từ frame 2 (ô chai cầm trước ngực chứa trọn khuôn mặt ⇒ `chua = 1,0`).
    tat_do_o_chon = bool(cong is not None and cong.cho_phep_bam_mat)

    cap = cv2.VideoCapture(str(clip))
    n_video = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0

    det = BoDoMat(model=mat_model or None, min_score=min_score)
    idx = [r.frame_idx for r in metrics.records]
    dung_frame_idx = bool(idx) and idx == sorted(idx) and len(set(idx)) == len(idx)
    # Rơi về ánh xạ theo latency CHỈ khi frame_idx không dùng được (nguồn lặp/live).
    tong_latency = sum(float(r.latency_ms or 0.0) for r in metrics.records)
    bu = _ti_le_bu(n_video, fps, tong_latency)
    giay = _thoi_diem_buoc([float(r.latency_ms or 0.0) for r in metrics.records], bu or 1.0)

    buoc = []
    for i, r in enumerate(metrics.records):
        o = _o_tu_tam(r.center[0], r.center[1], r.bbox_w, r.bbox_h) if r.center is not None else None
        phu = None
        co_mat = False
        if dung_frame_idx:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(r.frame_idx))
            ok, frame = cap.read()
            if not ok:
                frame = None
        else:
            cap.set(cv2.CAP_PROP_POS_MSEC, float(giay[i]) * 1000.0)
            ok, frame = cap.read()
            frame = frame if ok else None
        if frame is not None:
            mat = det.detect(frame)
            if mat:
                co_mat = True
                if o is not None:
                    phu = max(_ti_le_phu(o, tuple(m[:4])) for m in mat)
        buoc.append(_buoc_chi_tiet(i, r, o, phu, co_mat))
    cap.release()

    tong = _tong_hop(buoc, nguong_phu, co_cong=bool(cong_mat) and not tat_do_o_chon)
    tong["cong_tat_do_o_chon"] = tat_do_o_chon
    _ap_cong_cam(tong, bool(cong_mat) and not tat_do_o_chon,
                 getattr(cong, "hieu_luc", None) if cong is not None else None)
    # Nghiệm thu của việc ghi nguyên liệu ra CSV (29-11): phải có `mat_phu` ở gần như MỌI bước có mask
    # — thiếu thì mọi kết luận về cổng vẫn phải dò lại mặt trên video (đại lượng sai dần theo ngày).
    co_mask = [b for b in buoc if b["mask_area"]]
    nguyen_lieu = [b for b in co_mask if b["mat_phu_csv"] is not None]
    tong["nguyen_lieu_co"] = len(nguyen_lieu)
    tong["nguyen_lieu_tong"] = len(co_mask)
    # `buoc_seq` (30-11) = `StampedResult.seq`, chốt CÙNG khoá với `bam_mat`/`mat_*` ⇒ nó nói "số liệu
    # trong dòng đến từ CÙNG một lần suy luận". `lech > 0` chỉ có nghĩa **vòng hiển thị BỎ một lần
    # publish** (bình thường khi vẽ chậm hơn suy luận) — KHÔNG phải "dòng mang số của bước khác" và
    # KHÔNG phát hiện được race `lech-buoc-smooth-display` (review vòng 4+5, P1).
    tong.update(_kiem_seq(buoc))
    # `.scratch/` là VÙNG NHÁP do AGENTS §8 quy định (ticket/plan/log tạm) — không phải source. Tính nó
    # vào `git_dirty_code` là báo bẩn GIẢ: đo trên cây sạch vẫn ra `dirty_code=True` (đã gặp 29-11, 2
    # lần) ⇒ artifact không bao giờ tái lập được. Dùng **một** định nghĩa duy nhất của repo
    # (`src/provenance.la_code_ban`) thay vì tự viết lại pathspec ở đây (review độc lập 30-11, P3).
    porcelain = _git("status", "--porcelain") or ""
    rev = _git("rev-parse", "--short", "HEAD")
    dirty_all = bool(porcelain)
    dirty_code = la_code_ban(porcelain)
    payload = {
        "schema": 1,
        "cau_hoi": "cổng MẶT ẩn ĐÚNG chỗ (ô bám phủ mặt) hay ẩn OAN, và ẩn được bao nhiêu mask",
        "clip": str(clip),
        "o_chon_xywh": list(bbox),
        "frames": frames,
        "image_size": image_size,
        "cong_mat": bool(cong_mat),
        "nguong_phu": nguong_phu,
        "mat_score": min_score,
        "anh_xa": "frame_idx" if dung_frame_idx else "latency",
        "ti_le_bu": bu,
        "frame_shape": list(shape),
        "processed": getattr(summary, "processed", None),
        "bam_mat_n": getattr(summary, "bam_mat_n", None),
        "tong": tong,
        # 30-11: `cong_bo_sot`/`cong_bat_dung`/`cong_bat_oan`/`buoc_phu_mat_do_duoc` GIỮ NGUYÊN TÊN
        # nhưng từ 30-11 chỉ đếm bước DÒ TƯƠI (`mat_moi = 1`) ⇒ artifact trước/sau 30-11 so cùng tên là
        # so hai định nghĩa. Khai tường minh để người đọc file không phải đoán.
        "dinh_nghia": {
            "cong_bat": "mọi bước cổng ẩn (mọi mẫu số) — so được với `bam_mat_n` của CSV",
            "cong_bat_dung": "ẩn VÀ ô phủ mặt, chỉ bước mặt DÒ TƯƠI (tử số `recall`)",
            "cong_bat_oan": "ẩn mà ô KHÔNG phủ mặt, chỉ bước DÒ TƯƠI",
            "cong_bo_sot": "ô phủ mặt mà KHÔNG ẩn, chỉ bước DÒ TƯƠI (bước dán lại ở `*_dan_lai`)",
            "buoc_phu_mat_do_duoc": "mẫu số `recall` = bước phủ mặt + cổng CÓ chấm + mặt DÒ TƯƠI",
            "recall_gop/chinh_xac_gop": "mẫu số GỘP cả bước dán lại = định nghĩa trước 30-11 (để so số cũ)",
            "mat_moi": "1 = YuNet dò thật ở bước đó; 0 = dùng lại danh sách mặt của lần dò trước",
            "buoc_seq_lech": "số lần dòng KHÔNG liền kề dòng trước (vòng hiển thị bỏ một lần publish) "
                             "— KHÔNG phải bằng chứng 'dòng mang số của bước khác'",
            "buoc_seq_chua_ket_luan": "True = < 2 dòng có `buoc_seq` ⇒ chưa nói được gì",
        },
        "giay_chay": round(time.perf_counter() - t0, 1),
        "git_rev": rev,
        "git_dirty": dirty_all,
        "git_dirty_code": dirty_code,
        "git_dirty_bo_qua": mo_ta_bo_qua(),
        "lenh": " ".join(["python"] + sys.argv),
        "do_luc": datetime.now().isoformat(timespec="seconds"),
        "loadavg_1m": _loadavg_1m(),
        "cpu_count": __import__("os").cpu_count(),
        "chi_tiet": buoc,
    }
    return payload, _bang(payload)


def _bang(payload):
    t = payload["tong"]
    dong = [
        f"clip={payload['clip']}  cong_mat={payload['cong_mat']}  frames={payload['frames']}"
        f"  anh_xa={payload['anh_xa']}  bu={payload['ti_le_bu']}",
        f"bước={t['buoc_tong']}  có ô={t['buoc_co_o']}  có mặt={t['buoc_co_mat']}"
        f"  ô phủ mặt={t['buoc_phu_mat']} (đang vẽ mask={t['buoc_phu_mat_co_mask']})",
        f"cổng bật={t['cong_bat']} (dò tươi={t['cong_bat_moi']})  ẩn ĐÚNG={t['cong_bat_dung']}  ẩn OAN={t['cong_bat_oan']}"
        f"  BỎ SÓT={t['cong_bo_sot']}  chưa chấm={t['cong_chua_cham']}",
        f"recall={t['recall']}  chính xác={t['chinh_xac']}"
        f"  (n={t['recall_n']}/{t['chinh_xac_n']}; GỘP cả bước mặt dán lại: recall={t['recall_gop']}"
        f" n={t['recall_gop_n']}, chính xác={t['chinh_xac_gop']})"
        f"  · bước mặt DÁN LẠI {t['buoc_mat_dan_lai']} (ẩn oan {t['cong_bat_oan_dan_lai']}"
        f" · bỏ sót {t['cong_bo_sot_dan_lai']}) — KHÔNG dùng chấm recall, cột `mat_moi` có:"
        f" {t['mat_moi_co_cot']}"
        f"  mask bị ẩn={t['dien_tich_mask_bi_an']} px ({t['buoc_bi_an_con_mask']} bước)",
        f"nguyên liệu CSV (`mat_phu`): {t['nguyen_lieu_co']}/{t['nguyen_lieu_tong']} bước có mask"
        "  (0 = cột chưa có ⇒ mọi kết luận phải dò mặt lại, sai dần theo ngày)",
        # `buoc_seq`: số liệu trong dòng có đến từ CÙNG một lần suy luận không. Lệch = vòng hiển thị bỏ
        # một lần publish (bình thường khi vẽ chậm hơn suy luận), KHÔNG phải "dòng của bước khác".
        f"`buoc_seq`: {t.get('buoc_seq_n', 0)} dòng có cột,"
        f" lệch liền kề={t.get('buoc_seq_lech', 0)}"
        + ("  (n < 2 ⇒ CHƯA KẾT LUẬN)" if t.get("buoc_seq_chua_ket_luan", True) else "")
        + ("" if t.get("buoc_seq_co_cot") else "  (CSV này CHƯA có cột — trước 30-11)"),
    ]
    return "\n".join(dong)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Đo HIỆU QUẢ cổng MẶT (ẩn đúng / ẩn oan) — cần CSV có cột `bam_mat` (từ 28-11).")
    ap.add_argument("--clip", required=True, help="video nguồn (cũng là video để dò mặt)")
    ap.add_argument("--bbox", required=True,
                    help="ô chọn `x,y,w,h` (như UI/API) — phải nằm trên VẬT, không phải mặt")
    ap.add_argument("--frames", type=int, default=60, help="số frame xử lý")
    ap.add_argument("--image-size", type=int, default=192, help="image_size của SAM 2 (demo dùng 192)")
    ap.add_argument("--nguong-phu", type=float, default=0.5,
                    help="tỉ lệ diện tích MẶT bị ô che để coi là 'ô phủ mặt'")
    ap.add_argument("--mat-model", default=MAT_MODEL_MAC_DINH, help="file ONNX YuNet")
    ap.add_argument("--mat-score", type=float, default=0.6, help="ngưỡng điểm YuNet")
    ap.add_argument("--khong-cong-mat", dest="cong_mat", action="store_false",
                    help="chạy KHÔNG cổng (đối chứng; mặc định là CÓ cổng)")
    ap.add_argument("--out", default=None, help="file JSON artifact")
    ap.add_argument("--ghi-de", dest="ghi_de", action="store_true",
                    help="cho phép ghi đè file artifact đã tồn tại (mặc định TỪ CHỐI)")
    args = ap.parse_args(argv)

    try:
        bbox = tuple(int(float(x)) for x in args.bbox.split(","))
    except ValueError:
        print(f"[LOI] --bbox phải là `x,y,w,h`, nhận: {args.bbox!r}", file=sys.stderr)
        return 2
    if len(bbox) != 4 or bbox[2] <= 0 or bbox[3] <= 0:
        print(f"[LOI] --bbox phải là 4 số dương `x,y,w,h`, nhận: {args.bbox!r}", file=sys.stderr)
        return 2

    # Kiểm TRƯỚC khi nạp model: quên `--ghi-de` mà phải chờ cả lượt SAM 2 + YuNet mới biết bị từ chối
    # (review vòng 3, P3).
    if args.out and Path(args.out).exists() and not args.ghi_de:
        print(f"[LOI] {args.out} đã tồn tại — ghi đè artifact công bố phải nói rõ: thêm `--ghi-de`",
              file=sys.stderr)
        return 2
    payload, bang = _do(args.clip, bbox, args.frames, args.image_size, args.cong_mat,
                        args.nguong_phu, args.mat_model, args.mat_score)
    print(bang)
    t = payload["tong"]
    if t["cong_tat_do_o_chon"]:
        print("[CANH BAO] cổng TẮT DO Ô CHỌN đã phủ mặt (`chon()` -> cho_phep_bam_mat=False) ⇒ "
              "không có phán quyết nào để chấm: recall/chính xác = None là ĐÚNG, KHÔNG phải "
              "cổng bỏ sót. Chọn ô KHÔNG phủ mặt rồi chạy lại mới đo được.",
              file=sys.stderr)
    elif not payload["cong_mat"]:
        print("[CANH BAO] phiên ĐỐI CHỨNG (không cổng) ⇒ `recall`/`chính xác` = None là ĐÚNG: "
              "không có phán quyết nào để chấm", file=sys.stderr)
    elif t.get("cong_cam"):
        print("[CANH BAO] cổng MẶT **CÂM** cả phiên (thiếu/hỏng `models/face/*.onnx` ⇒ "
              "`hieu_luc = False`) ⇒ recall/chính xác = None là ĐÚNG: KHÔNG đo được gì, "
              "KHÔNG phải 'cổng bỏ sót'. Cài model mặt (xem `scripts/demo_preflight.py`) rồi chạy lại.",
              file=sys.stderr)
    elif t["buoc_phu_mat_do_duoc"] == 0:
        print("[CANH BAO] không bước nào có ô phủ mặt ⇒ **CHƯA đo được** recall (None), KHÔNG phải 0 "
              "— đổi clip/ô chọn hoặc chạy dài hơn", file=sys.stderr)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[artifact] {out}  git_rev={payload['git_rev']} dirty_code={payload['git_dirty_code']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
