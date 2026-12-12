/**
 * LivePanel — phát trực tiếp nguồn frame và (tuỳ chọn) BÁM ĐỐI TƯỢNG bằng model.
 *
 * Chức năng: tự dò nguồn (webcam/relay/video demo) rồi điền sẵn; bật/dừng phiên live; chế độ
 *            "raw" phát khung hình gốc, chế độ "track" chạy worker model ở tiến trình riêng rồi
 *            phát frame đã vẽ mask + ô bao + quỹ đạo.
 * Input  : nguồn (0 | rtsp:// | http://snapshot | đường dẫn video) + ô chọn đối tượng.
 * Output : JSX; side-effect chỉ là gọi api.ts và interval tự clear khi unmount.
 * Lưu ý  : muốn bám đối tượng phải có ô chọn → luồng là: bật "raw" → đóng băng 1 frame →
 *          kéo chuột trên canvas → **kéo xong là bám NGAY** (từ 27-11: bỏ nút "Bám đối tượng", ô vừa
 *          chốt tự gọi `mode=track`). Điểm dương/âm vẫn đặt được TRƯỚC khi kéo (click không cần ô).
 *          <img> MJPEG phải đổi `key` mỗi phiên, nếu không trình duyệt giữ kết nối cũ.
 *          Nguồn tự dò KHÔNG được ghi đè thứ người dùng đã gõ (`touchedRef`) — dò xong muộn mà
 *          đè lên ô nhập thì người dùng mất chữ vừa dán.
 */

import { useEffect, useRef, useState } from 'react'
import {
  getLiveSources,
  getLiveStatus,
  LIVE_FRAME_URL,
  LIVE_STREAM_URL,
  confirmLive,
  startLive,
  stopLive,
  type BBox,
  type LiveSources,
  type LiveStatus,
} from '../api'
import {
  deviceLine,
  driftLine,
  maskAgeIsStale,
  configMismatchIsAlert,
  configMismatchLine,
  maskAgeLine,
  maskRhythmLine,
  sucKhoeIsAlert,
  sucKhoeLine,
  shownFps,
  sourceCheckLine,
  stallLine,
  bamLine,
  bamMatLine,
  congMatTatLine,
  chuaXacMinhLine,
} from '../live'
import { SelectionCanvas } from './SelectionCanvas'
import { removeLastPoint, type PromptPoint } from '../selection'

const POLL_MS = 1000
const KIND_LABEL: Record<string, string> = {
  camera: 'webcam',
  relay: 'relay',
  file: 'video',
}

