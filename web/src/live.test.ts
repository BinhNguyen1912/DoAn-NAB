import { describe, expect, it } from 'vitest'

import {
  deviceLine,
  driftLine,
  maskAgeIsStale,
  configMismatchIsAlert,
  configMismatchLine,
  bamLine,
  chuaXacMinhLine,
  bamMatLine,
  congMatTatLine,
  maskAgeLine,
  maskRhythmLine,
  sucKhoeIsAlert,
  sucKhoeLine,
  shownFps,
  sourceCheckLine,
  stallLine,
} from './live'

describe('maskRhythmLine', () => {
  it('hiện đủ hai nhịp khi nguồn báo mask_fps', () => {
    const line = maskRhythmLine({
      mask_fps: 8.64, stability: 0.962, stability_n: 200, latency_ms: 108.4, empty_runs: 0,
      empty_frac_window: 0, empty_window_n: 12,
    })
    // Hai lần sửa nhãn: (1) "độ ổn định" → "nhấp nháy"; (2) nhãn nhấp nháy phải là 100 − stability
    // vì `stability = 1.0` = KHÔNG nhấp nháy (bản trước in thẳng stability*100 ⇒ đảo chiều số).
    // Hiện CẢ số nền (0 % trên 12 lần chạy) — dụng cụ đo phải cho thấy mẫu số.
    expect(line).toBe('Mask mới: 8.6 lần/giây · nhấp nháy mask: 4% · độ trễ model: 108 ms'
      + ' · mất dấu: 0% của 12 lần chạy gần nhất')
  })

  it('trả null khi chế độ raw (không có model)', () => {
    expect(maskRhythmLine({
      mask_fps: 0, stability: null, stability_n: 0, latency_ms: 0, empty_runs: 0,
      empty_frac_window: null, empty_window_n: 0,
    })).toBeNull()
  })

  it('stability thiếu/NaN/rỗng/âm đều là "chưa đo", không phải "êm tuyệt đối"', () => {
    // Backend giờ có encoding "chưa đo" (`stability = null` + `stability_n = 0`), nhưng UI vẫn phải
    // chặn ca trường bị thiếu (API cũ), NaN (chia 0 trong numpy) và số âm.
    for (const stability of [undefined, NaN, -0.2, null] as any[]) {
      for (const stability_n of [0, 200]) {
        const line = maskRhythmLine({
          mask_fps: 8, stability, stability_n, latency_ms: 1, empty_runs: 0,
          empty_frac_window: null, empty_window_n: 0,
        } as any)
        expect(line).toContain('nhấp nháy mask: chưa đo')
        expect(line).not.toContain('nhấp nháy mask: 0%')
        expect(line).not.toMatch(/NaN/)
      }
    }
  })

  it('stability_n = 0 ⇒ "chưa đo" dù `stability` là 0 (không có mẫu nào)', () => {
    const line = maskRhythmLine({
      mask_fps: 8, stability: 0, stability_n: 0, latency_ms: 1, empty_runs: 0,
      empty_frac_window: null, empty_window_n: 0,
    })
    expect(line).toContain('nhấp nháy mask: chưa đo')
  })

  it('ưu tiên tỉ lệ theo CỬA SỔ thay vì bộ đếm trọn đời (không giấu số xấu)', () => {
    const line = maskRhythmLine({
      mask_fps: 8.6, stability: 0.7, stability_n: 200, latency_ms: 100,
      empty_runs: 26, empty_frac_window: 0.112, empty_window_n: 200,
    })
    // `empty_runs` = 26 là sự việc ĐÃ QUA; con số nói "hiện tại" là 11,2 % của 200 lần gần nhất.
    expect(line).toContain('mất dấu: 11% của 200 lần chạy gần nhất')
    expect(line).not.toContain('26')
  })

  it('chưa đủ mẫu cửa sổ thì nói rõ là số cả phiên', () => {
    const line = maskRhythmLine({
      mask_fps: 8.6, stability: 0.7, stability_n: 200, latency_ms: 100,
      empty_runs: 3, empty_frac_window: null, empty_window_n: 2,
    })
    expect(line).toContain('mất dấu (cả phiên): 3 lần')
  })

  it('trả null khi chưa có status', () => {
    expect(maskRhythmLine(null)).toBeNull()
  })

  it('stability = 0 ĐO ĐƯỢC (stability_n > 0) ⇒ "nhấp nháy 100 %", không phải "êm tuyệt đối"', () => {
    // `0` cũ vừa là default "chưa đo" vừa bị gán 0 khi mask RỖNG. Nay `stability_n` tách hai nghĩa:
    // có mẫu ⇒ `0` là số đo được (mask rời nhau hoàn toàn) ⇒ 100 % nhấp nháy, KHÔNG bao giờ là 0 %.
    const line = maskRhythmLine({
      mask_fps: 3, stability: 0, stability_n: 150, latency_ms: 70, empty_runs: 1,
      empty_frac_window: 0.2, empty_window_n: 10,
    })
    expect(line).toContain('nhấp nháy mask: 100%')
    expect(line).not.toContain('nhấp nháy mask: 0%')
  })

  it('stability 1,0 (êm tuyệt đối) phải ra 0% nhấp nháy, không phải 100%', () => {
    const line = maskRhythmLine({
      mask_fps: 8.6, stability: 1.0, stability_n: 200, latency_ms: 100, empty_runs: 0,
      empty_frac_window: 0, empty_window_n: 200,
    })
    expect(line).toContain('nhấp nháy mask: 0%')
    expect(line).not.toContain('nhấp nháy mask: 100%')
  })
})

