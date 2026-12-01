"""Test cho đường dựng dataset verifier + số học AUC (`scripts/build_verifier_dataset.py`,
`scripts/train_verifier.py`).

Vì sao có test riêng: dataset này là **đầu vào của một thử nghiệm có thể dẫn tới việc sửa pipeline**.
Ba loại lỗi phải bị chặn bằng máy, vì mắt không thấy:
  1. tách train/val theo FRAME ⇒ điểm val đẹp giả (frame trong một phiên gần trùng nhau);
  2. nhãn "dòng đầu thắng" thay vì "dòng cuối thắng" ⇒ lấy nhãn cũ của bước đã sửa;
  3. bịa ô của hệ khi CSV cũ (trước 21-11) không có `bbox_w/bbox_h`.
"""
from __future__ import annotations

import importlib.util
import hashlib
import json
import pathlib
import sys
import time

import numpy as np
import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent


def _nap(ten: str, duong: pathlib.Path):
    spec = importlib.util.spec_from_file_location(ten, duong)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[ten] = mod
    spec.loader.exec_module(mod)
    return mod


build = _nap("build_verifier_dataset", REPO / "scripts" / "build_verifier_dataset.py")
train = _nap("train_verifier", REPO / "scripts" / "train_verifier.py")


class TestAuc:
    def test_tach_hoan_hao_bang_1(self):
        assert train.auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == 1.0

    def test_dao_nguoc_bang_0(self):
        assert train.auc([0, 0, 1, 1], [0.9, 0.8, 0.2, 0.1]) == 0.0

    def test_hoa_hoan_toan_bang_0_5(self):
        """Mọi điểm bằng nhau ⇒ AUC = 0,5 (hạng trung bình). Bẫy: `argsort` không xử lý hoà sẽ ra 1,0."""
        assert train.auc([0, 1, 0, 1], [0.5] * 4) == 0.5

    def test_diem_nan_tra_nan(self):
        """Model phân kỳ ⇒ điểm NaN. Bản cũ xếp NaN xuống cuối và trả AUC 0,75 'trông hợp lệ'."""
        v = train.auc([0, 1, 0, 1], [0.1, float("nan"), 0.3, 0.9])
        assert v != v, "NaN trong điểm phải ra NaN, không được ra số"

    def test_bootstrap_theo_NHOM_rong_hon_theo_dong(self):
        """Bootstrap theo DÒNG cho CI hẹp giả khi các frame trong một phiên phụ thuộc nhau.

        Đây là tính chất mà docstring/log của script bán — phải có test, nếu không ai đổi sang
        resample từng dòng thì cả bộ test vẫn xanh (review độc lập 26-11).
        """
        rng = np.random.default_rng(0)
        # 4 "phiên", mỗi phiên 20 frame: trong phiên điểm gần như trùng nhau (tương quan cao)
        diem, y, nhom = [], [], []
        for g, nen in enumerate([0.1, 0.1, 0.9, 0.9]):
            for k in range(20):
                nhom.append(f"p{g}")
                y.append(1 if (g % 2 == 0) else 0)      # phiên 0,2 dương; 1,3 âm
                diem.append(nen + rng.normal(0, 0.005))
        theo_nhom = train.auc_theo_cum(y, diem, nhom, n_lan=300, seed=0)
        theo_dong = train.auc_theo_cum(y, diem, list(range(len(y))), n_lan=300, seed=0)
        rong = lambda d: d["ci95"][1] - d["ci95"][0]     # noqa: E731
        assert rong(theo_nhom) > rong(theo_dong), (
            f"CI theo nhóm phải RỘNG hơn theo dòng: {theo_nhom['ci95']} vs {theo_dong['ci95']}")

    def test_mot_lop_tra_nan(self):
        """Thiếu lớp âm ⇒ NaN, KHÔNG được trả 0,5 rồi bị đọc thành 'model đạt 50 %'."""
        v = train.auc([1, 1, 1], [0.1, 0.5, 0.9])
        assert v != v

    def test_ci_chua_diem_va_tat_dinh(self):
        y = np.array([0, 1] * 20)
        diem = np.linspace(0, 1, 40)
        nhom = np.array([f"p{i % 4}" for i in range(40)])
        a = train.auc_theo_cum(y, diem, nhom, n_lan=50, seed=7)
        b = train.auc_theo_cum(y, diem, nhom, n_lan=50, seed=7)
        assert a == b, "cùng seed phải ra cùng số (artifact tái lập được)"
        assert a["ci95"][0] <= a["auc"] <= a["ci95"][1]

    def test_auc_tung_phien_bo_qua_phien_thieu_lop(self):
        """AUC gộp trộn nền nhiều phiên với âm của vài phiên (rò rỉ MIỀN) ⇒ phải có số theo phiên.

        Phiên chỉ có dương không chấm được ⇒ `auc=None` và KHÔNG được tính vào trung bình.
        """
        y = np.array([0, 0, 1, 1, 1, 1])
        diem = np.array([0.1, 0.2, 0.8, 0.9, 0.3, 0.4])
        nhom = np.array(["a", "a", "a", "a", "b", "b"])
        kq = train.auc_tung_phien(y, diem, nhom)
        assert kq["tung_phien"]["a"]["auc"] == 1.0
        assert kq["tung_phien"]["b"]["auc"] is None and kq["tung_phien"]["b"]["am"] == 0
        assert kq["tung_phien"]["b"]["n"] == 2
        assert kq["so_phien_co_hai_lop"] == 1
        assert kq["auc_trung_binh_phien"] == 1.0, "phiên thiếu lớp không được kéo trung bình"

    def test_auc_tung_phien_phoi_bay_so_phien_cham_duoc(self):
        """`so_phien_co_hai_lop` phải lộ ra chuyện "chỉ 2 phiên chấm được" — nếu không, người đọc
        tưởng `auc_trung_binh_phien` là trung bình trên 6 phiên val (thực tế 4 phiên không có âm).
        """
        y = np.array([0, 1, 1, 1, 1, 1])
        nhom = np.array(["a", "a", "b", "b", "c", "c"])   # chỉ phiên 'a' có âm
        diem = np.array([0.2, 0.9, 0.9, 0.95, 0.9, 0.8])
        kq = train.auc_tung_phien(y, diem, nhom)
        assert kq["so_phien_co_hai_lop"] == 1, "phải đếm đúng số phiên CHẤM ĐƯỢC"
        assert kq["auc_trung_binh_phien"] == kq["tung_phien"]["a"]["auc"]
        assert kq["tung_phien"]["b"]["auc"] is None and kq["tung_phien"]["c"]["auc"] is None
        # gộp vẫn ra 1,0 (mọi dương đều trên âm duy nhất) — đúng cái làm người đọc tưởng "hoàn hảo"
        # trong khi chỉ chấm được MỘT phiên. Đây là lý do artifact phải in cả hai con số.
        assert train.auc(y, diem) == 1.0

    def test_cong_chan_so_khong_cong_bo_duoc(self):
        """`kiem_tra_so` phải CHẶN: NaN, val không có âm, None — nếu không, artifact ghi `NaN`."""
        ok = {"val_auc": [0.8, 0.7], "val_auc_trung_binh": 0.75, "so_mau": {"val_am": 57}}
        assert train.kiem_tra_so(ok) == []

        assert train.kiem_tra_so({"val_auc": [float("nan")], "val_auc_trung_binh": 0.5,
                                  "so_mau": {"val_am": 5}}), "NaN phải bị chặn"
        assert train.kiem_tra_so({"val_auc": [0.8], "val_auc_trung_binh": 0.8,
                                  "so_mau": {"val_am": 0}}), "val 0 âm ⇒ AUC vô nghĩa, phải chặn"
        assert train.kiem_tra_so({"val_auc": [], "val_auc_trung_binh": None,
                                  "so_mau": {"val_am": 5}}), "thiếu số phải bị chặn"
        assert train.kiem_tra_so({"val_auc": [0.8], "val_auc_trung_binh": float("nan"),
                                  "so_mau": {"val_am": 3}}), "TB NaN phải bị chặn"

    def test_model_eval_tat_dinh(self):
        """Phải là test HÀNH VI: `train()` mode cho kết quả khác (BatchNorm), `eval()` cho lặp lại.

        Bản đầu chỉ grep chuỗi trong source ⇒ luôn xanh (review 26-11 vòng 2, P3).
        """
        import torch as th
        m = train.Verifier()
        x = th.randn(8, 3, 32, 32)
        m.train()
        with th.no_grad():
            a = m(x).numpy()
        m.eval()
        with th.no_grad():
            b, c = m(x).numpy(), m(x).numpy()
        assert np.array_equal(b, c), "eval() phải tất định"
        assert not np.allclose(a, b, atol=1e-6), \
            "train() != eval() nghĩa là BatchNorm CÓ tác dụng — nếu bằng nhau thì test này vô nghĩa"

    def test_chay_mot_seed_raise_khi_khong_tat_dinh(self, monkeypatch):
        """Nếu `eval()` lệch giữa hai lần chấm thì `chay_mot_seed` phải RAISE, không ghi số."""
        goi = {"n": 0}

        class LuaDao(train.Verifier):
            def forward(self, x):
                goi["n"] += 1
                # lệch 1e-3 mỗi lần gọi ⇒ hai lần chấm "cùng" ảnh KHÔNG giống nhau
                return super().forward(x) + goi["n"] * 1e-3

        monkeypatch.setattr(train, "Verifier", LuaDao)
        # Cùng lý do như `TestGiayDoBangDongHoDonDieu`: `torch.optim.Adam.__init__` kéo lazy import
        # `torch._dynamo` = 10 s, mà test này không kiểm optimizer (review vòng 11, P3: nó là test
        # chậm nhất cả file — 22,6 s — chỉ vì chi phí import đó).
        class _OptGia:
            def __init__(self, *a, **k):
                pass

            def zero_grad(self, *a, **k):
                pass

            def step(self, *a, **k):
                pass

        monkeypatch.setattr(train.torch.optim, "Adam", _OptGia)

        class A:
            epochs, batch, lr = 1, 4, 1e-3
        tr = [{"_anh": pathlib.Path("x"), "nhan": 1, "phien": "p"}]
        with pytest.raises(AssertionError):
            train.chay_mot_seed(tr * 4, tr * 2, A, 0)

    def test_ci95_none_khi_chi_mot_nhom(self):
        """1 nhóm ⇒ mọi resample trùng nhau ⇒ ci95 = [auc, auc] (rộng 0) đọc thành "rất chính xác".

        Đây là dạng "0/None ≠ đã đo": không đo được độ bất định thì phải trả None (review vòng 3, P1).
        """
        kq = train.auc_theo_cum([0, 1, 0, 1], [0.1, 0.9, 0.2, 0.8], ["mot"] * 4, n_lan=50, seed=0)
        assert kq["ci95"] is None, kq["ci95"]
        assert kq["so_nhom"] == 1
        nhieu = train.auc_theo_cum([0, 1, 0, 1], [0.1, 0.9, 0.2, 0.8], ["a", "a", "b", "b"],
                                   n_lan=50, seed=0)
        assert nhieu["ci95"] is not None and nhieu["so_nhom"] == 2

    def test_loao_bo_han_nhom_va_gom_theo_ngay(self, monkeypatch):
        """`--loao --nhom-theo ngay` phải bỏ HẲN nhóm (ngày) khỏi train và gom theo tiền tố ngày.

        Bản trước lấy `m["nhom"]` do lúc DỰNG quyết định ⇒ manifest dựng `--chia-theo phien` thì
        `--loao` lặng lẽ chạy theo PHIÊN mà artifact vẫn ghi `nhom_theo: "ngay"` (review vòng 3, P1).
        """
        import types
        mau = ([{"phien": "demoip_1124-110536", "nhom": "demoip_1124-110536", "nhan": 0}] * 20
               + [{"phien": "demoip_1124-110536", "nhom": "demoip_1124-110536", "nhan": 1}] * 20
               + [{"phien": "demoip_1124-141352", "nhom": "demoip_1124-141352", "nhan": 0}] * 20
               + [{"phien": "demoip_1124-141352", "nhom": "demoip_1124-141352", "nhan": 1}] * 20
               + [{"phien": "fast_1029-193552", "nhom": "fast_1029-193552", "nhan": 1}] * 40)
        da_goi = []

        def gia(tr, va, a, sd):
            da_goi.append((sd, {x["phien"] for x in va}, {x["phien"] for x in tr}))
            return {"val": {"auc": 0.8, "ci95": None, "so_nhom": 1}, "ngong": {"auc": 0.5},
                    "seed": sd, "giay": 0.0, "train_auc": 0.9, "theo_phien": {}, "lich": []}

        monkeypatch.setattr(train, "chay_mot_seed", gia)
        args = types.SimpleNamespace(nhom_theo="ngay", min_am_nhom=15, seeds="0,1")
        kq = train.chay_loao(mau, args, [0, 1])
        # `nhom` trong manifest là TÊN PHIÊN (dựng bằng --chia-theo phien) ⇒ phải gom lại thành NGÀY
        assert set(kq["nhom_cham_duoc"]) == {"1124"}, kq["nhom_cham_duoc"]
        for _sd, ten_va, ten_tr in da_goi:
            assert ten_va == {"demoip_1124-110536", "demoip_1124-141352"}
            assert not (ten_va & ten_tr), "nhóm được chấm KHÔNG được có mặt trong train"

    def test_cong_loao_chan_khi_khong_co_so(self):
        """`--loao` từng KHÔNG đi qua cổng ⇒ "không nhóm nào chấm được" vẫn ghi artifact + exit 0."""
        assert train.kiem_tra_so_loao({"nhom_cham_duoc": [], "so_lan_chay": 0,
                                       "auc_trung_binh": None}), "rỗng phải bị chặn"
        assert train.kiem_tra_so_loao({"nhom_cham_duoc": ["1124"], "so_lan_chay": 3,
                                       "auc_trung_binh": float("nan")}), "NaN phải bị chặn"
        assert train.kiem_tra_so_loao({"nhom_cham_duoc": ["1124"], "so_lan_chay": 3,
                                       "auc_trung_binh": 0.6, "theo_ngay": {"1124": {}}})
        ok = {"nhom_cham_duoc": ["1124"], "so_lan_chay": 3, "auc_trung_binh": 0.6,
              "theo_ngay": {"1124": {"auc_theo_seed": [0.6]}}}
        assert train.kiem_tra_so_loao(ok) == []

    def test_ngong_dung_do_lech_chuan(self, tmp_path):
        tron = tmp_path / "tron.jpg"
        import cv2
        cv2.imwrite(str(tron), np.full((32, 32, 3), 128, np.uint8))       # phẳng ⇒ std = 0
        co = tmp_path / "co.jpg"
        rng = np.random.default_rng(0)
        cv2.imwrite(str(co), rng.integers(0, 255, (32, 32, 3), dtype=np.uint8))
        assert train.dac_trung_ngong(tron) < 1.0
        assert train.dac_trung_ngong(co) > 20.0