export function LivePanel(): JSX.Element {
  const [source, setSource] = useState('0')
  const [sources, setSources] = useState<LiveSources | null>(null)
  const [mode, setMode] = useState<'raw' | 'track'>('raw')
  const [status, setStatus] = useState<LiveStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [sessionKey, setSessionKey] = useState(0)
  const [picking, setPicking] = useState(false)
  const [frozenFrame, setFrozenFrame] = useState<string | null>(null)
  const [box, setBox] = useState<BBox | null>(null)
  // Điểm prompt dương/âm: ca vật be trơn bám sang cửa/tường be cùng tông (21-11) không chữa được
  // bằng ngưỡng cos hay đổi model (AGENTS §6) — chỉ chữa được bằng cách chỉ thẳng vùng SAI.
  const [points, setPoints] = useState<PromptPoint[]>([])
  const timerRef = useRef<number | null>(null)
  // Chặn 2 lần gọi `/api/live/start` cho CÙNG một cú kéo: `finish` của canvas chạy từ cả `mouseup`
  // và `mouseleave` (27-11: ô chốt là bắt đầu bám ngay nên gọi trùng = 409 `LiveBusy` + banner lỗi).
  const startingRef = useRef(false)
  // Người dùng đã động vào ô nguồn chưa: có rồi thì kết quả dò (về sau) không được đè lên.
  const touchedRef = useRef(false)
  // Theo dõi `frames` để biết ảnh có ĐỨNG không (relay giữ frame cuối ⇒ state vẫn `running`).
  const lastFramesRef = useRef<{ frames: number; at: number }>({ frames: -1, at: 0 })
  const [stalledSeconds, setStalledSeconds] = useState(0)
  // Đồng hồ phía client cho lúc NẠP MODEL (20–60 s trên CPU): không có nó thì màn hình chỉ có một
  // dòng chữ tiếng Anh "loading" đúng lúc người xem tưởng treo.
  const [loadingSeconds, setLoadingSeconds] = useState(0)

  const stopPolling = (): void => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current)
      timerRef.current = null
    }
  }

  useEffect(() => stopPolling, []) // dọn interval khi unmount

  // Tự dò nguồn khi mở trang: WSL không thấy webcam nên người dùng phải dán URL relay mỗi lần —
  // backend dò hộ (webcam → relay → video demo) rồi UI điền sẵn. Lỗi dò KHÔNG được làm hỏng UI.
  const detectSources = (): void => {
    void getLiveSources()
      .then((found) => {
        setSources(found)
        if (!touchedRef.current && found.suggested) setSource(found.suggested)
      })
      .catch(() => undefined)
  }

  useEffect(() => {
    detectSources()
    // F5 giữa phiên: backend vẫn đang stream ⇒ phải lấy trạng thái thật, nếu không UI nói
    // "Chưa phát" trong khi ảnh vẫn chạy (đúng lớp lỗi "báo sai trạng thái" ở AGENTS §6).
    void getLiveStatus()
      .then((current) => {
        setStatus(current)
        if (current.state === 'running' || current.state === 'loading') beginPolling()
      })
      .catch(() => undefined)
  }, [])

  const poll = async (): Promise<void> => {
    try {
      const next = await getLiveStatus()
      setStatus(next)
      setError(null)                 // đọc được trạng thái = lỗi mạng thoáng qua đã hết
      if (next.state === 'stopped' || next.state === 'error') stopPolling()
      // `frames` chỉ tăng khi NỘI DUNG frame đổi ⇒ đứng yên = ảnh không mới (không phải "nguồn chết").
      const theoDoi = lastFramesRef.current
      if (next.state !== 'running') {
        lastFramesRef.current = { frames: -1, at: Date.now() }
        setStalledSeconds(0)
      } else if (next.frames !== theoDoi.frames) {
        lastFramesRef.current = { frames: next.frames, at: Date.now() }
        setStalledSeconds(0)
      } else if (theoDoi.at > 0) {
        setStalledSeconds((Date.now() - theoDoi.at) / 1000)
      }
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const beginPolling = (): void => {
    stopPolling()
    timerRef.current = window.setInterval(() => {
      void poll()
    }, POLL_MS)
  }

  const onStart = async (): Promise<void> => {
    touchedRef.current = true        // đã chốt nguồn: kết quả dò về sau không được đổi nó
    setError(null)
    setPoints([])   // điểm của phiên trước không được dính sang vật mới
    setPicking(false)
    setBox(null)
    setMode('raw')
    try {
      setStatus(await startLive(source, { mode: 'raw' }))
      setSessionKey((value) => value + 1)
      beginPolling()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const onPickObject = (): void => {
    // Đóng băng khung hình hiện tại để kéo chuột (ảnh tĩnh dễ chọn hơn luồng đang chạy)
    setFrozenFrame(`${LIVE_FRAME_URL}?t=${Date.now()}`)
    setBox(null)
    setPoints([])          // điểm của lần chọn TRƯỚC không được dính sang vật mới
    setPicking(true)
  }

  const onTrack = async (chosen?: BBox | null): Promise<void> => {
    // 27-11: gọi được từ cú kéo (ô vừa chốt) nên nhận ô qua THAM SỐ — `box` state lúc đó còn cũ
    // (setState là bất đồng bộ), truyền ô vừa kéo vào là cách duy nhất để không bám ô trước.
    const bbox = chosen ?? box
    if (!bbox) return
    if (startingRef.current) return      // mouseup + mouseleave có thể cùng chốt một cú kéo
    startingRef.current = true
    setError(null)
    try {
      // `points` rỗng ⇒ gửi `undefined` để payload giống hệt trước đây (không đổi hành vi cũ).
      const next = await startLive(source, {
        mode: 'track',
        bbox,
        points: points.length ? points : undefined,
      })
      setStatus(next)
      setMode('track')
      setPicking(false)
      setFrozenFrame(null)
      setSessionKey((value) => value + 1)
      beginPolling()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      startingRef.current = false
    }
  }

  const onConfirmObject = async (): Promise<void> => {
    // "Vẫn đúng, tiếp tục": worker xoá trạng thái nghi ⇒ vẽ lại mask/ô. KHÔNG chọn lại ô.
    setError(null)
    try {
      setStatus(await confirmLive())
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const onStop = async (): Promise<void> => {
    stopPolling()
    setPicking(false)
    setPoints([])
    setFrozenFrame(null)
    setMode('raw')
    try {
      setStatus(await stopLive())
      detectSources()                // lúc đang live, webcam bị bỏ khỏi danh sách ⇒ dò lại
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const running = status?.state === 'running'
  const loadingNow = status?.state === 'loading'

  // Đồng hồ lúc NẠP MODEL: màn hình có số giây đang chạy thì không ai nghĩ là treo.
  useEffect(() => {
    if (!loadingNow) {
      setLoadingSeconds(0)
      return
    }
    const moc = Date.now()
    const id = window.setInterval(() => setLoadingSeconds((Date.now() - moc) / 1000), 1000)
    return () => window.clearInterval(id)
  }, [loadingNow])
  // Đang nạp nguồn (worker `track` 20–240 s): nút "Dừng" PHẢI bấm được (backend huỷ được giữa lúc
  // nạp — `src/api/live.py`), và "Bật phát" phải tắt (bấm nữa chỉ nhận 409 `LiveBusy`, hiện banner
  // lỗi trong lúc đang nạp bình thường — ticket 16).
  const maskLine = maskRhythmLine(status)
  const ageLine = maskAgeLine(status)
  const cauHinhLine = configMismatchLine(status)
  const bamLineText = bamLine(status)
  // 24-11: trạng thái thứ ba (vẫn VẼ, kiểu chưa xác minh). `bam` = 'tracking' ở cả hai ca ⇒ phải
  // có dòng riêng, nếu không người xem thấy viền nét đứt mà panel im lặng.
  const chuaXacMinhText = chuaXacMinhLine(status)
  // 28-11: cổng MẶT ẩn SẠCH nhưng `bam` vẫn 'tracking' ⇒ không đọc cờ này thì panel in "đang bám"
  // trong khi ảnh trống (cùng lớp lỗi `chua_xac_minh` ngày 24-11).
  const bamMatText = bamMatLine(status)
  // 28-11 (review độc lập, P2): cổng bị TẮT vì ô CHỌN phủ mặt — `bam_mat_n = 0` ở ca này không
  // phải "chưa gặp mặt". Dòng này KHÔNG phải cảnh báo (không nút xác nhận): người dùng đã cố ý
  // chọn ô phủ mặt, hệ chỉ cần nói rõ vì sao cổng im.
  const congMatTatText = congMatTatLine(status)
  const cauHinhLech = configMismatchIsAlert(status)
  const ageCu = maskAgeIsStale(status)
  const driftText = driftLine(status)
  const sucKhoeText = sucKhoeLine(status)
  const sucKhoeCanhBao = sucKhoeIsAlert(status)
  const deviceText = deviceLine(status)
  const displayFps = shownFps(status)
  const usable = sources?.candidates.filter((c) => c.available) ?? []
  const chosen = sources?.candidates.find((c) => c.source === source)
  const suggestedLabel = chosen?.label ?? ''
  // `kind` của CHÍNH nguồn đang chọn, không đoán theo chuỗi: khi relay tắt, backend gợi ý video
  // mẫu trong `data/` — để người xem tưởng đó là camera là lời nói dối đắt nhất của tính năng này.
  const isSampleSource = chosen?.kind === 'file'
  const missing = (sources?.candidates ?? []).filter((c) => !c.available)

  return (
    <section className="card">
      <div className="card-head">

        <h2>Phát trực tiếp</h2>
        {(running || loadingNow) && (isSampleSource ? (
          <span className="pill warn-pill">Nguồn video mẫu</span>
        ) : (
          <span className="pill ok">Nguồn camera</span>
        ))}
        {/* P3 review độc lập 28-11: cổng MẶT ẩn sạch mask mà `bam` vẫn 'tracking' ⇒ pill "đang bám"
            sẽ nói ngược hẳn với ảnh trống. `mode` là state UI, không phải bằng chứng. */}
        {mode === 'track' && !status?.bam_mat && <span className="pill ok">đang bám đối tượng</span>}
        {loadingNow && <span className="pill">đang nạp model…</span>}
        {status?.state === 'error' && <span className="pill bad">lỗi</span>}
      </div>

      <div className="live-desk">
        <div className="monitor">
          {picking && frozenFrame && (
            <>
              <SelectionCanvas
                src={frozenFrame}
                value={box}
                points={points}
                onChange={setBox}
                onPointsChange={setPoints}
                // Kéo xong = bám NGAY (27-11). Không còn nút "Bám đối tượng": người dùng chỉ cần một
                // thao tác. Muốn đặt điểm dương/âm thì click TRƯỚC khi kéo (click không cần ô).
                onBoxCommitted={(committed) => void onTrack(committed)}
              />
              <div className="row">
                <p className="hint" data-testid="auto-track-hint">
                  Thả tay để bắt đầu bám. Nếu cần đánh dấu điểm, hãy đặt điểm trước khi kéo.
                </p>
                {points.length > 0 && (
                  <button
                    type="button"
                    className="button ghost"
                    data-testid="undo-point"
                    onClick={() => setPoints((cu) => removeLastPoint(cu))}
                  >
                    Xoá điểm cuối ({points.length})
                  </button>
                )}
                <button
                  type="button"
                  className="button ghost"
                  onClick={() => {
                    setPicking(false)
                    setFrozenFrame(null)
                    setBox(null)
                    setPoints([])
                  }}
                >
                  Huỷ
                </button>
              </div>
            </>
          )}

          {loadingNow && (
            <div className="stage empty">
              <div className="empty-inner">
                <div className="empty-icon" aria-hidden="true" />
                <p style={{ fontSize: '1.05rem', fontWeight: 600 }}>
                  Đang nạp model… {loadingSeconds.toFixed(0)} s
                </p>
                <p className="hint">
                  CPU nạp SAM 2 mất ~20–60 s (máy chậm tới 240 s). Trong lúc chờ, hình từ camera sẽ hiện
                  lại ngay khi worker sẵn sàng — bấm “Dừng” để huỷ bất cứ lúc nào.
                </p>
              </div>
            </div>
          )}

          {!running && !loadingNow && !picking && (
            <div className="stage empty">
              <div className="empty-inner">
                <div className="empty-icon" aria-hidden="true" />
                <p>Camera đang tắt</p>
                <p className="hint">Chọn nguồn rồi bấm Bật phát.</p>
              </div>
            </div>
          )}

          {running && !picking && (
            <div className="stage">
              <span className="badge">
                <span className="dot" />
                Trực tiếp
              </span>
              <img
                key={sessionKey}
                className="live-frame"
                src={`${LIVE_STREAM_URL}?session=${sessionKey}`}
                alt="Luồng camera trực tiếp"
              />
            </div>
          )}
        </div>
        <div className="source-controls">
          {usable.length > 0 && (
            <div className="row">
              <label className="grow">
                Nguồn tìm thấy
                <select
                  value={usable.some((c) => c.source === source) ? source : ''}
                  disabled={running || loadingNow || picking}
                  onChange={(event) => {
                    if (!event.target.value) return
                    touchedRef.current = true
                    setSource(event.target.value)
                  }}
                >
                  <option value="">Chọn nguồn</option>
                  {usable.map((candidate) => (
                    <option key={candidate.source} value={candidate.source}>
                      [{KIND_LABEL[candidate.kind] ?? candidate.kind}] {candidate.label}
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" className="button ghost" onClick={detectSources}
                      disabled={running || loadingNow}>
                Dò lại
              </button>
            </div>
          )}

          <div className="row">
            <label className="grow">
              Địa chỉ nguồn
              <input
                type="text"
                value={source}
                onChange={(event) => {
                  touchedRef.current = true
                  setSource(event.target.value)
                }}
                disabled={running || loadingNow || picking}
              />
            </label>
            <button type="button" onClick={() => void onStart()}
                    disabled={running || loadingNow || picking || !source.trim()}>
              Bật phát
            </button>
            <button
              type="button"
              className="button ghost"
              onClick={onPickObject}
              disabled={!running || picking || mode === 'track'}
            >
              Chọn đối tượng để bám
            </button>
            <button type="button" className="button ghost danger" onClick={() => void onStop()}
                    disabled={!running && !picking && !loadingNow}>
              Dừng
            </button>
          </div>

          {!running && !loadingNow && (suggestedLabel || (missing.length > 0 && usable.length > 0)) && (
            <details className="source-info">
              <summary>Thông tin nguồn</summary>
          {!running && !loadingNow && missing.length > 0 && usable.length > 0 && (
            // Chẩn đoán thay vì để người dùng mò: liệt kê nguồn không dùng được + việc cần làm.
            <p className="hint">
              Không dùng được: {missing.map((c) => `${c.label} ✗`).join(' · ')}
              {' — '}
              {missing.some((c) => c.kind === 'relay')
                ? 'bật relay trên Windows: ./run relay (rồi bấm "Dò lại")'
                : 'cắm webcam hoặc bật relay (./run relay) rồi bấm "Dò lại"'}
            </p>
          )}

          {suggestedLabel && !running && !loadingNow && (
            // "available" chỉ là "thử được lúc dò" — in mốc thời gian + bằng chứng + độ trễ, KHÔNG in
            // chữ "đã kiểm" trống rỗng (nó không chứng minh ảnh còn mới).
            <p className="hint">
              Nguồn đang chọn: <strong>{suggestedLabel}</strong>
              <span className="tag ok">
                {sourceCheckLine(
                  sources?.candidates.find((c) => c.source === source),
                  sources?.checked_at,
                )}
              </span>
            </p>
          )}

            </details>
          )}
        </div>
      </div>

      {stallLine(status, stalledSeconds) && (
        // Cảnh báo VÀNG (không phải banner đỏ): cảnh tĩnh cũng làm frame đứng — chỉ được nói
        // "không có frame mới", không được nói "nguồn đã chết".
        <p className="warn" data-testid="stall-line">{stallLine(status, stalledSeconds)}</p>
      )}

      {error && <p className="error">Lỗi: {error}</p>}

      {running && status && (
        <div className="stats">
          <div className="stat">
            <div className="k">Trạng thái</div>
            <div className="v" style={{ fontSize: '0.95rem' }}>
              {status.state === 'loading' ? 'đang mở…' : status.state}
            </div>
          </div>
          <div className="stat">
            <div className="k">Frame</div>
            <div className="v">{status.frames}</div>
          </div>
          <div className="stat">
            <div className="k">FPS phát</div>
            <div className="v">
              {displayFps}
              <small>fps</small>
            </div>
          </div>
          {status.mask_fps > 0 && (
            <div className="stat">
              <div className="k">Nhịp mask</div>
              <div className="v">
                {status.mask_fps.toFixed(1)}
                <small>fps</small>
              </div>
            </div>
          )}
          {status.latency_ms > 0 && (
            <div className="stat">
              <div className="k">Độ trễ</div>
              <div className="v">
                {Math.round(status.latency_ms)}
                <small>ms</small>
              </div>
            </div>
          )}
        </div>
      )}

      {status && (
        // `error`: worker chết/treo giữa phiên (watchdog ở backend) — dòng chữ này là thứ DUY NHẤT
        // nói cho người vận hành biết ảnh đang đứng vì lỗi, không phải vì camera chậm.
        <p hidden={status.state === 'stopped'} className={status.state === 'error' ? 'error' : 'hint'} data-testid="live-status"
           aria-live="polite" role={status.state === 'error' ? 'alert' : undefined}>
          Trạng thái: <strong>{status.state === 'loading' ? 'đang mở…' : status.state}</strong> ·{' '}
          {status.message} · frame: {status.frames} · FPS đo được: {displayFps}
        </p>
      )}

      {bamLineText && (
        // Ô KHÔNG còn được tô mask và (khi nghi) chỉ vẽ NÉT ĐỨT — dòng này giải thích cho người xem vì sao
        // không còn ô/mask. `role="alert"` vì đây là thông tin trung thực, không phải gợi ý.
        <div className="error" data-testid="bam-no-evidence" role="alert">
          <p>{bamLineText}</p>
          {(status?.nghi_doi_tuong || status?.bam === 'nghi_doi_tuong') && (
            // Nút này là đường DUY NHẤT để tiếp tục mà không phải chọn lại ô. Thiếu nó thì một lần
            // báo nhầm làm buổi demo đứng im (đo 21-11: cổng báo 0,71 % frame nhưng latch giữ tới
            // khi người dùng quyết).
            <button type="button" onClick={() => void onConfirmObject()}
                    data-testid="live-confirm-object">
              Vẫn đúng, tiếp tục
            </button>
          )}
        </div>
      )}

      {congMatTatText && (
        <p className="hint" data-testid="cong-mat-tat">{congMatTatText}</p>
      )}

      {bamMatText && (
        // Cổng MẶT (28-11): ảnh KHÔNG có mask/ô/quỹ đạo mà `bam` vẫn 'tracking' ⇒ nếu im lặng thì
        // người xem tưởng hệ hỏng. Có nút xác nhận vì `confirm` mở lại cổng cho phần còn lại phiên
        // (worker: `cho_phep_bam_mat = True`) — người CỐ Ý bám mặt vẫn dùng tiếp được.
        <div className="error" data-testid="bam-mat" role="alert">
          <p>{bamMatText}</p>
          <button type="button" onClick={() => void onConfirmObject()}
                  data-testid="live-confirm-bam-mat">
            Vẫn đúng, tiếp tục
          </button>
        </div>
      )}

      {chuaXacMinhText && !bamLineText && (
        <div className="error" data-testid="chua-xac-minh" role="alert">
          <p>{chuaXacMinhText}</p>
          <button type="button" onClick={() => void onConfirmObject()}
                  data-testid="live-confirm-object-chua-xac-minh">
            Vẫn đúng, tiếp tục
          </button>
        </div>
      )}

      {maskLine && (
        // Hai nhịp tách rời: hình 30 FPS là nhờ nội suy, MASK chỉ mới ở nhịp model chạy.
        // Hiện cả hai để không ai đọc nhầm "30 FPS" thành "mask 30 FPS".
        <p className="hint" data-testid="mask-rhythm">
          {maskLine}
        </p>
      )}

      {cauHinhLine && (
        // Cấu hình yêu cầu ≠ hiệu lực (15-11): mọi số trên HUD đang gắn với cấu hình khác cấu hình
        // người dùng chọn ⇒ phải NÓI TO (role="alert"), không chỉ nằm trong worker.log.
        <p className={cauHinhLech ? 'error' : 'hint'} data-testid="config-mismatch"
           role={cauHinhLech ? 'alert' : undefined}>
          {cauHinhLine}
        </p>
      )}

      {ageLine && (
        // Tuổi dữ liệu ảnh người xem đang thấy: HUD 30 FPS nhưng mask chỉ ~9 lần/giây nên ảnh luôn
        // cũ hơn "hiện tại" vài trăm ms. Cũ quá ngưỡng thì phải NÓI TO, không chỉ in số.
        <p className={ageCu ? 'error' : 'hint'} data-testid="mask-age"
           role={ageCu ? 'alert' : undefined}>
          {ageLine}
        </p>
      )}

      {driftText && (
        // Chẩn đoán, KHÔNG phải cảnh báo đỏ: hiện cả số nền (số mẫu) để người xem biết đây là
        // dụng cụ đo; "chưa đo được" không bao giờ được hiện thành "tốt".
        <p className="hint" data-testid="drift-line">
          {driftText}
        </p>
      )}

      {sucKhoeText && (
        // Cờ PHÁN QUYẾT (ticket #14): tách "model mất vật" khỏi "ô hiển thị lệch ô VOS" — hai nguyên
        // nhân khác hẳn nhau, ghép sai thì báo cáo nói sai thứ đang hỏng. `model_lost`/`drift_trend`
        // là cảnh báo (đổi màu); `not_measured` chỉ là thông tin.
        <p className={sucKhoeCanhBao ? 'hint hint-warn' : 'hint'} data-testid="suc-khoe-line">
          {sucKhoeText}
        </p>
      )}

      {deviceText && (
        // Thiết bị là NGỮ CẢNH của mọi số ở trên: cùng mã cho 97 ms @192 trên CPU và nhanh hơn
        // nhiều lần trên GPU — không nói thiết bị thì không ai tái lập được số trong báo cáo.
        <p className="hint" data-testid="device-line">
          {deviceText}
        </p>
      )}

    </section>
  )
}