describe('driftLine', () => {
  it('chưa đủ mẫu thì nói "chưa đo được", không bao giờ là "tốt"', () => {
    const line = driftLine({ mask_fps: 8.6, drift_p05: null, drift_n: 12 })
    expect(line).toContain('chưa đo được')
    expect(line).toContain('12 mẫu')
  })

  it('ngưỡng mẫu lấy từ backend, không nhân bản hằng số ở UI', () => {
    // Backend nâng ngưỡng (35 mẫu ⇒ vẫn null): UI không được in "35/30".
    const line = driftLine({ mask_fps: 8.6, drift_p05: null, drift_n: 35 })
    expect(line).not.toContain('35/30')
    expect(line).toContain('chưa đo được')
  })

  it('drift = 0,0 (ca xấu nhất) không được đọc thành "không lệch"', () => {
    const line = driftLine({ mask_fps: 8.6, drift_p05: 0, drift_n: 198 })
    expect(line).toContain('0.00')
    expect(line).toContain('IoU tự nhất quán')
    expect(line).not.toContain('không lệch')
    expect(line).not.toContain('LK lệch')
  })

  it('null khi chế độ raw (không có model ⇒ không có drift)', () => {
    expect(driftLine({ mask_fps: 0, drift_p05: null, drift_n: 0 })).toBeNull()
  })
})

describe('shownFps', () => {
  it('ưu tiên số của worker khi có', () => {
    expect(shownFps({ measured_fps: 15, display_fps: 29.9 })).toBe(29.9)
  })

  it('rơi về số của API khi worker không báo (chế độ raw)', () => {
    expect(shownFps({ measured_fps: 14.9, display_fps: 0 })).toBe(14.9)
  })

  it('không có status thì 0', () => {
    expect(shownFps(null)).toBe(0)
  })
})

describe('deviceLine', () => {
  it('nói GPU khi worker báo cuda', () => {
    expect(deviceLine({ device: 'cuda' })).toBe(
      'Thiết bị chạy model: cuda (GPU) — FPS/độ trễ chỉ đúng cho thiết bị này')
  })

  it('nói CPU khi worker báo cpu', () => {
    expect(deviceLine({ device: 'cpu' })).toBe(
      'Thiết bị chạy model: cpu (CPU) — FPS/độ trễ chỉ đúng cho thiết bị này')
  })

  it('chuỗi rỗng = CHƯA BIẾT ⇒ ẩn dòng, không in "cpu" (ticket 21)', () => {
    // `''` là chế độ raw hoặc worker bản cũ chưa ghi `device` — in "cpu" ở đây là khẳng định sai.
    expect(deviceLine({ device: '' })).toBeNull()
    expect(deviceLine({ device: '   ' })).toBeNull()
    expect(deviceLine(null)).toBeNull()
    expect(deviceLine(undefined)).toBeNull()
  })

  it('giá trị lạ thì hiện nguyên văn, không đoán', () => {
    expect(deviceLine({ device: 'mps' })).toBe(
      'Thiết bị chạy model: mps — FPS/độ trễ chỉ đúng cho thiết bị này')
  })
})