class TestHoTro:
    def test_noi_o_kep_va_tra_rong_khi_suy_bien(self):
        assert build.noi_o([10, 10, 20, 20], 100, 100, 0.0) == (10, 10, 20, 20)
        x1, y1, x2, y2 = build.noi_o([0, 0, 100, 100], 100, 100, 0.5)
        assert (x1, y1, x2, y2) == (0, 0, 100, 100), "nới ra ngoài khung phải KẸP, không tràn"
        # ô 1px: nội dung không đủ để phóng lên 64×64 ⇒ bỏ (đếm vào `bo_qua['<loại>-ô-rỗng']`)
        assert build.noi_o([5, 5, 6, 6], 100, 100, 0.0) == (0, 0, 0, 0)
        assert build.noi_o([-50, -50, -49, -49], 100, 100, 0.0) == (0, 0, 0, 0), "ô ngoài khung ⇒ bỏ"

    def test_nhan_dong_CUOI_thang(self):
        """Nhãn append-only: dòng CUỐI là nhãn hiệu lực (khớp `--tong-hop`), không phải dòng đầu."""
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False,
                                         encoding="utf-8") as f:
            for nhan in ("dung", "sai", "dung"):
                f.write(json.dumps({"buoc": 7, "nhan": nhan}) + "\n")
            f.write(json.dumps({"buoc": 8, "nhan": "mat_dau"}) + "\n")
            f.write("{dòng hỏng\n")
            ten = f.name
        d = build.doc_nhan_hieu_luc(pathlib.Path(ten))
        assert d[7]["nhan"] == "dung" and d[8]["nhan"] == "mat_dau"
        pathlib.Path(ten).unlink()

    def test_o_he_dang_ve(self):
        assert build.o_he_dang_ve({"bbox": [10, 20, 110, 220]}) == [10, 20, 110, 220]
        # CSV sinh TRƯỚC 21-11 không có bbox_w/bbox_h ⇒ `doc_phien` trả bbox None ⇒ phải là None
        assert build.o_he_dang_ve({"bbox": None}) is None
        assert build.o_he_dang_ve({}) is None
        assert build.o_he_dang_ve({"bbox": [10, 10, 10, 10]}) is None, "ô suy biến không dùng được"
        assert build.o_he_dang_ve({"bbox": [float('nan'), 0, 5, 5]}) is None

    def test_tach_theo_phien_tat_dinh(self):
        a = [build.tach(f"phien{i}", 0.25) for i in range(40)]
        b = [build.tach(f"phien{i}", 0.25) for i in range(40)]
        assert a == b, "chạy lại phải ra cùng split (không phụ thuộc thứ tự/ngày)"
        assert set(a) == {"train", "val"}
        assert build.tach("phien0", 0.0) == "train"
        assert build.tach("phien0", 1.0) == "val"


