#!/usr/bin/env python3
"""Baseline cho BỘ KIỂM "ô hệ đang vẽ có đúng là vật không" (verifier) — đo xem có học được gì.

Câu hỏi cần trả lời (không phải "làm ra sản phẩm"):
    Với nhãn người dán hiện có, một mô hình nhỏ **học được** việc phân biệt *vùng hệ vẽ đúng vật*
    với *vùng hệ bám sai* không? Nếu AUC ≈ 0,5 thì đường "verifier" này chết và phải tìm cách khác
    (đo trước, hứa sau — AGENTS §6).

Vì sao là mô hình NHỎ + split theo phiên
----------------------------------------
Máy này không có GPU (chỉ Iris Xe, `torch` bản CPU) và dataset chỉ ~3 000 ảnh 64×64. Mô hình lớn hơn
không đo được gì thêm. Split **theo phiên** (`scripts/build_verifier_dataset.py`) nên điểm val không
phải "nhớ ảnh": các frame trong một phiên gần trùng nhau.

Ba con số phải đọc cùng nhau
----------------------------
1. `val.auc`        — khả năng xếp hạng trên phiên CHƯA thấy;
2. `val.ci95`       — bootstrap theo **phiên val** (không theo frame: frame trong một phiên phụ thuộc);
3. `auc_trivial_*`  — AUC của bộ phân loại NGỐ chỉ dùng độ tương phản ảnh cắt.
   `val.auc` không vượt rõ con số đó ⇒ mô hình chỉ học "vùng trơn = sai", đúng cái mẹo `pos_gt` sinh
   ra để chặn.

`--seeds 0,1,2` (mặc định) để artifact có `mean ± std`: một lần chạy (n=1) không cho phép kết luận gì.

`±` trong artifact là **std GIỮA CÁC SEED**, không phải CI của ước lượng — đừng đọc thành khoảng tin cậy.
Và `--chia-theo phien` (ở script dựng dataset) **không** cách ly cảnh: nhiều phiên trong một ngày là
cùng phòng/cùng vật ⇒ điểm val khi đó là **cận trên**, phải dùng `--chia-theo ngay`.

    python scripts/train_verifier.py                       # 3 seed, 12 epoch
    python scripts/train_verifier.py --seeds 0 --epochs 20
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from build_verifier_dataset import nhom_cua  # noqa: E402  (một định nghĩa duy nhất)
import torch  # noqa: E402
import torch.nn as nn  # noqa: E402
from src.provenance import la_code_ban, mo_ta_bo_qua  # noqa: E402  (một định nghĩa "bẩn mã")


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=False).stdout.strip()
    except OSError:
        return ""


# ── số học: AUC + bootstrap (tự viết để không thêm phụ thuộc; sklearn KHÔNG có trong môi trường) ─────


def auc(y, diem) -> float:
    """AUC theo công thức Mann–Whitney (hoà ⇒ hạng trung bình). NaN khi thiếu một lớp."""
    y = np.asarray(y).astype(int)
    diem = np.asarray(diem, dtype=float)
    n1, n0 = int(y.sum()), int((1 - y).sum())
    if n1 == 0 or n0 == 0:
        return float("nan")
    # Điểm NaN (vd model phân kỳ) từng cho ra AUC 0,75 "trông hợp lệ" vì NaN bị xếp xuống cuối —
    # đó là báo xanh giả (review độc lập 26-11, P1).
    if not np.all(np.isfinite(diem)):
        return float("nan")
    hang = np.empty(len(diem))
    order = np.argsort(diem, kind="mergesort")
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and diem[order[j + 1]] == diem[order[i]]:
            j += 1
        hang[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    r1 = hang[y == 1].sum()
    return float((r1 - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def auc_theo_cum(y, diem, nhom, n_lan: int = 1000, seed: int = 0) -> dict:
    """AUC + CI95 bootstrap **theo nhóm** (gom cả một phiên ⇒ giữ tính phụ thuộc giữa các frame)."""
    y, diem, nhom = np.asarray(y), np.asarray(diem), np.asarray(nhom)
    goc = auc(y, diem)
    duy_nhat = np.unique(nhom)
    rng = np.random.default_rng(seed)
    gia = []
    for _ in range(n_lan):
        chon = rng.choice(duy_nhat, size=len(duy_nhat), replace=True)
        idx = np.concatenate([np.flatnonzero(nhom == g) for g in chon])
        v = auc(y[idx], diem[idx])
        if v == v:
            gia.append(v)
    ra = {"auc": round(float(goc), 4), "n": int(len(y)), "so_nhom": int(len(duy_nhat)),
          "so_lan_hop_le": len(gia)}
    # 1 nhóm ⇒ mọi resample trùng nhau ⇒ ci95 = [auc, auc] (rộng 0) bị đọc thành "rất chính xác".
    # Không đo được độ bất định thì trả None (đúng luật "0/None ≠ đã đo").
    ra["ci95"] = ([round(float(np.percentile(gia, 2.5)), 4),
                   round(float(np.percentile(gia, 97.5)), 4)]
                  if gia and len(duy_nhat) > 1 else None)
    return ra


def auc_tung_phien(y, diem, nhom) -> dict:
    """AUC **trong từng phiên** — chỉ phiên có CẢ hai lớp mới chấm được.

    Vì sao cần: AUC gộp trộn ảnh của 6 phiên dương với âm của 2 phiên ⇒ mô hình có thể chỉ học
    "nền của phiên này = âm" (rò rỉ MIỀN) mà vẫn điểm cao. Trong một phiên, âm và dương cùng nền/cùng
    vật ⇒ đây mới là con số phản ánh việc dùng thật (so sánh trong một buổi quay).
    """
    y, diem, nhom = np.asarray(y), np.asarray(diem), np.asarray(nhom)
    ra, hop_le = {}, []
    for g in sorted(set(nhom.tolist())):
        sel = nhom == g
        a = auc(y[sel], diem[sel])
        # Bootstrap TRONG một phiên ⇒ chỉ 1 nhóm ⇒ CI không có nghĩa (xem `auc_theo_cum`).
        # Vẫn ghi số mẫu âm/dương để người đọc tự thấy độ bất định; KHÔNG bịa ci95.
        ci = None
        ra[str(g)] = {"n": int(sel.sum()), "am": int((y[sel] == 0).sum()),
                      "duong": int((y[sel] == 1).sum()),
                      "auc": (round(float(a), 4) if a == a else None),
                      # Không có CI trong một phiên (1 nhóm ⇒ bootstrap vô nghĩa); độ bất định
                      # đọc qua `am`/`duong` (n âm = 19 là ít).
                      "ci95": ci}
        if a == a:
            hop_le.append(float(a))
    return {"tung_phien": ra, "so_phien_co_hai_lop": len(hop_le),
            "auc_trung_binh_phien": round(float(np.mean(hop_le)), 4) if hop_le else None,
            "auc_min_phien": round(min(hop_le), 4) if hop_le else None}


def dac_trung_ngong(path: pathlib.Path) -> float:
    """Bộ phân loại NGỐ: độ lệch chuẩn pixel (vùng trơn ⇒ thấp). Dùng để phát hiện mẹo."""
    anh = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    return float(anh.std()) if anh is not None else 0.0


# ── mô hình ─────────────────────────────────────────────────────────────────────────────────────────


class Verifier(nn.Module):
    """CNN nhỏ: 4 khối conv + global average pooling ⇒ 1 logit (đúng/sai)."""

    def __init__(self) -> None:
        super().__init__()

        def khoi(vao: int, ra: int) -> nn.Sequential:
            return nn.Sequential(nn.Conv2d(vao, ra, 3, padding=1), nn.BatchNorm2d(ra),
                                 nn.ReLU(inplace=True), nn.MaxPool2d(2))

        self.than = nn.Sequential(khoi(3, 16), khoi(16, 32), khoi(32, 64), khoi(64, 96))
        self.dau = nn.Linear(96, 1)

    def forward(self, x):
        return self.dau(self.than(x).mean(dim=(2, 3))).squeeze(1)


def nap_anh(duong: pathlib.Path) -> np.ndarray:
    anh = cv2.imread(str(duong), cv2.IMREAD_COLOR)
    if anh is None:
        return np.zeros((64, 64, 3), np.uint8)
    return cv2.resize(cv2.cvtColor(anh, cv2.COLOR_BGR2RGB), (64, 64), interpolation=cv2.INTER_AREA)


def doc_manifest(p: pathlib.Path, goc: pathlib.Path) -> list[dict]:
    """Đọc manifest. Ảnh thiếu được ĐẾM (gắn `_thieu_anh`) — bản đầu bỏ im lặng nên dataset co lại
    mà artifact không nói gì (review 26-11 vòng 2, P3)."""
    ra, thieu = [], 0
    for dong in p.read_text(encoding="utf-8").splitlines():
        if dong.strip():
            m = json.loads(dong)
            m["_anh"] = goc / m["anh"]
            if m["_anh"].is_file():
                ra.append(m)
            else:
                thieu += 1
    if ra:
        ra[0]["_so_anh_thieu"] = thieu
    return ra


def _tuong_doi(p: pathlib.Path) -> str:
    """Đường dẫn tương đối với ROOT khi nằm trong repo — artifact không lẫn hai kiểu viết cùng một file
    (`dataset.manifest` tuyệt đối vs `tham_so_hieu_luc.manifest` tương đối — review vòng 13, P3)."""
    try:
        return str(pathlib.Path(p).resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def thong_tin_dataset(duong_manifest: pathlib.Path, goc: pathlib.Path, mau: list[dict]) -> dict:
    """Dataset ĐÃ ĐỌC tự khai bằng NỘI DUNG — KHÔNG suy từ `lenh`.

    Vì sao có (ticket `.scratch/verifier/ticket-provenance-dataset-verifier.md`):
    `verifier_baseline_metrics.json` ghi `lenh = scripts/train_verifier.py` **trần**, mà mặc định của
    script đọc `data/verifier/manifest.jsonl`; đúng file đó bị một lần build KHÔNG log ghi đè
    (26-11 18:38) ⇒ **cùng `lenh`, khác dữ liệu**, và trước bản sửa này artifact không có cách nào cho
    biết nó đã train trên partition nào.

    `split_nhom` là số ĐO (tên nhóm của từng split) chứ không phải suy luận; nó phân biệt hai cách chia
    trên cùng dữ liệu — đọc `so_nhom.val` của artifact dựng dataset để biết con số của lần chạy đó.
    Dòng thiếu cột `nhom` được ghi là `<thiếu>` + đếm ở `so_dong_thieu_nhom`, KHÔNG để `str(None)` thành
    một tên nhóm giả (`"None"`) — đúng luật "None không phải giá trị đo" (review vòng 13, P2).
    `dau_van_tay_tren_dia` chỉ là giá trị đọc được trong thư mục gốc, do lần build CUỐI ghi ⇒ có thể
    KHÔNG mô tả manifest đang đọc (triệu chứng #4 của ticket); nguồn sự thật là `manifest_sha256` —
    vân tay KHÔNG hash nội dung nhãn, chỉ hash tham số build + mtime/size của CSV/clip.
    """
    duong = pathlib.Path(duong_manifest)
    ra = {
        "manifest": _tuong_doi(duong),
        "goc": _tuong_doi(pathlib.Path(goc)),
        "so_mau_doc_duoc": len(mau),
        "so_dong_manifest": None,
        "manifest_sha256": None,
        "manifest_loi": None,
        "dau_van_tay_tren_dia": None,
        "dau_van_tay_loi": None,
        "so_dong_thieu_nhom": sum(1 for m in mau if m.get("nhom") is None),
        "split_nhom": {},
    }
    # Đọc BYTES **một lần** cho sha và số dòng: manifest bị ghi đè giữa hai lần đọc thì sha sẽ mô tả
    # bản B trong khi dữ liệu train là bản A — đúng lớp lỗi mà ticket provenance đi đóng (vòng 13, P3).
    try:
        raw = duong.read_bytes()
    except OSError as e:
        ra["manifest_loi"] = f"{type(e).__name__}: {e}"
        raw = None
    if raw is not None:
        ra["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
        ra["so_dong_manifest"] = sum(1 for d in raw.decode("utf-8", "replace").splitlines() if d.strip())
    try:
        ra["dau_van_tay_tren_dia"] = (pathlib.Path(goc) / ".dau_van_tay").read_text(
            encoding="utf-8").strip() or None
    except OSError as e:
        ra["dau_van_tay_loi"] = f"{type(e).__name__}: {e}"
    # Split lấy từ DỮ LIỆU (manifest có split thứ ba thì phải hiện ra, không im lặng bỏ) — vòng 13, P2.
    for s in sorted({str(m["split"]) for m in mau}):
        ra["split_nhom"][s] = sorted({
            str(m["nhom"]) if m.get("nhom") is not None else "<thiếu>"
            for m in mau if str(m["split"]) == s})
    return ra


def _tensor(ms: list[dict]) -> tuple[torch.Tensor, torch.Tensor]:
    x = np.stack([nap_anh(m["_anh"]) for m in ms]).astype(np.float32) / 255.0
    x = (x - 0.5) / 0.5
    y = np.array([m["nhan"] for m in ms], np.float32)
    return torch.from_numpy(x).permute(0, 3, 1, 2), torch.from_numpy(y)


def chay_mot_seed(tr: list[dict], va: list[dict], args, seed: int) -> dict:
    """Huấn luyện + đánh giá MỘT seed. Trả dict số (không ghi file) để `main` gộp nhiều seed."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    xtr, ytr = _tensor(tr)
    xva, yva = _tensor(va)
    n_pos, n_neg = float((ytr == 1).sum()), float((ytr == 0).sum())
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([n_neg / max(n_pos, 1.0)]))

    model = Verifier()
    opt = torch.optim.Adam(model.parameters(), lr=args.lr)
    # `perf_counter` (đơn điệu), KHÔNG `time.time()`: xem `scripts/build_verifier_dataset.py`
    # và AGENTS §6 — `giay` là số đi vào artifact, không được đổi theo đồng hồ hệ thống.
    t0 = time.perf_counter()
    lich = []
    for ep in range(args.epochs):
        model.train()
        thu_tu = torch.randperm(len(xtr))
        tong = 0.0
        for i in range(0, len(thu_tu), args.batch):
            idx = thu_tu[i:i + args.batch]
            opt.zero_grad()
            loss = loss_fn(model(xtr[idx]), ytr[idx])
            loss.backward()
            opt.step()
            tong += loss.item() * len(idx)
        model.eval()
        with torch.no_grad():
            p = torch.sigmoid(model(xva)).numpy()
        lich.append({"epoch": ep + 1, "loss_train": round(tong / len(tr), 4),
                     "auc_val": round(auc(yva.numpy(), p), 4)})

    model.eval()
    with torch.no_grad():
        p_va = torch.sigmoid(model(xva)).numpy()
        p_tr = torch.sigmoid(model(xtr)).numpy()
        mot1 = float(torch.sigmoid(model(xva[:1])).item())
        mot2 = float(torch.sigmoid(model(xva[:1])).item())     # eval ⇒ phải giống hệt lần trước
    if abs(mot1 - mot2) > 1e-9:
        raise AssertionError(f"model.eval() không tất định: {mot1} vs {mot2} "
                             "(BatchNorm/Dropout chưa tắt?)")
    nhom = np.array([m["phien"] for m in va])
    ngong = np.array([dac_trung_ngong(m["_anh"]) for m in va])
    return {
        "seed": seed,
        "giay": round(time.perf_counter() - t0, 1),
        "val": auc_theo_cum(yva.numpy(), p_va, nhom, seed=seed),
        "train_auc": round(float(auc(ytr.numpy(), p_tr)), 4),
        "ngong": auc_theo_cum(yva.numpy(), ngong, nhom, seed=seed),
        "theo_phien": auc_tung_phien(yva.numpy(), p_va, nhom),
        "mot_anh_lap_lai": [round(mot1, 6), round(mot2, 6)],
        "lich": lich,
    }