describe('stallLine — ảnh đứng thì phải nói, không được im', () => {
  const running = { state: 'running' as const, frames: 120, measured_fps: 0 }

  it('dưới 3 s thì chưa cảnh báo (tránh nháy khi cảnh tĩnh ngắn)', () => {
    expect(stallLine(running, 2.9)).toBeNull()
  })

  it('≥ 3 s thì nói rõ "không có frame mới", KHÔNG nói "nguồn đã chết"', () => {
    const line = stallLine(running, 3.4)
    expect(line).toContain('Không có frame mới trong 3.4 s')
    expect(line).toContain('frame đứng ở 120')
    expect(line).not.toContain('chết')
  })

  it('phiên không chạy (stopped/error/loading) thì không cảnh báo đứng hình', () => {
    expect(stallLine({ ...running, state: 'stopped' }, 10)).toBeNull()
    expect(stallLine({ ...running, state: 'error' }, 10)).toBeNull()
    expect(stallLine(null, 10)).toBeNull()
  })
})

describe('sourceCheckLine — bằng chứng đo được thay cho chữ "đã kiểm"', () => {
  it('in mốc thời gian + bằng chứng + thời gian dò', () => {
    expect(sourceCheckLine({ check: 'nhận được ảnh JPEG', latency_ms: 6 }, '2026-11-13T22:41:03'))
      .toBe('dò lúc 22:41:03 · nhận được ảnh JPEG · 6 ms')
  })

  it('chưa dò thì nói chưa dò, không bịa bằng chứng', () => {
    expect(sourceCheckLine(null)).toBe('chưa dò nguồn')
  })
})

describe('maskAgeLine', () => {
  // Số nền: đo trên máy này, tuổi dữ liệu THẬT p95 = 268–301 ms ở image_size 192
  // (`data/chu_ky_chai_binh1_*_metrics.json`) ⇒ 300 ms là bình thường, 1500 ms là bất thường.
  it('in tuổi dữ liệu + số mẫu khi đã đo', () => {
    const line = maskAgeLine({ mask_age_total_ms: 301.2, mask_age_p95: 305.4, age_n: 200 })
    expect(line).toBe('Mask đang hiển thị: 301 ms tuổi · p95 305 ms của 200 mẫu')
  })

  it('null = CHƯA ĐO, không được in "0 ms"', () => {
    // `0 ms` là một lời khẳng định sai (mask tươi tuyệt đối) — bẫy 0/None của AGENTS §6.
    expect(maskAgeLine({ mask_age_total_ms: null, mask_age_p95: null, age_n: 0 })).toBeNull()
    expect(maskAgeLine({ mask_age_total_ms: undefined as any, mask_age_p95: null, age_n: 0 }))
      .toBeNull()
  })

  it('0 ms là số ĐO ĐƯỢC (mask tươi) và phải hiện', () => {
    expect(maskAgeLine({ mask_age_total_ms: 0, mask_age_p95: 0, age_n: 5 }))
      .toBe('Mask đang hiển thị: 0 ms tuổi · p95 0 ms của 5 mẫu')
  })

  it('chưa đủ mẫu thì không in p95 (không bịa số nền)', () => {
    const line = maskAgeLine({ mask_age_total_ms: 250, mask_age_p95: null, age_n: 0 })
    expect(line).toBe('Mask đang hiển thị: 250 ms tuổi')
  })

  it('vượt ngưỡng thì NÓI TO là mask cũ kèm số giây', () => {
    const line = maskAgeLine({ mask_age_total_ms: 2600, mask_age_p95: 900, age_n: 40 })
    expect(line).toContain('Mask CŨ: 2.6 s')
    expect(maskAgeIsStale({ mask_age_total_ms: 2600, mask_age_p95: null, age_n: 0 })).toBe(true)
    expect(maskAgeIsStale({ mask_age_total_ms: 300, mask_age_p95: null, age_n: 0 })).toBe(false)
    expect(maskAgeIsStale({ mask_age_total_ms: null, mask_age_p95: null, age_n: 0 })).toBe(false)
  })

  it('NaN/âm từ API cũ là chưa đo, không vẽ ra số vô nghĩa', () => {
    for (const total of [NaN, -1]) {
      const line = maskAgeLine({ mask_age_total_ms: total, mask_age_p95: null, age_n: 0 })
      expect(line).toBeNull()
    }
  })
})