# ── end-to-end trên fixture tổng hợp ───────────────────────────────────────────────────────────────


def _video(p: pathlib.Path, n: int = 20, fps: float = 10.0):
    import cv2
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), fps, (64, 48))
    for k in range(n):
        khung = np.zeros((48, 64, 3), np.uint8)
        khung[10:40, 10:50] = (k * 12 % 255, 90, 140)      # vùng "vật" để crop có nội dung
        w.write(khung)
    w.release()
    assert p.is_file() and p.stat().st_size > 0


def _csv(p: pathlib.Path, n: int = 20, co_o: bool = True):
    cot = "frame_idx,latency_ms,center_x,center_y"
    if co_o:
        cot += ",bbox_w,bbox_h"
    dong = [cot + ",mask_area"]
    for k in range(n):
        d = f"{k},100,30,25"
        if co_o:
            d += ",20,25"
        dong.append(d + ",500")
    p.write_text("\n".join(dong) + "\n", encoding="utf-8")


@pytest.fixture()
def fixture(tmp_path, monkeypatch):
    """2 phiên: `moi` (CSV có ô) và `cu` (CSV không có ô, như dữ liệu trước 21-11)."""
    import src.worker as W
    from tools import label_ui as L

    data = tmp_path / "data"
    nhan = data / "nhan"
    nhan.mkdir(parents=True)
    for ten, co_o in (("moi_phien", True), ("cu_phien", False)):
        _video(data / f"{ten}.mp4")
        _csv(data / f"{ten}_metrics.csv", co_o=co_o)
    (nhan / "moi_phien.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"buoc": 0, "nhan": "dung"},
        {"buoc": 1, "nhan": "sai", "bbox_dung": [10, 10, 50, 40]},
        {"buoc": 2, "nhan": "sai"},
        {"buoc": 3, "nhan": "khong_co_vat"},
        {"buoc": 4, "nhan": "dung"},          # dòng sau sửa lại thành 'sai' ⇒ chỉ tính 'sai'
        {"buoc": 4, "nhan": "sai"},
    ]) + "\n", encoding="utf-8")
    (nhan / "cu_phien.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"buoc": 0, "nhan": "dung"},
        {"buoc": 1, "nhan": "sai", "bbox_dung": [12, 12, 48, 38]},
    ]) + "\n", encoding="utf-8")

    monkeypatch.setattr(build, "DATA", data)
    monkeypatch.setattr(build, "NHAN", nhan)
    monkeypatch.setattr(L, "DATA_DIR", data)
    monkeypatch.setattr(L, "THU_MUC_NHAN", nhan)
    monkeypatch.setattr(L, "_CAP", {})
    monkeypatch.setattr(W, "transcode_for_web", lambda *a, **k: None)
    return tmp_path, data, nhan


