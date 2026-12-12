"""
Tầng HTTP — router mỏng: parse request → gọi service → ánh xạ sang DTO.

Chức năng: khai báo endpoint, validate đầu vào bằng Pydantic, chuyển JobView (miền) thành
           model response. Không chứa nghiệp vụ, không đụng đĩa, không chạy subprocess.
Input  : HTTP request.
Output : JSON theo `src/api/schemas.py`, file artifact, ảnh JPEG.
Lưu ý  : lỗi miền (JobNotFound, JobConflict, ...) do `main.register_error_handlers` ánh xạ sang
         mã HTTP — ở đây KHÔNG bắt exception của service để tránh lặp đi lặp lại try/except.
"""

import logging

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse

from src.api.domain import JobView
from src.api.schemas import (
    JobCreateResponse,
    JobListItem,
    JobStatusResponse,
    LiveSourceCandidate,
    LiveSourcesResponse,
    LiveStartRequest,
    LiveStatusResponse,
    ReidCue,
    SelectLiveRequest,
    SelectRequest,
    TrackParams,
)
from src.api.service import JobService

APP_VERSION = "0.1.0"

logger = logging.getLogger("doan.api.routes")


def _to_status_response(view: JobView, video: dict | None = None) -> JobStatusResponse:
    """Chuyển thực thể miền → DTO của hợp đồng API (một chiều, không phụ thuộc ngược)."""
    return JobStatusResponse(
        job_id=view.job.job_id,
        state=view.status.state.value,
        progress=view.status.progress,
        message=view.status.message,
        created_at=view.job.created_at,
        bbox=list(view.job.bbox) if view.job.bbox else None,
        artifacts=view.artifacts,
        summary=view.summary,
        video=video,
    )


def _to_list_item(view: JobView) -> JobListItem:
    return JobListItem(
        job_id=view.job.job_id,
        state=view.status.state.value,
        progress=view.status.progress,
        message=view.status.message,
        created_at=view.job.created_at,
    )


