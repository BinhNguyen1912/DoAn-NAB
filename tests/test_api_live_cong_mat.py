"""Cổng MẶT (28-11) phải đi hết `status.json` → adapter → `LiveStatus` → HTTP.

Cùng lớp lỗi đã gặp hai lần trong repo (21-11 với `nghi_doi_tuong`, 24-11 với `chua_xac_minh`): thêm
field vào `domain` + `schemas` + `telemetry()` mà QUÊN `routes._live_status` (hoặc quên adapter đọc
`status.json`) thì pydantic trả mặc định và UI im lặng — trong khi test allowlist (so TÊN khoá của
schema) và e2e (route giả) vẫn xanh, vì cả hai không đi qua đường thật.
"""
import json


class TestBamMatXuyenTang:
    def _status(self, tmp_path, data):
        from src.api.adapters.worker_source import WorkerFrameSource

        (tmp_path / "status.json").write_text(json.dumps(data), encoding="utf-8")
        src = WorkerFrameSource.__new__(WorkerFrameSource)
        src._out = tmp_path
        return src.telemetry()

    def test_status_json_di_qua_adapter(self, tmp_path):
        t = self._status(tmp_path, {"bam": "tracking", "bam_mat": True, "bam_mat_n": 41})
        assert (t.bam_mat, t.bam_mat_n) == (True, 41)

    def test_khoa_vang_mat_la_false_khong_sap(self, tmp_path):
        """Worker bản cũ (trước 28-11) không có khoá ⇒ `False`/`0` là ĐÚNG (không có cổng)."""
        t = self._status(tmp_path, {"bam": "tracking"})
        assert (t.bam_mat, t.bam_mat_n) == (False, 0)

    def test_di_qua_service_va_http(self, live_client, live_service, monkeypatch):
        from src.api.domain import LiveTelemetry

        from tests.conftest import FakeFrameSource

        class _TelemetrySource(FakeFrameSource):
            def telemetry(self):
                return LiveTelemetry(display_fps=19.0, mask_fps=8.0, bam="tracking",
                                     bam_mat=True, bam_mat_n=41)

        monkeypatch.setattr(live_service, "_make_source", lambda *a, **k: _TelemetrySource("0"))
        live_client.post("/api/live/start", json={"source": "0"})
        body = live_client.get("/api/live/status").json()
        assert body["bam_mat"] is True, "cờ sống ở worker nhưng chết trước khi tới HTTP"
        assert body["bam_mat_n"] == 41
        assert body["bam"] == "tracking", "cổng MẶT không đổi `bam` (vẫn có bằng chứng về vùng bám)"
        live_service.stop()