describe('configMismatchLine', () => {
  // 15-11: `--image-size 192` chỉ là YÊU CẦU; nếu override không được áp thì model chạy 1024 và mọi số
  // trên HUD gắn với cấu hình khác cấu hình người dùng chọn. Trước đây cảnh báo chỉ ở worker.log.
  it('có lệch thì in rõ khoá + giá trị model đang chạy, và là cảnh báo', () => {
    const status = { cau_hinh_lech: ['image_size'], image_size_hieu_luc: 1024 }
    const line = configMismatchLine(status)
    expect(line).toContain('CẤU HÌNH LỆCH (image_size)')
    expect(line).toContain('1024 px')
    expect(line).toContain('KHÁC cấu hình đã chọn')
    expect(configMismatchIsAlert(status)).toBe(true)
  })

  it('lệch mà không biết giá trị thật thì vẫn cảnh báo, không bịa số', () => {
    const line = configMismatchLine({ cau_hinh_lech: ['image_size'], image_size_hieu_luc: null })
    expect(line).toContain('CẤU HÌNH LỆCH')
    expect(line).not.toContain('px)')
    expect(configMismatchIsAlert({ cau_hinh_lech: ['image_size'], image_size_hieu_luc: null }))
      .toBe(true)
  })

  it('null = CHƯA BIẾT (worker bản cũ) ⇒ không in gì, KHÔNG in "đã khớp"', () => {
    // Cùng bẫy None vs 0 của AGENTS §6: "không có dữ liệu" không phải "đã kiểm và khớp".
    expect(configMismatchLine({ cau_hinh_lech: null, image_size_hieu_luc: null })).toBeNull()
    expect(configMismatchLine({})).toBeNull()
    expect(configMismatchLine(null)).toBeNull()
    expect(configMismatchIsAlert({ cau_hinh_lech: null })).toBe(false)
  })

  it('rỗng + CÓ số độ phân giải = đã kiểm và khớp ⇒ không in gì', () => {
    const status = { cau_hinh_lech: [], image_size_hieu_luc: 192, state: 'running' }
    expect(configMismatchLine(status)).toBeNull()
    expect(configMismatchIsAlert(status)).toBe(false)
  })

  it('rỗng mà KHÔNG đọc được độ phân giải = chưa kiểm được ⇒ hint, không phải "đã khớp"', () => {
    // `so_khop_cau_hinh` trả [] cả khi `image_size_hieu_luc is None` (review 15-11, P2-1):
    // im lặng ở đây là để người đọc hiểu "đã kiểm và khớp" — một lời khẳng định không có bằng chứng.
    const status = { cau_hinh_lech: [], image_size_hieu_luc: null, state: 'running' }
    const line = configMismatchLine(status)
    expect(line).toContain('CHƯA kiểm được')
    expect(configMismatchIsAlert(status)).toBe(false)   // hint, KHÔNG phải cảnh báo đỏ
  })

  it('đang nạp model thì không báo "chưa kiểm được" (chuyện bình thường)', () => {
    expect(configMismatchLine({ cau_hinh_lech: [], image_size_hieu_luc: null, state: 'loading' }))
      .toBeNull()
  })

  it('nhiều khoá lệch thì liệt kê hết', () => {
    expect(configMismatchLine({ cau_hinh_lech: ['image_size', 'vos_every'] }))
      .toContain('image_size, vos_every')
  })
})