def build_router(service: JobService, live, sources=None) -> APIRouter:
    """Dựng router với service + live service (+ bộ dò nguồn) được tiêm vào.

    `sources` là callable trả dict `{"suggested", "candidates"}`; None = không có bộ dò (test cũ,
    hoặc môi trường không muốn dò) ⇒ endpoint trả danh sách rỗng thay vì lỗi.
    """
    router = APIRouter()

    @router.get("/health")
    def health() -> dict:
        """Kiểm tra sống/chết — frontend gọi khi mở trang."""
        return {"status": "ok", "version": APP_VERSION}

    @router.post("/api/jobs", response_model=JobCreateResponse, status_code=201)
    async def create_job(
        file: UploadFile = File(..., description="video cần xử lý (mp4/avi/mov/mkv)"),
        image_size: int | None = Form(default=None, ge=64, le=1024),
        max_frames: int | None = Form(default=None, ge=1),
        max_trajectory: int | None = Form(default=None, ge=1),
        reid: bool = Form(default=False),
        cue: ReidCue = Form(default="object"),
    ) -> JobCreateResponse:
        """Nhận video, lưu ra đĩa theo từng MB, tạo job ở trạng thái `uploaded`."""
        params = TrackParams(
            image_size=image_size,
            max_frames=max_frames,
            max_trajectory=max_trajectory,
            reid=reid,
            cue=cue,
        ).model_dump()
        try:
            job = service.create_job(
                original_name=file.filename or "video",
                stream=file.file,
                params=params,
            )
        finally:
            await file.close()
        return JobCreateResponse(job_id=job.job_id, state="uploaded")

    @router.get("/api/jobs", response_model=list[JobListItem])
    def list_jobs(limit: int | None = Query(default=None, ge=1, le=200)) -> list:
        """Danh sách job mới nhất trước (không kèm summary)."""
        return [_to_list_item(view) for view in service.listing(limit)]

    @router.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
    def get_job(job_id: str) -> JobStatusResponse:
        """Trạng thái + tiến trình + URL artifact + summary của một job."""
        view = service.status(job_id)
        # 12-12: thông tin cho THANH TUA. Đọc có bọc lỗi: video hỏng/đang ghi dở không được làm
        # hỏng cả endpoint trạng thái (UI sẽ mất cả tiến trình lẫn nút bấm vì một slider).
        try:
            video = service.video_info(job_id)
        except Exception:            # noqa: BLE001 — thà mất slider còn hơn mất cả trang
            video = None
        return _to_status_response(view, video=video)

    @router.get("/api/jobs/{job_id}/preview")
    def preview(job_id: str, index: int = Query(default=0, ge=0)) -> Response:
        """Ảnh JPEG một frame của video gốc — frontend vẽ lên canvas để chọn đối tượng.

        ⚠ Từ 12-12 ảnh được RESIZE (cạnh dài ≤ 960) để không nổ RAM với video 4K. Nhưng ô chọn mà
        người dùng vẽ được tính bằng **pixel VIDEO GỐC** (service kiểm bằng `probe_size`) ⇒ phải
        gửi kèm cỡ ảnh gốc trong header, nếu không `SelectionCanvas` lấy `naturalWidth` (= cỡ ảnh
        đã co) làm hệ toạ độ ⇒ ô lệch **4×** trên video 4K.
        """
        data = service.preview(job_id, index)
        if data is None:
            raise HTTPException(status_code=404, detail="Không đọc được frame này của video")
        headers = {}
        goc = service.video_size(job_id)
        if goc:
            # Giữ tên riêng (không dùng Content-Disposition…) để UI đọc bằng `res.headers.get`.
            headers["X-Video-Width"], headers["X-Video-Height"] = str(goc[0]), str(goc[1])
        return Response(content=data, media_type="image/jpeg", headers=headers)

    @router.get("/api/jobs/{job_id}/thumbnails")
    def thumbnails(job_id: str, count: int = Query(default=16, ge=4, le=48)) -> dict:
        """Lưới ảnh mẫu đều nhau — để người dùng THẤY frame nào có vật rồi bấm tới đó.

        Trả base64 trong JSON (không phải multipart) vì UI chỉ cần `new Image().src = data:` và
        **cần biết `index` của từng ảnh** — trả ảnh thô thì client phải tự suy frame nào ứng ô nào,
        mà sai một nấc là người dùng bấm vào ảnh A rồi chọn ô trên frame B.

        Đo trên `data/clip_be2.mp4` (444 frame): 16 ảnh = **239 ms / 645 KB**; 24 ảnh = 380 ms.
        """
        import base64

        items = service.thumbnails(job_id, count=count)
        if items is None:
            # KHÔNG trả 500: video hỏng là chuyện của người dùng, UI phải ẩn lưới và nói lý do.
            return {"items": [], "ly_do": "không đọc được video"}
        return {
            "items": [
                {"index": it["index"], "jpeg": base64.b64encode(it["jpeg"]).decode("ascii")}
                for it in items
            ]
        }

    @router.post("/api/jobs/{job_id}/select", status_code=202)
    def select_object(job_id: str, payload: SelectRequest) -> dict:
        """Nhận ô chọn đối tượng và khởi chạy pipeline ở nền."""
        box = payload.bbox
        service.select(job_id, (box.x, box.y, box.w, box.h),
                       start_frame=payload.start_frame)
        return {"job_id": job_id, "state": "queued"}

    @router.get("/api/jobs/{job_id}/artifacts/{name}")
    def get_artifact(job_id: str, name: str) -> FileResponse:
        """Tải một artifact (whitelist cứng ở tầng runner) — chống path traversal."""
        path = service.artifact_path(job_id, name)
        if path is None:
            raise HTTPException(status_code=404, detail="Không có file này")
        return FileResponse(path, filename=name)

    @router.delete("/api/jobs/{job_id}", status_code=204)
    def delete_job(job_id: str) -> Response:
        """Xoá job (từ chối khi pipeline đang chạy)."""
        service.delete(job_id)
        return Response(status_code=204)

    # ------------------------------------------------------------------ live (Phase 4a)
    def _live_status(status) -> LiveStatusResponse:
        return LiveStatusResponse(
            state=status.state.value,
            source=status.source,
            device=status.device,
            frames=status.frames,
            measured_fps=status.measured_fps,
            display_fps=status.display_fps,
            mask_fps=status.mask_fps,
            stability=status.stability,
            stability_n=status.stability_n,
            latency_ms=status.latency_ms,
            empty_runs=status.empty_runs,
            empty_frac_window=status.empty_frac_window,
            empty_window_n=status.empty_window_n,
            drift_p05=status.drift_p05,
            drift_n=status.drift_n,
            mask_age_total_ms=status.mask_age_total_ms,
            mask_age_p95=status.mask_age_p95,
            age_n=status.age_n,
            cau_hinh_lech=list(status.cau_hinh_lech) if status.cau_hinh_lech is not None else None,
            image_size_hieu_luc=status.image_size_hieu_luc,
            suc_khoe=status.suc_khoe,
            suc_khoe_cau=status.suc_khoe_cau,
            bam=status.bam,
            bam_ly_do=status.bam_ly_do,
            bam_no_evidence_n=status.bam_no_evidence_n,
            # 21-11 + 24-11 (review P0 24-11): hai cờ này CÓ trong `schemas` nhưng KHÔNG được map
            # ở đây ⇒ pydantic trả mặc định (`False`) và web không bao giờ thấy cờ, trong khi
            # `set(body)` của test allowlist vẫn xanh vì nó chỉ so TÊN khoá của schema.
            # Đúng bẫy "trường số liệu mới chết trong adapter" — lần này chết ở `routes`.
            nghi_doi_tuong=status.nghi_doi_tuong,
            nghi_doi_tuong_n=status.nghi_doi_tuong_n,
            chua_xac_minh=status.chua_xac_minh,
            chua_xac_minh_n=status.chua_xac_minh_n,
            # 28-11: cổng MẶT — cùng lý do như hai cờ trên: thiếu map ở ĐÂY thì pydantic trả mặc
            # định và web không bao giờ thấy cổng đã ẩn mask, dù `status.json` có.
            bam_mat=status.bam_mat,
            bam_mat_n=status.bam_mat_n,
            # 28-11 (review độc lập, P2): cùng lý do như hai cờ trên — thiếu map ở ĐÂY thì pydantic
            # trả mặc định và web/HTTP không bao giờ thấy "cổng bị tắt do ô chọn phủ mặt".
            cong_mat_tat_do_o_chon=status.cong_mat_tat_do_o_chon,
            cong_mat_ms=status.cong_mat_ms,
            message=status.message,
        )

    @router.get("/api/live/sources", response_model=LiveSourcesResponse,
                responses={200: {"headers": {"Cache-Control": {"schema": {"type": "string"}}}}})
    def live_sources(response: Response) -> LiveSourcesResponse:
        """Nguồn frame backend dò được, kèm nguồn GỢI Ý — UI tự điền để không phải dán URL.

        Dò có thể mở webcam/chờ HTTP ⇒ adapter `SourceProbe` tự cache (`CACHE_TTL_S`), và hàm này
        là `def` đồng bộ nên FastAPI chạy nó trong threadpool (không chặn event loop).
        """
        response.headers["Cache-Control"] = "no-store"    # kết quả dò là trạng thái SỐNG
        # Dựng DTO nằm TRONG try: một dict ứng viên thiếu khoá cũng không được biến thành 500.
        try:
            data = sources() if callable(sources) else {}
            candidates = []
            for raw in data.get("candidates", []):
                try:
                    candidates.append(LiveSourceCandidate(**raw))
                except Exception:         # noqa: BLE001 — bỏ ứng viên hỏng, giữ phần còn lại
                    logger.warning("bỏ ứng viên nguồn không hợp lệ: %r", raw, exc_info=True)
            return LiveSourcesResponse(
                suggested=data.get("suggested", ""),
                suggested_kind=data.get("suggested_kind", ""),
                checked_at=data.get("checked_at", ""),
                budget_ms=int(data.get("budget_ms", 0) or 0),
                candidates=candidates,
            )
        except Exception:                 # noqa: BLE001 — dò nguồn là TIỆN ÍCH, không được làm 500
            logger.warning("dò nguồn frame thất bại", exc_info=True)
            return LiveSourcesResponse()

    @router.post("/api/live/start", response_model=LiveStatusResponse)
    def start_live(payload: LiveStartRequest) -> LiveStatusResponse:
        """Mở nguồn frame và bắt đầu phát (nguồn lỗi → 400 qua lỗi miền SourceUnavailable)."""
        bbox = None
        if payload.bbox is not None:
            bbox = (payload.bbox.x, payload.bbox.y, payload.bbox.w, payload.bbox.h)
        pts = [(p.x, p.y) for p in payload.points] if payload.points else None
        lbls = [p.label for p in payload.points] if payload.points else None
        return _live_status(
            live.start(payload.source, mode=payload.mode, bbox=bbox,
                       points=pts, labels=lbls,
                       image_size=payload.image_size, vos_every=payload.vos_every,
                       mask_smoothing=payload.mask_smoothing)
        )

    @router.post("/api/live/stop", response_model=LiveStatusResponse)
    def stop_live() -> LiveStatusResponse:
        """Dừng phát và đóng nguồn (giải phóng webcam)."""
        return _live_status(live.stop())

    @router.post("/api/live/select", response_model=LiveStatusResponse)
    def select_live_target(payload: SelectLiveRequest) -> LiveStatusResponse:
        """Chọn hoặc chọn lại đối tượng cho phiên live đang chạy (kèm điểm âm/dương tuỳ chọn)."""
        bbox = (payload.bbox.x, payload.bbox.y, payload.bbox.w, payload.bbox.h)
        pts = [(p.x, p.y) for p in payload.points] if payload.points else None
        lbls = [p.label for p in payload.points] if payload.points else None
        return _live_status(live.select(bbox, points=pts, labels=lbls))

    @router.post("/api/live/confirm", response_model=LiveStatusResponse)
    def confirm_live_bbox() -> LiveStatusResponse:
        """Xác nhận "vẫn đúng đối tượng" ⇒ worker xoá trạng thái nghi đổi đối tượng và vẽ lại mask.

        Dùng khi `bam == "nghi_doi_tuong"` (worker đang vẽ ô NÉT ĐỨT vì nghi bám sang vật khác) mà người dùng
        thấy vẫn đúng. Không có lệnh này thì chỉ còn cách chọn lại ô.
        """
        return _live_status(live.confirm())

    @router.get("/api/live/status", response_model=LiveStatusResponse)
    def live_status() -> LiveStatusResponse:
        """Trạng thái + số frame + FPS thực đo của phiên live."""
        return _live_status(live.status())

    @router.get("/api/live/frame")
    def live_frame() -> Response:
        """Một frame JPEG mới nhất (dùng để chụp ảnh/chọn đối tượng trên live)."""
        data = live.latest_jpeg()
        if data is None:
            # Đang nạp nguồn thì "hãy bật phát trước" là câu SAI ngữ cảnh (đã bật rồi) — ticket 16.
            if live.status().state.value == "loading":
                raise HTTPException(status_code=404,
                                    detail="Đang mở phiên live — chưa có frame")
            raise HTTPException(status_code=404, detail="Chưa có frame nào — hãy bật phát trước")
        return Response(content=data, media_type="image/jpeg")

    @router.get("/api/live/stream")
    def live_stream() -> StreamingResponse:
        """Luồng MJPEG (multipart/x-mixed-replace) — hiện trực tiếp bằng <img src>."""
        status = live.status()
        if status.state.value != "running":
            # Phân biệt "phiên lỗi" với "chưa bật": trước đây cả hai cùng một câu ⇒ khi watchdog báo
            # worker chết, client chỉ thấy "Chưa có phiên live nào đang chạy" (review 09-11, P3).
            if status.state.value == "error":
                raise HTTPException(
                    status_code=409,
                    detail=f"Phiên live đã dừng vì lỗi: {status.message or 'không rõ nguyên nhân'}",
                )
            if status.state.value == "loading":
                # Đang nạp nguồn (worker `track` 20–240 s): KHÔNG phải lỗi — câu này không được
                # đọc thành "phiên đã chết" (ticket 16).
                raise HTTPException(status_code=409,
                                    detail=f"Đang mở phiên live — chưa có frame: {status.message or ''}".strip())
            raise HTTPException(status_code=409, detail="Chưa có phiên live nào đang chạy")
        return StreamingResponse(
            live.frames(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store"},
        )

    return router