def chay_loao(mau: list[dict], args, seeds: list[int]) -> dict:
    """Leave-one-day-out: mỗi lượt bỏ HẲN một nhóm (ngày), train trên phần còn lại, chấm trên nhóm đó.

    Vì sao cần: chia train/val theo **phiên** để 6/6 phiên val có phiên CÙNG NGÀY trong train (cùng
    phòng, cùng vật, cùng ánh sáng) ⇒ điểm val là **cận trên**. Chia theo **ngày** ngẫu nhiên thì val
    rơi vào toàn ngày không có mẫu âm (chỉ 3/9 ngày có âm) ⇒ `AUC = NaN`. Cách đo được là LOAO trên
    các ngày có đủ cả hai lớp.
    """
    def khoa(m: dict) -> str:
        """Khoá nhóm — MỘT định nghĩa duy nhất, dùng lại `nhom_cua` của script dựng dataset.

        Bản trước lấy `m["nhom"]` (do `--chia-theo` lúc DỰNG quyết định): manifest dựng bằng
        `--chia-theo phien` ⇒ `--loao` lặng lẽ chạy leave-one-SESSION-out mà artifact vẫn ghi
        `nhom_theo: "ngay"` (review 26-11 vòng 3, P1). Cũng tránh hai bản sao phép tách ngày.
        """
        return nhom_cua(m["phien"], args.nhom_theo)

    theo: dict[str, list[dict]] = {}
    for m in mau:
        theo.setdefault(khoa(m), []).append(m)
    nhom_cham = sorted(g for g, ms in theo.items()
                       if sum(1 for x in ms if x["nhan"] == 0) >= args.min_am_nhom
                       and sum(1 for x in ms if x["nhan"] == 1) >= args.min_am_nhom)
    bo_qua = {}
    for g, ms in theo.items():
        if g in nhom_cham:
            continue
        am = sum(1 for x in ms if x["nhan"] == 0)
        duong = sum(1 for x in ms if x["nhan"] == 1)
        bo_qua[g] = {"am": am, "duong": duong,
                     "ly_do": ("0 mẫu âm" if am == 0 else
                               f"âm {am} < ngưỡng {args.min_am_nhom}" if am < args.min_am_nhom else
                               f"dương {duong} < ngưỡng {args.min_am_nhom}")}
    if not nhom_cham:
        return {"nhom_cham_duoc": [], "nhom_bo_qua": bo_qua,
                "loi": "không nhóm nào đủ mẫu âm+dương để chấm LOAO"}
    ra, aucs, ngong_all, so_seed_loai = {}, [], [], 0
    for g in nhom_cham:
        va = theo[g]
        tr = [m for m in mau if khoa(m) != g]
        lan = [chay_mot_seed(tr, va, args, sd) for sd in seeds] if seeds else []
        a_tho = [c["val"]["auc"] for c in lan]
        # KHÔNG lọc NaN im lặng: NaN nghĩa là lượt đó vô nghĩa (val 1 lớp / model phân kỳ) ⇒ đếm.
        so_seed_loai += sum(1 for x in a_tho if not (x == x))
        a = [x for x in a_tho if x == x]
        ng = [c["ngong"]["auc"] for c in lan if c["ngong"]["auc"] == c["ngong"]["auc"]]
        ra[g] = {"so_mau": len(va), "am": sum(1 for x in va if x["nhan"] == 0),
                 "duong": sum(1 for x in va if x["nhan"] == 1),
                 "auc_theo_seed": [round(x, 4) for x in a],
                 "auc_trung_binh": round(float(np.mean(a)), 4) if a else None,
                 # `ci95` của 1 nhóm = None (xem `auc_theo_cum`); mang `so_nhom` ra cho minh bạch
                 "ci95": lan[0]["val"]["ci95"] if lan else None,
                 "so_nhom": lan[0]["val"]["so_nhom"] if lan else None,
                 # Mốc NGỐ phải đo TRÊN CHÍNH fold này — đặt số ngố của tập val khác cạnh fold LOAO
                 # là so chéo hai phép đo (review 26-11 vòng 3, P1).
                 "ngong_auc_theo_seed": [round(x, 4) for x in ng],
                 "ngong_auc_trung_binh": round(float(np.mean(ng)), 4) if ng else None}
        aucs.extend(a)
        ngong_all.extend(ng)
    return {"nhom_cham_duoc": nhom_cham, "nhom_bo_qua": bo_qua, "theo_ngay": ra,
            "so_seed_loai_nan": so_seed_loai,
            "ngong_auc_trung_binh": round(float(np.mean(ngong_all)), 4) if ngong_all else None,
            "auc_trung_binh_ngay": round(float(np.mean(aucs)), 4) if aucs else None,
            "la_trung_binh_cong_theo_ngay": True,
            "auc_trung_binh": round(float(np.mean(aucs)), 4) if aucs else None,
            "auc_min": round(float(np.min(aucs)), 4) if aucs else None,
            "auc_max": round(float(np.max(aucs)), 4) if aucs else None,
            "so_lan_chay": len(aucs)}