describe('sucKhoeLine — cờ phán quyết chất lượng bám (ticket #14)', () => {
  const goc = { mask_fps: 8.5 }

  it('worker bản cũ (không có suc_khoe) ⇒ null, KHÔNG in "tốt"', () => {
    expect(sucKhoeLine({ ...goc } as never)).toBeNull()
    expect(sucKhoeLine({ ...goc, suc_khoe: null, suc_khoe_cau: null } as never)).toBeNull()
  })

  it('chế độ raw (mask_fps 0) ⇒ null: không có mask thì không có gì để phán', () => {
    expect(sucKhoeLine({ mask_fps: 0, suc_khoe: { co: 'drift_trend' }, suc_khoe_cau: 'x' } as never)).toBeNull()
  })

  it('ok ⇒ null (không chiếm chỗ trên HUD)', () => {
    expect(sucKhoeLine({ ...goc, suc_khoe: { co: 'ok' }, suc_khoe_cau: null } as never)).toBeNull()
  })

  it('model_lost / drift_trend / not_measured đều hiện câu của backend', () => {
    expect(sucKhoeLine({ ...goc, suc_khoe: { co: 'model_lost' }, suc_khoe_cau: 'model MẤT VẬT' } as never))
      .toBe('model MẤT VẬT')
    expect(sucKhoeLine({ ...goc, suc_khoe: { co: 'drift_trend' }, suc_khoe_cau: 'ô lệch ô VOS' } as never))
      .toBe('ô lệch ô VOS')
    expect(sucKhoeLine({ ...goc, suc_khoe: { co: 'not_measured', n: 5 }, suc_khoe_cau: null } as never))
      .toContain('5 mẫu')
  })

  it('thiếu câu chữ (backend cũ) vẫn phân biệt được hai nguyên nhân', () => {
    expect(sucKhoeLine({ ...goc, suc_khoe: { co: 'model_lost' }, suc_khoe_cau: null } as never))
      .toContain('MẤT VẬT')
    expect(sucKhoeLine({ ...goc, suc_khoe: { co: 'drift_trend' }, suc_khoe_cau: null } as never))
      .toContain('lệch ô VOS')
  })

  it('chỉ model_lost/drift_trend là CẢNH BÁO — not_measured thì không', () => {
    expect(sucKhoeIsAlert({ suc_khoe: { co: 'model_lost' } } as never)).toBe(true)
    expect(sucKhoeIsAlert({ suc_khoe: { co: 'drift_trend' } } as never)).toBe(true)
    expect(sucKhoeIsAlert({ suc_khoe: { co: 'not_measured' } } as never)).toBe(false)
    expect(sucKhoeIsAlert({ suc_khoe: { co: 'ok' } } as never)).toBe(false)
    expect(sucKhoeIsAlert(null)).toBe(false)
  })
})

describe('bamLine — "không có bằng chứng về vật" (plan 21-11 P4)', () => {
  // Vì sao cần: `state` chỉ là tiến trình (`running`), nên panel từng in "Trạng thái: running"
  // trong lúc worker đã ẨN ô vì không có bằng chứng nào. Ba trạng thái phải phân biệt được.
  it('null = chưa xác định ⇒ KHÔNG in gì (cấm nói "đang bám")', () => {
    expect(bamLine({ bam: null })).toBeNull()
    expect(bamLine(undefined)).toBeNull()
  })

  it('tracking ⇒ không chiếm chỗ trên HUD', () => {
    expect(bamLine({ bam: 'tracking' })).toBeNull()
  })

  it('no_evidence + mask_rong ⇒ nói rõ model không thấy vật', () => {
    const line = bamLine({ bam: 'no_evidence', bam_ly_do: 'mask_rong', bam_no_evidence_n: 7 })
    expect(line).toContain('Không có bằng chứng')
    expect(line).toContain('model không thấy vật')
    expect(line).toContain('7 frame')
  })

  it('lý do lạ ⇒ in "không rõ lý do", KHÔNG bịa lý do', () => {
    // `lk_tu_choi` từng có trong bản nháp và đã bị BỎ (đo được: báo oan 74 % frame). Test cũ khoá
    // một trạng thái backend KHÔNG BAO GIỜ phát — review 21-11, P2.
    const line = bamLine({ bam: 'no_evidence', bam_ly_do: 'lk_tu_choi', bam_no_evidence_n: 2 })
    expect(line).toContain('không rõ lý do')
    expect(line).not.toContain('nội suy')
  })

  it('n = 0 ⇒ KHÔNG in "0 frame mất bằng chứng" (câu vô nghĩa)', () => {
    const line = bamLine({ bam: 'no_evidence', bam_ly_do: 'mask_rong' })
    expect(line).not.toContain('0 frame')
    expect(line).not.toContain('undefined')
    expect(line).toContain('Không có bằng chứng')
  })
})

describe('bamLine — cổng nhảy CÓ NHỚ "nghi đổi đối tượng" (21-11)', () => {
  it('báo rõ 2 lựa chọn khi worker đang nghi (không chỉ nói "đã ẩn")', () => {
    const line = bamLine({ bam: 'nghi_doi_tuong', bam_ly_do: 'o_nhay', nghi_doi_tuong_n: 12 })
    expect(line).toContain('Nghi đã bám sang ĐỐI TƯỢNG KHÁC')
    expect(line).toContain('Vẫn đúng, tiếp tục')
    expect(line).toContain('12 frame vẽ ô nét đứt')
  })

  // Ticket #45 (P1 review 23-11): worker VẼ ô nét đứt, KHÔNG ẩn ô ⇒ câu "đã ẩn khỏi ảnh" là nói sai
  // về chính ảnh bên cạnh. Test này khoá chiều đó lại.
  it('KHÔNG được nói "đã ẩn" khi nghi — worker đang vẽ ô nét đứt', () => {
    const line = bamLine({ bam: 'nghi_doi_tuong', bam_ly_do: 'o_nhay', nghi_doi_tuong_n: 12 }) || ''
    expect(line).not.toContain('đã ẩn')
    expect(line).not.toContain('được ẩn')
    expect(line).toContain('NÉT ĐỨT')
  })

  it('cờ nghi_doi_tuong một mình cũng đủ (bam có thể là no_evidence do mask rỗng)', () => {
    const line = bamLine({ bam: 'no_evidence', bam_ly_do: 'mask_rong', nghi_doi_tuong: true })
    expect(line).toContain('ĐỐI TƯỢNG KHÁC')
  })

  it('không nghi thì KHÔNG hiện banner nghi', () => {
    expect(bamLine({ bam: 'tracking', nghi_doi_tuong: false })).toBeNull()
  })
})

