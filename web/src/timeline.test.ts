/**
 * Test timeline.ts — toán học thanh tua. Chạy bằng `npm test` (vitest).
 *
 * Vì sao test riêng cho vài hàm nhỏ: đây là chỗ duy nhất quyết định "frame nào được gửi lên
 * /preview?index=". Sai một đơn vị (frames vs frames-1) là người dùng kéo tới cuối mà không bao
 * giờ thấy frame cuối — lỗi im lặng, không ai báo.
 */
import { describe, expect, it } from 'vitest'

import { canScrub, clampFrame, formatTimecode, frameLabel, maxFrameIndex, taoBoGop } from './timeline'
import type { VideoInfo } from './api'

const INFO: VideoInfo = { frames: 444, fps: 30, width: 640, height: 480 }

describe('maxFrameIndex', () => {
  it('là frames-1, không phải frames', () => {
    expect(maxFrameIndex(INFO)).toBe(443)
  })

  it('null khi backend không đọc được video ⇒ 0', () => {
    expect(maxFrameIndex(null)).toBe(0)
  })

  it('frames = 0 hoặc âm ⇒ 0 (không được chia/NaN)', () => {
    expect(maxFrameIndex({ ...INFO, frames: 0 })).toBe(0)
    expect(maxFrameIndex({ ...INFO, frames: -5 })).toBe(0)
  })

  it('NaN ⇒ 0', () => {
    expect(maxFrameIndex({ ...INFO, frames: Number.NaN })).toBe(0)
  })
})

describe('canScrub', () => {
  it('video nhiều frame ⇒ true', () => {
    expect(canScrub(INFO)).toBe(true)
  })

  it('null ⇒ false (UI phải ẩn thanh tua, không vẽ slider chết)', () => {
    expect(canScrub(null)).toBe(false)
  })

  it('1 frame ⇒ false (kéo cũng chỉ ra frame 0)', () => {
    expect(canScrub({ ...INFO, frames: 1 })).toBe(false)
  })
})

describe('clampFrame', () => {
  it('kẹp trong [0, max]', () => {
    expect(clampFrame(-10, INFO)).toBe(0)
    expect(clampFrame(0, INFO)).toBe(0)
    expect(clampFrame(443, INFO)).toBe(443)
    expect(clampFrame(9999, INFO)).toBe(443)
  })

  it('nhận CHUỖI từ <input type=range>', () => {
    expect(clampFrame('12', INFO)).toBe(12)
  })

  it('chuỗi rỗng ⇒ 0, KHÔNG NaN', () => {
    expect(clampFrame('', INFO)).toBe(0)
  })

  it('số lẻ bị cắt phần thập phân', () => {
    expect(clampFrame(12.9, INFO)).toBe(12)
  })
})

describe('formatTimecode', () => {
  it('dưới 1 giờ là m:ss', () => {
    expect(formatTimecode(0, 30)).toBe('0:00')
    expect(formatTimecode(30, 30)).toBe('0:01')
    // 443/30 = 14,77 s ⇒ LÀM TRÒN thành 15. Frame cuối của clip 14,8 s nằm ở giây 15 khi hiển thị
    // theo giây nguyên — đúng như trình phát video thật.
    expect(formatTimecode(443, 30)).toBe('0:15')
  })

  it('từ 1 giờ có phần giờ', () => {
    expect(formatTimecode(30 * 3600, 30)).toBe('1:00:00')
  })

  it('fps = 0 ⇒ 0:00, không chia 0', () => {
    expect(formatTimecode(100, 0)).toBe('0:00')
  })
})

describe('frameLabel', () => {
  it('nói rõ frame hiện tại và TỔNG số frame', () => {
    expect(frameLabel(0, INFO)).toBe('frame 0 / 443 · 0:00')
    expect(frameLabel(443, INFO)).toBe('frame 443 / 443 · 0:15')
  })

  it('kẹp trước khi in (không in frame vượt tổng)', () => {
    expect(frameLabel(9999, INFO)).toBe('frame 443 / 443 · 0:15')
  })

  it('info null ⇒ chuỗi rỗng (không in "frame 0 / -1")', () => {
    expect(frameLabel(0, null)).toBe('')
  })
})

describe('taoBoGop — gộp nhiều lần kéo thành MỘT lần gọi', () => {
  /** Đồng hồ giả: ghi lại hẹn giờ, cho test tự "chạy" chúng. */
  function dongHoGia() {
    let id = 0
    const ds = new Map<number, () => void>()
    return {
      henGio: (fn: () => void) => {
        const i = ++id
        ds.set(i, fn)
        return i
      },
      huyHen: (i: unknown) => {
        ds.delete(i as number)
      },
      chayHet: () => {
        const con = [...ds.entries()]
        ds.clear()
        for (const [, fn] of con) fn()
      },
      dem: () => ds.size,
    }
  }

  it('4 lần đặt liên tiếp chỉ gọi MỘT lần, với giá trị CUỐI', () => {
    const dh = dongHoGia()
    const goi: number[] = []
    const b = taoBoGop<number>((v) => goi.push(v), 120, dh.henGio, dh.huyHen)

    b.dat(10); b.dat(20); b.dat(30); b.dat(40)
    expect(goi).toEqual([])        // chưa hết thời gian chờ
    expect(dh.dem()).toBe(1)       // chỉ còn MỘT hẹn giờ (3 cái trước đã bị huỷ)

    dh.chayHet()
    expect(goi).toEqual([40])
  })

  it('gọi lại sau khi đã chạy thì hẹn giờ MỚI (không nuốt lần sau)', () => {
    const dh = dongHoGia()
    const goi: number[] = []
    const b = taoBoGop<number>((v) => goi.push(v), 120, dh.henGio, dh.huyHen)
    b.dat(1); dh.chayHet()
    b.dat(2); dh.chayHet()
    expect(goi).toEqual([1, 2])
  })

  it('huy() chặn lần gọi đang chờ (bấm nút phải thắng cú kéo dở)', () => {
    const dh = dongHoGia()
    const goi: number[] = []
    const b = taoBoGop<number>((v) => goi.push(v), 120, dh.henGio, dh.huyHen)
    b.dat(80)
    b.huy()
    dh.chayHet()
    expect(goi).toEqual([])
    expect(dh.dem()).toBe(0)
  })

  it('đếm được số REQUEST: 30 lần kéo → 1 lần gọi (đo 4K: 30 × 153,8 ms = 4,6 s → 154 ms)', () => {
    const dh = dongHoGia()
    let soRequest = 0
    const b = taoBoGop<number>(() => { soRequest += 1 }, 120, dh.henGio, dh.huyHen)
    for (let i = 0; i < 30; i += 1) b.dat(i)
    dh.chayHet()
    expect(soRequest).toBe(1)
  })
})