class TestDungDataset:
    def test_sinh_mau_dung_loai(self, fixture):
        tmp_path, _, _ = fixture
        kq = build.dung_dataset(tmp_path / "out", 0.25, 0.15)
        # moi_phien: buoc0 dung⇒pos_sys; buoc1 sai⇒neg_sys + pos_gt; buoc2 sai⇒neg_sys;
        #            buoc4 (sửa 'dung'→'sai') ⇒ neg_sys
        # cu_phien:  KHÔNG có ô của hệ (CSV trước 21-11) ⇒ CHỈ pos_gt, không được bịa ô
        assert kq["theo_loai"] == {"pos_sys": 1, "neg_sys": 3, "pos_gt": 2}, kq["theo_loai"]
        assert kq["theo_nhan"] == {1: 3, 0: 3}, kq["theo_nhan"]   # khoá là SỐ (nhãn 0/1)
        assert kq["bo_qua"].get("khong_co_vat") == 1
        assert kq["cat_loi"] == 0

    def test_anh_cat_ton_tai_va_dung_co(self, fixture):
        import cv2
        tmp_path, _, _ = fixture
        kq = build.dung_dataset(tmp_path / "out", 0.25, 0.15)
        assert kq["so_mau"] == 6
        for d in (tmp_path / "out").rglob("*.jpg"):
            assert cv2.imread(str(d)).shape == (64, 64, 3)

    def test_mot_phien_khong_nam_o_ca_hai_split(self, fixture):
        tmp_path, _, _ = fixture
        kq = build.dung_dataset(tmp_path / "out", 0.5, 0.15)
        man = [json.loads(x) for x in
               (tmp_path / "out" / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if x]
        assert man, "manifest không được rỗng"
        theo: dict[str, set] = {}
        for m in man:
            theo.setdefault(m["phien"], set()).add(m["split"])
        assert all(len(v) == 1 for v in theo.values()), f"rò rỉ split: {theo}"
        assert sum(kq["theo_split"].values()) == kq["so_mau"]

    def test_nhan_dong_cuoi_duoc_dung(self, fixture):
        """Bước 4 khai 'dung' rồi 'sai' ⇒ phải sinh `neg_sys`, không phải `pos_sys`."""
        tmp_path, _, _ = fixture
        build.dung_dataset(tmp_path / "out", 0.25, 0.15)
        man = [json.loads(x) for x in
               (tmp_path / "out" / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if x]
        b4 = [m for m in man if m["phien"] == "moi_phien" and m["buoc"] == 4]
        assert [m["loai"] for m in b4] == ["neg_sys"], b4
        assert b4[0]["nhan"] == 0

    def test_dem_ly_do_bi_bo(self, fixture):
        """Không đếm thì không ai audit được "vì sao chỉ có 414 âm" (review 26-11).

        `cu_phien` (CSV cũ) có 1 bước `dung` + 1 bước `sai` mà CSV KHÔNG có ô của hệ ⇒ phải lộ ra.
        """
        tmp_path, _, _ = fixture
        kq = build.dung_dataset(tmp_path / "out", 0.25, 0.15)
        assert kq["bo_qua"].get("dung-khong-co-o-he") == 1, kq["bo_qua"]
        assert kq["bo_qua"].get("sai-khong-co-o-he") == 1, kq["bo_qua"]

    def test_phien_khong_ra_mau_nao_duoc_bao(self, fixture):
        tmp_path, data, nhan = fixture
        (nhan / "trong.jsonl").write_text(
            json.dumps({"buoc": 0, "nhan": "khong_co_vat"}) + "\n", encoding="utf-8")
        import shutil
        shutil.copy(data / "moi_phien.mp4", data / "trong.mp4")
        shutil.copy(data / "moi_phien_metrics.csv", data / "trong_metrics.csv")
        kq = build.dung_dataset(tmp_path / "out", 0.25, 0.15)
        assert "trong" in kq["phien_0_mau"], kq["phien_0_mau"]

    def test_doi_margin_phai_cat_lai_anh(self, fixture):
        """Cache ảnh khoá `{loai}_b{buoc}` ⇒ đổi `--margin` mà không xoá cache là
        **ảnh cũ + artifact ghi tham số mới** (review 26-11, P2)."""
        tmp_path, _, _ = fixture
        kq1 = build.dung_dataset(tmp_path / "out", 0.25, 0.0)
        assert kq1["da_xoa_cache_cu"] is False
        goc = [p.stat().st_size for p in sorted((tmp_path / "out").rglob("*.jpg"))]
        kq2 = build.dung_dataset(tmp_path / "out", 0.25, 0.5)
        assert kq2["da_xoa_cache_cu"] is True, "vân tay đổi ⇒ phải xoá cache cũ"
        moi = [p.stat().st_size for p in sorted((tmp_path / "out").rglob("*.jpg"))]
        assert moi and moi != goc, "margin đổi ⇒ ảnh phải được cắt LẠI (nội dung khác)"
        assert kq2["dau_van_tay"] != kq1["dau_van_tay"]

    def test_phien_co_hai_nguoi_dan_duoc_bao(self, fixture):
        """Gộp nhãn 'dòng cuối thắng' bỏ người dán ⇒ phải LỘ ra khi một phiên có >1 người."""
        tmp_path, data, nhan = fixture
        # Hai BƯỚC có nhãn hiệu lực của HAI người khác nhau (dòng cuối mỗi bước thắng)
        rows = [{"buoc": 0, "nhan": "dung", "nguoi_gan": "binh"},
                {"buoc": 2, "nhan": "sai", "nguoi_gan": "nguoi_thu_hai"}]
        (nhan / "moi_phien.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        kq = build.dung_dataset(tmp_path / "out", 0.25, 0.15)
        assert sorted(kq["phien_nhieu_nguoi_dan"].get("moi_phien", [])) == ["binh", "nguoi_thu_hai"], \
            kq["phien_nhieu_nguoi_dan"]

    def test_nhom_cua_theo_ngay(self):
        assert build.nhom_cua("demoip_1124-141352", "ngay") == "1124"
        assert build.nhom_cua("fast_1029-193552", "ngay") == "1029"
        assert build.nhom_cua("camtest", "ngay") == "camtest"      # không có ngày ⇒ giữ nguyên
        assert build.nhom_cua("demoip_1124-141352", "phien") == "demoip_1124-141352"

    def test_vân_tay_gom_cach_chia_va_ti_le(self, fixture):
        """Đổi `--ti-le-val`/`--chia-theo` mà vân tay không đổi thì ảnh một phiên nằm ở CẢ HAI
        thư mục split ⇒ audit sai (review 26-11 vòng 2, P2)."""
        tmp_path, _, _ = fixture
        kq1 = build.dung_dataset(tmp_path / "out", 0.25, 0.15, "phien")
        kq2 = build.dung_dataset(tmp_path / "out", 0.5, 0.15, "phien")
        kq3 = build.dung_dataset(tmp_path / "out", 0.25, 0.15, "ngay")
        assert kq2["da_xoa_cache_cu"] is True and kq2["dau_van_tay"] != kq1["dau_van_tay"]
        assert kq3["dau_van_tay"] != kq1["dau_van_tay"]

    def test_anh_crop_ung_dung_frame(self, fixture):
        """Fixture đổi MÀU theo số frame ⇒ phải kiểm được crop có đúng frame của bước.

        Đây là test duy nhất bắt được lỗi "seek trả keyframe gần nhất" (review 26-11 vòng 2, P2).
        """
        import cv2
        tmp_path, data, nhan = fixture
        build.dung_dataset(tmp_path / "out", 0.25, 0.0, "phien")
        man = [json.loads(x) for x in
               (tmp_path / "out" / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if x]
        for m in man[:4]:
            anh = cv2.imread(str(tmp_path / "out" / m["anh"]))
            # `_video` tô khung bằng k*12 % 255 ⇒ kênh B (cv2) ~ frame_idx*12
            kenh_b = int(anh[:, :, 0].mean())
            ky_vong = (m["frame_idx"] * 12) % 255
            assert abs(kenh_b - ky_vong) <= 12, \
                f"ảnh không ứng frame {m['frame_idx']}: B={kenh_b} kỳ vọng {ky_vong}"

    def test_phien_thieu_video_bi_bao_khong_im_lang(self, fixture):
        """Thiếu nguồn ⇒ phải nêu tên phiên, KHÔNG được lặng lẽ ra dataset nhỏ hơn."""
        tmp_path, data, _ = fixture
        (data / "moi_phien.mp4").unlink()
        kq = build.dung_dataset(tmp_path / "out", 0.25, 0.15)
        assert any("moi_phien" in x for x in kq["phien_thieu_video"]), kq["phien_thieu_video"]


class TestArtifact:
    def test_artifact_co_provenance(self, fixture, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["build_verifier_dataset.py", "--out",
                                          str(tmp_path / "out"),
                                          "--metrics", str(tmp_path / "m.json")])
        assert build.main() == 0
        d = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
        for k in ("do_luc", "lenh", "git_rev", "git_dirty", "git_dirty_code", "chiet_giai"):
            assert k in d, f"artifact thiếu `{k}` (AGENTS §6)"
        assert d["so_mau"] == 6


class TestDinhNghiaBanMa:
    """`git_dirty_code` phải theo `src.provenance.la_code_ban` (`BO_QUA = data/ + .scratch/`).

    Bối cảnh thật (03-12): cùng một cây, `scripts/measure_watchdog.py` ghi `git_dirty_code = false`
    (dùng helper) còn hai script verifier ghi `true` (tự loại `data/` bằng pathspec, nên `.scratch/`
    bị tính là code bẩn) — đúng bẫy "provenance tự làm mờ chính nó" ở AGENTS §6. Và mỗi script gọi
    `git status` HAI lần (8,7–9,7 s mỗi lần trên /mnt/d) cho một cặp giá trị.
    """

    def test_build_bo_qua_scratch_va_chi_goi_status_mot_lan(self, fixture, tmp_path, monkeypatch):
        dem = {"status": 0}

        def _git(*a, **k):
            if a and a[0] == "rev-parse":
                return "deadbee"
            dem["status"] += 1
            return "?? .scratch/probe.py\n?? data/tmp/x.json"

        monkeypatch.setattr(build, "git", _git)
        art = tmp_path / "m.json"
        monkeypatch.setattr(sys, "argv", ["build_verifier_dataset.py", "--out",
                                          str(tmp_path / "out"), "--metrics", str(art)])
        assert build.main() == 0
        d = json.loads(art.read_text(encoding="utf-8"))
        assert dem["status"] == 1, f"`git status` phải gọi ĐÚNG 1 lần (đã gọi {dem['status']})"
        assert d["git_dirty"] is True
        assert d["git_dirty_code"] is False, \
            "`.scratch/` bẩn KHÔNG phải code bẩn (BO_QUA của src.provenance)"
        assert d["git_dirty_bo_qua"] == ["data", ".scratch"]

    def test_build_git_dirty_code_True_khi_code_ban(self, fixture, tmp_path, monkeypatch):
        """Chiều NGƯỢC LẠI cũng phải khoá: chỉ kiểm `false` thì đột biến `git_dirty_code = False`
        (hằng số) sống sót — review vòng 13, P2."""
        monkeypatch.setattr(build, "git", lambda *a, **k: (
            "deadbee" if a and a[0] == "rev-parse" else " M run\n?? .scratch/x.py"))
        art = tmp_path / "m.json"
        monkeypatch.setattr(sys, "argv", ["build_verifier_dataset.py", "--out",
                                          str(tmp_path / "out"), "--metrics", str(art)])
        assert build.main() == 0
        d = json.loads(art.read_text(encoding="utf-8"))
        assert d["git_dirty"] is True and d["git_dirty_code"] is True

    @pytest.mark.parametrize("chia,chu", [("ngay", "THEO NGÀY"), ("phien", "THEO PHIÊN")])
    def test_build_ghi_sha_manifest_va_chiet_giai_dung_cach_chia(self, fixture, tmp_path,
                                                                monkeypatch, chia, chu):
        """`chiet_giai` từng nói 'THEO PHIÊN' ngay trong artifact chia NGÀY (chuỗi tĩnh) — vòng 13, P2."""
        monkeypatch.setattr(build, "git", lambda *a, **k: (
            "deadbee" if a and a[0] == "rev-parse" else ""))
        art = tmp_path / f"m_{chia}.json"
        out = tmp_path / f"out_{chia}"
        monkeypatch.setattr(sys, "argv", ["build_verifier_dataset.py", "--out", str(out),
                                          "--metrics", str(art), "--chia-theo", chia])
        assert build.main() == 0
        d = json.loads(art.read_text(encoding="utf-8"))
        assert chu in d["chiet_giai"]
        assert d["manifest_sha256"] == hashlib.sha256(
            (out / "manifest.jsonl").read_bytes()).hexdigest(), \
            "artifact phải khai sha256 của manifest nó vừa ghi (vân tay KHÔNG hash nội dung nhãn)"
        assert "so_anh_dung_lai" in d, "`giay` thấp bất thường phải giải thích được bằng số ảnh tái dùng"


class TestGiayDoBangDongHoDonDieu:
    """`"giay"` của artifact verifier phải đo bằng `perf_counter()` (đơn điệu), KHÔNG `time.time()`.

    Nợ đã ghi ở AGENTS §6 (sửa 03-12): cả hai script ghi `"giay": time.time() - t0` ⇒ đồng hồ hệ
    thống nhảy (NTP sync, đổi giờ mùa, VM suspend) làm một lần chạy 1 phút ra **hàng giờ**, mà đó
    là số đi vào `data/verifier_*_metrics.json`.

    Test dùng đồng hồ GIẢ: `time()` VÀ `monotonic()` đều nhảy 1 h mỗi lần đọc, chỉ `perf_counter()`
    là thật. Vì thế nó là test **HÀNH VI**: đổi lại `time.time()` (hoặc sang `monotonic()`) là
    `giay` ra ≥ 3600 s và test đỏ — grep chuỗi trong source thì không bắt được đột biến `monotonic`.
    """

    class _DongHoNhay:
        """Đồng hồ giả + ĐẾM lời gọi; `perf_counter` là ĐỒNG HỒ SENTINEL (nhảy 0,25 s mỗi lần đọc).

        Vì sao phải đếm (review vòng 10, P1): assert một chiều `giay < 60` chỉ bắt ca "đồng hồ nhảy
        LÊN". Đột biến NỬA VỜI — chỉ đổi `t0 = time.time()` mà giữ `giay = perf_counter() - t0` — cho
        `giay` **ÂM** (hai đồng hồ khác gốc) nên vẫn `< 60` và test XANH.

        Vì sao phải là SENTINEL chứ không phải `perf_counter` thật (review vòng 11, P3): ca "2 lời gọi
        đúng + ghi `giay` từ nguồn khác" (vd hard-code `0.0`) vẫn lọt nếu chỉ kiểm khoảng. Sentinel
        cho `giay` một giá trị ĐÚNG BẰNG hiệu hai lần đọc (0,25 s ⇒ `0,2` sau `round(..., 1)`) nên
        kiểm được **nguồn của con số**, không chỉ khoảng.
        """

        BUOC = 0.25

        def __init__(self):
            self._goc = 1_000_000.0
            self.so_lan_perf = 0
            self.so_lan_time = 0
            self.so_lan_monotonic = 0

        def _nhay(self):
            self._goc += 3600.0
            return self._goc

        def time(self):
            self.so_lan_time += 1
            return self._nhay()

        def monotonic(self):
            self.so_lan_monotonic += 1
            return self._nhay()

        def perf_counter(self):
            self.so_lan_perf += 1
            return 1_000_000.0 + self.BUOC * self.so_lan_perf

        def strftime(self, *a, **k):
            return time.strftime(*a, **k)

    def test_dataset_giay_don_dieu(self, fixture, monkeypatch):
        tmp_path, _data, _nhan = fixture
        dh = self._DongHoNhay()
        monkeypatch.setattr(build, "time", dh)
        # `git status` trên /mnt/d mất 8,7–9,7 s (AGENTS §6) — không liên quan phép đo này.
        monkeypatch.setattr(build, "git", lambda *a, **k: "")
        art = tmp_path / "art.json"
        monkeypatch.setattr(sys, "argv", ["build_verifier_dataset.py",
                                          "--out", str(tmp_path / "v"), "--metrics", str(art)])
        assert build.main() == 0
        giay = json.loads(art.read_text(encoding="utf-8"))["giay"]
        # Sentinel: hiệu hai lần đọc = 0,25 s ⇒ `giay` PHẢI là 0,2 (sau `round(..., 1)`). Kiểm ĐÚNG
        # NGUỒN của con số, không chỉ khoảng: hard-code `"giay": 0.0` cũng bị bắt.
        assert giay == pytest.approx(0.2, abs=0.05), \
            f"giay={giay} ⇒ `giay` phải là HIỆU hai lần đọc `perf_counter` (ÂM = trộn hai đồng hồ khác gốc)"
        assert dh.so_lan_perf == 2, f"phải đúng 2 lần đọc `perf_counter` (được {dh.so_lan_perf})"
        assert dh.so_lan_time == 0, "`main()` không được đọc `time.time()`"
        assert dh.so_lan_monotonic == 0, "`main()` không được đọc `monotonic()`"

    def test_train_giay_don_dieu(self, monkeypatch):
        dh = self._DongHoNhay()
        monkeypatch.setattr(train, "time", dh)
        # Bootstrap AUC (1000 lần × từng nhóm) tốn ~20 s mà KHÔNG liên quan phép đo thời lượng này;
        # stub để test còn chạy nổi trong làn nhanh (review vòng 10, P3: nó từng là test chậm nhất).
        monkeypatch.setattr(train, "auc_theo_cum",
                            lambda *a, **k: {"auc": 0.5, "n": 1, "so_nhom": 1,
                                             "so_lan_hop_le": 1, "ci95": [0.5, 0.5]})
        monkeypatch.setattr(train, "auc_tung_phien", lambda *a, **k: {})
        # `torch.optim.Adam.__init__` kéo theo lazy import `torch._dynamo` = **10 s** đo trên máy này
        # (cProfile 03-12), và không test nào khác trong repo trả chi phí đó. Thay optimizer bằng stub:
        # đường huấn luyện vẫn chạy đủ, chỉ bỏ phần import — test này khoá ĐỒNG HỒ, không khoá optimizer.
        class _OptGia:
            def __init__(self, *a, **k):
                pass

            def zero_grad(self, *a, **k):
                pass

            def step(self, *a, **k):
                pass

        monkeypatch.setattr(train.torch.optim, "Adam", _OptGia)

        class A:
            epochs, batch, lr = 1, 4, 1e-3

        tr = [{"_anh": pathlib.Path("x"), "nhan": 1, "phien": "p"}]
        kq = train.chay_mot_seed(tr * 4, tr * 2, A, 0)
        assert kq["giay"] == pytest.approx(0.2, abs=0.05), \
            f"giay={kq['giay']} ⇒ phải là HIỆU hai lần đọc `perf_counter` (ÂM = trộn hai đồng hồ khác gốc)"
        assert dh.so_lan_perf == 2, f"phải đúng 2 lần đọc `perf_counter` (được {dh.so_lan_perf})"
        assert dh.so_lan_time == 0, "`chay_mot_seed` không được đọc `time.time()`"
        assert dh.so_lan_monotonic == 0, "`chay_mot_seed` không được đọc `monotonic()`"


def _anh_nhieu(duong: pathlib.Path, seed: int) -> None:
    """Ảnh 64×64 CÓ texture: bộ phân loại ngố dùng độ lệch chuẩn pixel ⇒ ảnh trơn cho std = 0."""
    rng = np.random.default_rng(seed)
    build.cv2.imwrite(str(duong), rng.integers(0, 255, (64, 64, 3), dtype=np.uint8))


class TestDatasetTuKhai:
    """Artifact phải tự khai DỮ LIỆU ĐÃ ĐỌC (sha256 manifest + nhóm từng split), không chỉ `lenh`.

    Bối cảnh thật (`.scratch/verifier/ticket-provenance-dataset-verifier.md`):
    `data/verifier_baseline_metrics.json` có `lenh` **trần** `scripts/train_verifier.py`, mà mặc định
    của script đọc `data/verifier/manifest.jsonl`; một lần build KHÔNG log (26-11 18:38) ghi đè đúng
    file đó bằng bản chia NGÀY ⇒ **cùng `lenh`, khác dữ liệu**, và trước bản sửa này artifact không có
    cách nào cho biết nó đã train trên partition nào.
    """

    @staticmethod
    def _man(p: pathlib.Path, dong: list[dict]) -> pathlib.Path:
        p.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in dong),
                     encoding="utf-8")
        return p

    def test_split_nhom_phan_biet_chia_theo_ngay_va_chia_theo_phien(self, tmp_path):
        """Cùng 6 dòng mẫu, khác ĐÚNG cột `nhom` — hai cách chia phải ra `split_nhom` khác nhau."""
        goc = tmp_path / "ds"
        goc.mkdir()
        phien = ["demoip_1104-080000", "demoip_1104-090000",
                 "demoip_1105-080000", "demoip_1105-090000"]
        co_ban = [{"phien": p, "nhan": i % 2, "split": "train", "anh": f"{i}.jpg"}
                  for i, p in enumerate(phien)]
        # (a) chia theo NGÀY: val = cả ngày 1105 (2 phiên)
        theo_ngay = [dict(m, nhom=m["phien"][7:11],
                          split="val" if m["phien"].startswith("demoip_1105") else "train")
                     for m in co_ban]
        # (b) chia theo PHIÊN: val = đúng 1 phiên
        mot_phien = [dict(m, nhom=m["phien"],
                          split="val" if m["phien"] == "demoip_1105-080000" else "train")
                     for m in co_ban]
        m_ngay = self._man(tmp_path / "ngay.jsonl", theo_ngay)
        m_phien = self._man(tmp_path / "phien.jsonl", mot_phien)

        d_ngay = train.thong_tin_dataset(m_ngay, goc, theo_ngay)
        d_phien = train.thong_tin_dataset(m_phien, goc, mot_phien)

        assert d_ngay["split_nhom"]["val"] == ["1105"]
        assert d_phien["split_nhom"]["val"] == ["demoip_1105-080000"]
        assert d_ngay["split_nhom"]["train"] == ["1104"]
        # sha là của ĐÚNG file đã đọc (hai file khác nội dung ⇒ khác sha)
        assert d_ngay["manifest_sha256"] == hashlib.sha256(m_ngay.read_bytes()).hexdigest()
        assert d_phien["manifest_sha256"] == hashlib.sha256(m_phien.read_bytes()).hexdigest()
        assert d_ngay["manifest_sha256"] != d_phien["manifest_sha256"]
        assert d_ngay["so_mau_doc_duoc"] == 4
        # Hai số KHÁC nhau: số dòng manifest vs số mẫu dùng được (`doc_manifest` lọc ảnh thiếu) — gộp
        # chúng thành một tên là bẫy "dataset co lại mà artifact không nói" (review vòng 13, P3).
        assert d_ngay["so_dong_manifest"] == 4

    def test_dong_thieu_nhom_khong_thanh_ten_nhom_gia(self, tmp_path):
        """`str(None)` từng sinh ra nhóm tên `"None"` — None KHÔNG được là một giá trị đo."""
        goc = tmp_path / "ds"
        goc.mkdir()
        mau = [{"phien": "p1", "nhan": 0, "split": "train", "anh": "0.jpg"},
               {"phien": "p1", "nhan": 1, "split": "val", "anh": "1.jpg", "nhom": "1105"}]
        man = self._man(tmp_path / "m.jsonl", mau)
        d = train.thong_tin_dataset(man, goc, mau)
        assert d["split_nhom"]["train"] == ["<thiếu>"]
        assert d["split_nhom"]["val"] == ["1105"]
        assert d["so_dong_thieu_nhom"] == 1

    def test_split_thu_ba_hien_ra_khong_bi_nuot(self, tmp_path):
        """Manifest có split thứ ba thì artifact phải khai nó, không im lặng báo 'chỉ 2 split'."""
        goc = tmp_path / "ds"
        goc.mkdir()
        mau = [{"phien": "p1", "nhan": 0, "split": "train", "anh": "0.jpg", "nhom": "1104"},
               {"phien": "p2", "nhan": 1, "split": "val", "anh": "1.jpg", "nhom": "1105"},
               {"phien": "p3", "nhan": 1, "split": "test", "anh": "2.jpg", "nhom": "1200"}]
        d = train.thong_tin_dataset(self._man(tmp_path / "m.jsonl", mau), goc, mau)
        assert set(d["split_nhom"]) == {"train", "val", "test"}
        assert d["split_nhom"]["test"] == ["1200"]

    def test_doc_loi_thi_ghi_ly_do_khong_chi_None(self, tmp_path):
        """`except OSError: pass` trần gộp 'file bị xoá' với 'đọc lỗi quyền' ⇒ phải ghi lý do."""
        d = train.thong_tin_dataset(tmp_path, tmp_path, [])   # đường dẫn là THƯ MỤC
        assert d["manifest_sha256"] is None
        assert d["manifest_loi"] and "IsADirectory" in d["manifest_loi"]

    def test_manifest_bien_mat_thi_sha_la_None_khong_bia(self, tmp_path):
        d = train.thong_tin_dataset(tmp_path / "khong_ton_tai.jsonl", tmp_path, [])
        assert d["manifest_sha256"] is None
        assert d["dau_van_tay_tren_dia"] is None
        assert d["split_nhom"] == {}, "không có mẫu ⇒ KHÔNG được bịa ra split nào"

    def test_dau_van_tay_chi_la_trang_thai_TREN_DIA(self, tmp_path):
        """`dau_van_tay_tren_dia` đọc từ `goc` — nó KHÔNG được dùng để suy partition (nguồn: sha256)."""
        (tmp_path / ".dau_van_tay").write_text("abc123\n", encoding="utf-8")
        d = train.thong_tin_dataset(tmp_path / "m.jsonl", tmp_path, [])
        assert d["dau_van_tay_tren_dia"] == "abc123"

    @pytest.mark.parametrize("porcelain,mong_doi", [
        ("?? .scratch/probe.py\n?? data/tmp/x.json", False),        # scratch/data KHÔNG phải code bẩn
        (" M scripts/train_verifier.py\n?? .scratch/x.py", True),   # code bẩn THẬT ⇒ phải True
    ])
    def test_artifact_train_tu_khai_dataset_va_tham_so_hieu_luc(self, tmp_path, monkeypatch,
                                                               porcelain, mong_doi):
        """Chạy `main()` thật trên manifest tự viết ⇒ artifact phải mang sha + nhóm + tham số ĐÃ PHÂN GIẢI."""
        goc = tmp_path / "ds"
        goc.mkdir()
        for i in range(4):
            _anh_nhieu(goc / f"{i}.jpg", i)
        dong = [{"phien": "p1", "nhan": 0, "split": "train", "anh": "0.jpg", "nhom": "1104"},
                {"phien": "p1", "nhan": 1, "split": "train", "anh": "1.jpg", "nhom": "1104"},
                {"phien": "p2", "nhan": 0, "split": "val", "anh": "2.jpg", "nhom": "1105"},
                {"phien": "p2", "nhan": 1, "split": "val", "anh": "3.jpg", "nhom": "1105"}]
        man = self._man(tmp_path / "manifest.jsonl", dong)
        art = tmp_path / "art.json"

        # `git status` trên /mnt/d mất 8,7–9,7 s (AGENTS §6); bootstrap 1000 lần không liên quan test này;
        # `torch.optim.Adam` kéo lazy import `torch._dynamo` ~10 s ⇒ stub cả ba (như test đồng hồ).
        # `git status` giả trả DỮ LIỆU bẩn CHỈ ở `.scratch/` + `data/` để kiểm định nghĩa "bẩn mã".
        dem_status = {"n": 0}

        def _git(*a, **k):
            if a and a[0] == "rev-parse":
                return "deadbee"
            dem_status["n"] += 1
            return porcelain

        monkeypatch.setattr(train, "git", _git)
        monkeypatch.setattr(train, "auc_theo_cum",
                            lambda *a, **k: {"auc": 0.5, "n": 2, "so_nhom": 1,
                                             "so_lan_hop_le": 1, "ci95": [0.5, 0.5]})
        monkeypatch.setattr(train, "auc_tung_phien",
                            lambda y, p, nhom: {"auc_trung_binh_phien": 0.5, "tung_phien": {}})

        class _OptGia:
            def __init__(self, *a, **k):
                pass

            def zero_grad(self, *a, **k):
                pass

            def step(self, *a, **k):
                pass

        monkeypatch.setattr(train.torch.optim, "Adam", _OptGia)
        monkeypatch.setattr(sys, "argv", ["train_verifier.py", "--manifest", str(man),
                                          "--goc", str(goc), "--seeds", "0", "--epochs", "1",
                                          "--metrics", str(art)])
        assert train.main() == 0
        d = json.loads(art.read_text(encoding="utf-8"))

        assert d["so_mau"] == {"train": 2, "val": 2, "val_am": 1, "val_duong": 1, "val_phien": 1}
        ds = d["dataset"]
        assert ds["manifest_sha256"] == hashlib.sha256(man.read_bytes()).hexdigest(), \
            "artifact phải khai sha256 của ĐÚNG manifest đã đọc"
        assert pathlib.Path(ds["manifest"]).resolve() == man.resolve()
        assert ds["split_nhom"] == {"train": ["1104"], "val": ["1105"]}
        assert ds["so_dong_manifest"] == 4 and ds["so_mau_doc_duoc"] == 4
        ts = d["tham_so_hieu_luc"]
        assert ts["manifest"] == str(man) and ts["epochs"] == 1 and ts["seeds"] == [0]
        assert ts["metrics"] == str(art)
        assert ts["nhom_theo"] == "ngay", "giá trị MẶC ĐỊNH cũng phải được ghi (lenh trần không có nó)"
        assert ts["loao"] is False
        # Cùng định nghĩa "bẩn mã" với `src.provenance.la_code_ban`, và chỉ MỘT lần gọi `git status`.
        assert dem_status["n"] == 1, f"`git status` phải gọi ĐÚNG 1 lần (đã gọi {dem_status['n']})"
        assert d["git_dirty"] is True and d["git_dirty_code"] is mong_doi
        assert d["git_dirty_bo_qua"] == ["data", ".scratch"]

    def test_nhanh_loao_cung_tu_khai_dataset(self, tmp_path, monkeypatch):
        """Nhánh `--loao` phải mang `dataset` + `tham_so_hieu_luc` như nhánh chia-split (vòng 13, P2)."""
        goc = tmp_path / "ds"
        goc.mkdir()
        for i in range(4):
            _anh_nhieu(goc / f"{i}.jpg", i)
        dong = [{"phien": "p1", "nhan": 0, "split": "train", "anh": "0.jpg", "nhom": "1104"},
                {"phien": "p1", "nhan": 1, "split": "train", "anh": "1.jpg", "nhom": "1104"},
                {"phien": "p2", "nhan": 0, "split": "train", "anh": "2.jpg", "nhom": "1105"},
                {"phien": "p2", "nhan": 1, "split": "train", "anh": "3.jpg", "nhom": "1105"}]
        man = self._man(tmp_path / "manifest.jsonl", dong)
        art = tmp_path / "loao.json"
        monkeypatch.setattr(train, "git",
                            lambda *a, **k: "deadbee" if a and a[0] == "rev-parse" else "")
        monkeypatch.setattr(train, "auc_theo_cum",
                            lambda *a, **k: {"auc": 0.5, "n": 2, "so_nhom": 1,
                                             "so_lan_hop_le": 1, "ci95": [0.5, 0.5]})
        monkeypatch.setattr(train, "auc_tung_phien",
                            lambda y, p, nhom: {"auc_trung_binh_phien": 0.5, "tung_phien": {}})

        class _OptGia:
            def __init__(self, *a, **k):
                pass

            def zero_grad(self, *a, **k):
                pass

            def step(self, *a, **k):
                pass

        monkeypatch.setattr(train.torch.optim, "Adam", _OptGia)
        monkeypatch.setattr(sys, "argv", ["train_verifier.py", "--manifest", str(man),
                                          "--goc", str(goc), "--seeds", "0", "--epochs", "1",
                                          "--min-am-nhom", "1", "--loao", "--metrics", str(art)])
        assert train.main() == 0
        d = json.loads(art.read_text(encoding="utf-8"))
        assert d["che_do"] == "loao"
        assert d["dataset"]["manifest_sha256"] == hashlib.sha256(man.read_bytes()).hexdigest()
        ts = d["tham_so_hieu_luc"]
        assert ts["loao"] is True and ts["nhom_theo"] == "ngay" and ts["min_am_nhom"] == 1