describe('chuaXacMinhLine (24-11)', () => {
  it('null khi không ở trạng thái chưa xác minh', () => {
    expect(chuaXacMinhLine(null)).toBeNull()
    expect(chuaXacMinhLine({})).toBeNull()
    expect(chuaXacMinhLine({ chua_xac_minh: false })).toBeNull()
  })

  it('nói rõ mask chỉ được vẽ VIỀN, không tô + phím/nút để xác nhận', () => {
    const line = chuaXacMinhLine({ chua_xac_minh: true, chua_xac_minh_n: 83 }) || ''
    expect(line).toContain('CHƯA XÁC MINH')
    expect(line).toContain('VIỀN NÉT ĐỨT')
    expect(line).toContain('Vẫn đúng, tiếp tục')
    expect(line).toContain('83 frame')
  })

  it('KHÔNG được nhầm với "nghi" (nghi thì ẩn mask, chưa xác minh thì vẫn vẽ)', () => {
    expect(chuaXacMinhLine({ chua_xac_minh: true })).not.toContain('ô đã được ẩn')
  })
})

describe('bamMatLine (28-11, cổng MẶT)', () => {
  it('im lặng khi thiếu cờ (worker bản cũ ⇒ CHƯA BIẾT) và khi cổng không bắn', () => {
    expect(bamMatLine(null)).toBeNull()
    expect(bamMatLine({})).toBeNull()
    expect(bamMatLine({ bam_mat: false, bam_mat_n: 0 })).toBeNull()
  })

  it('`bam` vẫn là tracking ⇒ panel KHÔNG được suy ra từ `bam` mà phải đọc cờ này', () => {
    // Đây chính là lỗi P1 review 28-11: bam='tracking' + ảnh trống. Câu phải hiện.
    const line = bamMatLine({ bam_mat: true, bam_mat_n: 12 }) || ''
    expect(line).toContain('KHUÔN MẶT')
    expect(line).toContain('12 frame đã ẩn')
    expect(line).toContain('Vẫn đúng, tiếp tục')
  })

  it('nói rõ hệ KHÔNG vẽ mask/ô/quỹ đạo (không phải "đang bám")', () => {
    const line = bamMatLine({ bam_mat: true }) || ''
    expect(line).not.toContain('đang bám')
    expect(line).toContain('KHÔNG vẽ mask/ô/quỹ đạo')
  })
})

describe('congMatTatLine (28-11, cổng MẶT bị tắt do ô CHỌN phủ mặt)', () => {
  it('im lặng khi thiếu cờ / cổng đang bật (bẫy 0/None ≠ đã đo)', () => {
    expect(congMatTatLine(null)).toBeNull()
    expect(congMatTatLine({})).toBeNull()
    expect(congMatTatLine({ cong_mat_tat_do_o_chon: false })).toBeNull()
  })

  it('nói rõ vì sao cổng im — `bam_mat_n = 0` ở ca này KHÔNG phải "chưa gặp mặt"', () => {
    const line = congMatTatLine({ cong_mat_tat_do_o_chon: true }) || ''
    expect(line).toContain('TẮT')
    expect(line).toContain('khuôn mặt')
    expect(line).toContain('chọn lại ô')
  })

  it('KHÔNG phải cảnh báo "Vẫn đúng, tiếp tục" (người dùng đã cố ý chọn ô phủ mặt)', () => {
    const line = congMatTatLine({ cong_mat_tat_do_o_chon: true }) || ''
    expect(line).not.toContain('Vẫn đúng, tiếp tục')
  })
})