def kiem_tra_so_loao(payload: dict) -> list[str]:
    """Cổng cho nhánh `--loao`: rỗng = công bố được."""
    loi = []
    if not payload.get("nhom_cham_duoc"):
        loi.append("không nhóm nào đủ mẫu âm+dương để chấm")
    if not payload.get("so_lan_chay"):
        loi.append("không có lần chạy nào ra AUC")
    if payload.get("auc_trung_binh") is None or payload.get("auc_trung_binh") != payload.get(
            "auc_trung_binh"):
        loi.append(f"auc_trung_binh không phải số ({payload.get('auc_trung_binh')!r})")
    for g, v in (payload.get("theo_ngay") or {}).items():
        if not v.get("auc_theo_seed"):
            loi.append(f"nhóm {g} không có AUC hợp lệ")
    return loi


def kiem_tra_so(payload: dict) -> list[str]:
    """Trả danh sách lỗi khiến số **không được công bố** (rỗng = công bố được).

    Nguyên tắc của repo: "0/None ≠ đã đo" — NaN/None phải chặn, không được ghi thành số.
    """
    loi = []
    aucs = payload.get("val_auc") or []
    if not aucs:
        loi.append("không có val_auc")
    if any(a is None or a != a or not np.isfinite(a) for a in aucs):
        loi.append(f"val_auc có NaN/None {aucs} — thường do val chỉ có MỘT lớp")
    tb = payload.get("val_auc_trung_binh")
    if tb is None or tb != tb or not np.isfinite(tb):
        loi.append(f"val_auc_trung_binh không phải số ({tb!r})")
    if not payload.get("so_mau", {}).get("val_am"):
        loi.append("val không có mẫu ÂM nào ⇒ AUC vô nghĩa")
    return loi


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="data/verifier/manifest.jsonl")
    ap.add_argument("--goc", default="data/verifier", help="thư mục gốc chứa ảnh trong manifest")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--seeds", default="0,1,2", help="nhiều seed ⇒ artifact có mean ± std")
    ap.add_argument("--loao", action="store_true",
                    help="leave-one-day-out: bỏ HẲN một NGÀY khỏi train rồi chấm trên đúng ngày đó "
                         "(cách duy nhất đo được 'tổng quát sang cảnh/ngày mới' ở đây)")
    ap.add_argument("--nhom-theo", choices=("ngay", "phien"), default="ngay",
                    help="LOAO gom nhóm theo NGÀY (cách ly cảnh) hay theo từng PHIÊN")
    ap.add_argument("--min-am-nhom", type=int, default=15,
                    help="nhóm (ngày) phải có ít nhất chừng này mẫu ÂM **và** chừng này mẫu DƯƠNG "
                         "mới chấm được")
    ap.add_argument("--metrics", default=None,
                    help="file artifact; bỏ trống thì tự chọn theo chế độ (--loao ghi "
                         "data/verifier_loao_metrics.json, KHÔNG đè artifact của chế độ chia-split)")
    args = ap.parse_args()
    if args.metrics is None:
        args.metrics = ("data/verifier_loao_metrics.json" if args.loao
                        else "data/verifier_chiaphien_metrics.json")

    torch.set_num_threads(min(8, torch.get_num_threads()))
    goc = ROOT / args.goc
    mau = doc_manifest(ROOT / args.manifest, goc)
    if not mau:
        print("manifest rỗng — chạy scripts/build_verifier_dataset.py trước", file=sys.stderr)
        return 1
    seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
    # `lenh` (sys.argv) KHÔNG chứa giá trị MẶC ĐỊNH ⇒ "lenh trần" là gốc của ticket provenance 03-12.
    # `tham_so_hieu_luc` ghi giá trị ĐÃ PHÂN GIẢI, `dataset` ghi dữ liệu ĐÃ ĐỌC.
    dataset = thong_tin_dataset(ROOT / args.manifest, goc, mau)
    tham_so = {"manifest": args.manifest, "goc": args.goc, "epochs": args.epochs,
               "batch": args.batch, "lr": args.lr, "seeds": seeds,
               "nhom_theo": args.nhom_theo, "min_am_nhom": args.min_am_nhom,
               "metrics": args.metrics, "loao": args.loao}
    # `git status` trên /mnt/d mất 8,7–9,7 s (AGENTS §6) ⇒ gọi ĐÚNG MỘT lần cho cả `git_dirty` +
    # `git_dirty_code` (bản trước gọi hai lần ⇒ 2× trần chờ, và hai lần có thể ra cặp KHÔNG NHẤT QUÁN).
    porcelain = git("status", "--porcelain")
    if args.loao:
        loao = chay_loao(mau, args, seeds)
        payload = {
            "schema": 1, "che_do": "loao",
            "do_luc": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "lenh": " ".join(sys.argv),
            "git_rev": git("rev-parse", "--short", "HEAD"),
            "git_dirty": bool(porcelain),
            "git_dirty_code": la_code_ban(porcelain),
            "git_dirty_bo_qua": mo_ta_bo_qua(),
            "epochs": args.epochs, "batch": args.batch, "lr": args.lr, "seeds": seeds,
            "min_am_nhom": args.min_am_nhom, "nhom_theo": args.nhom_theo,
            "so_mau_tong": len(mau), "so_anh_thieu": mau[0].get("_so_anh_thieu", 0) if mau else 0,
            "tham_so_hieu_luc": tham_so,
            "dataset": dataset,
            **loao,
            "chiet_giai": (
                f"leave-one-{'NGÀY' if args.nhom_theo == 'ngay' else 'PHIÊN'}-out: mỗi lượt bỏ HẲN "
                f"một {'ngày' if args.nhom_theo == 'ngay' else 'phiên'} khỏi train rồi chấm trên đúng nhóm đó. "
                + ("Đây là con số dùng được cho 'ngày/cảnh mới' (3 ngày 1123/1124/1125 vẫn cùng một "
                   "phòng ⇒ còn là cận trên cho 'cảnh mới')."
                   if args.nhom_theo == "ngay" else
                   "Nhóm là PHIÊN, nên các phiên CÙNG NGÀY vẫn nằm trong train ⇒ vẫn lạc quan về cảnh; "
                   "dùng --nhom-theo ngay để cách ly cảnh.")),
        }
        # CỔNG cho LOAO (bản trước chỉ có ở nhánh chia-theo-split ⇒ "không nhóm nào chấm được"
        # vẫn ghi artifact + exit 0 = đúng lỗi P1 vòng 1 quay lại — review 26-11 vòng 3).
        loi_loao = kiem_tra_so_loao(payload)
        if loi_loao:
            print("KHÔNG CÔNG BỐ SỐ — " + "; ".join(loi_loao), file=sys.stderr)
            # `.get`: khi `chay_loao` trả dict lỗi sớm thì payload KHÔNG có `auc_trung_binh`
            # ⇒ `payload[k]` ném KeyError và thoát bằng traceback thay vì thông báo sạch.
            print(json.dumps({k: payload.get(k) for k in ("nhom_cham_duoc", "auc_trung_binh",
                                                          "so_seed_loai_nan")},
                             ensure_ascii=False, indent=1), file=sys.stderr)
            return 1

        p = ROOT / args.metrics
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=1, allow_nan=False),
                     encoding="utf-8")
        print(json.dumps({k: payload[k] for k in ("nhom_cham_duoc", "auc_trung_binh", "auc_min",
                                                  "auc_max", "so_lan_chay", "so_seed_loai_nan",
                                                  "ngong_auc_trung_binh")},
                         ensure_ascii=False, indent=1))
        for g, v in payload["theo_ngay"].items():
            print(f"  ngày {g}: {v['so_mau']} mẫu (âm {v['am']}/dương {v['duong']}) "
                  f"AUC {v['auc_theo_seed']} → {v['auc_trung_binh']}")
        print(f"→ {p}")
        return 0
    tr = [m for m in mau if m["split"] == "train"]
    va = [m for m in mau if m["split"] == "val"]
    if not tr or not va:
        print(f"thiếu split (train={len(tr)}, val={len(va)})", file=sys.stderr)
        return 1

    cac_lan = [chay_mot_seed(tr, va, args, sd) for sd in seeds]
    aucs = [c["val"]["auc"] for c in cac_lan]
    ngong = [c["ngong"]["auc"] for c in cac_lan]

    payload = {
        "schema": 1,
        "do_luc": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "lenh": " ".join(sys.argv),
        "git_rev": git("rev-parse", "--short", "HEAD"),
        "git_dirty": bool(porcelain),
        "git_dirty_code": la_code_ban(porcelain),
        "git_dirty_bo_qua": mo_ta_bo_qua(),
        "epochs": args.epochs, "batch": args.batch, "lr": args.lr, "seeds": seeds,
        "so_anh_thieu": mau[0].get("_so_anh_thieu", 0),
        "tham_so_hieu_luc": tham_so,
        "dataset": dataset,
        "bootstrap": {"n_lan": 1000, "so_lan_hop_le_seed_dau": cac_lan[0]["val"]["so_lan_hop_le"],
                      "ghi_chu": "resample không rút được phiên có ÂM bị bỏ ⇒ CI95 hơi HẸP so với thực"},
        "so_mau": {"train": len(tr), "val": len(va),
                   "val_am": sum(1 for m in va if m["nhan"] == 0),
                   "val_duong": sum(1 for m in va if m["nhan"] == 1),
                   "val_phien": len({m["phien"] for m in va})},
        "val_auc": aucs,
        "val_auc_trung_binh": round(float(np.mean(aucs)), 4),
        "val_auc_std": round(float(np.std(aucs, ddof=1)), 4) if len(aucs) > 1 else None,
        "val_auc_min": min(aucs), "val_auc_max": max(aucs),
        "ngong_auc": ngong,
        "ngong_auc_trung_binh": round(float(np.mean(ngong)), 4),
        "train_auc": [c["train_auc"] for c in cac_lan],
        "cac_lan": [{k: c[k] for k in ("seed", "val", "train_auc", "ngong", "giay")}
                    for c in cac_lan],
        # Giữ cho MỌI seed: bản đầu chỉ giữ seed 0 nên bảng per-session trong log là seed 0 trong khi
        # con số trung bình là 3 seed ⇒ trộn hai đại lượng (review 26-11, P2).
        "val_auc_theo_phien": {str(c["seed"]): c["theo_phien"] for c in cac_lan},
        "val_auc_trung_binh_phien_theo_seed": {str(c["seed"]):
                                               c["theo_phien"]["auc_trung_binh_phien"]
                                               for c in cac_lan},
        "val_am_theo_phien": {p: v["am"] for p, v in cac_lan[0]["theo_phien"]["tung_phien"].items()},
        "lich_epoch_seed_dau": cac_lan[0]["lich"],
        "diem_mot_anh_lap_lai": cac_lan[0]["mot_anh_lap_lai"],
        "giay": round(sum(c["giay"] for c in cac_lan), 1),
        "chiet_giai": (
            "`ngong_auc` = AUC của bộ phân loại NGỐ chỉ dùng độ lệch chuẩn pixel (vùng trơn ⇒ thấp); "
            "`val_auc` không vượt rõ con số này thì mô hình chỉ học 'tường trơn = sai'. "
            "`val_auc_theo_phien` là con số ĐÚNG ĐỂ ĐỌC: âm và dương cùng một phiên ⇒ không rò rỉ "
            "miền; `val_auc` gộp thì trộn nền của nhiều phiên với âm của vài phiên nên có thể cao/giả. "
            "`val_am_theo_phien` cho thấy âm dồn vào phiên nào — phiên 0 âm thì không chấm được (auc "
            "null). CI95 bootstrap theo PHIÊN val. `val_am` nhỏ ⇒ CI rộng; đọc `val_auc_std` (giữa "
            "seed) trước khi kết luận. Nhãn là phán quyết của MỘT người cho CẢ bước, không phải mask — "
            "hạn chế này phải nêu khi trích số."),
    }
    # CỔNG: không có số thì KHÔNG ghi artifact công bố. `auc` cố ý trả NaN (thiếu lớp / điểm NaN);
    # `np.mean` của NaN vẫn là NaN và `json.dumps` ghi literal `NaN` (không phải JSON chuẩn) — một lần
    # train phân kỳ vẫn ra "artifact thành công" nếu không chặn (review 26-11, P1).
    loi = kiem_tra_so(payload)
    if loi:
        print("KHÔNG CÔNG BỐ SỐ — " + "; ".join(loi), file=sys.stderr)
        print(json.dumps({k: payload[k] for k in ("so_mau", "val_auc", "val_auc_trung_binh")},
                         ensure_ascii=False, indent=1), file=sys.stderr)
        return 1

    p = ROOT / args.metrics
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")

    print(json.dumps({"so_mau": payload["so_mau"], "val_auc": aucs,
                      "trung_binh": payload["val_auc_trung_binh"],
                      "std": payload["val_auc_std"], "ngong": ngong,
                      "train_auc": payload["train_auc"], "giay": payload["giay"]},
                     ensure_ascii=False, indent=1))
    print(f"→ {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
