// SPDX-License-Identifier: MIT
// A queue of visual cues for manual review. Pixel distances have no metric scale.
export const MAX_SIDE = 768
export type Inspection =
  | { reason: 'small' | 'exposure' | 'contrast' | 'texture' | 'soft' }
  | { reason: null; mask: Uint8Array; regions: number }

type Raster = { width: number; height: number; data: Uint8ClampedArray }

// Keep thin connected components, discarding isolated specks and broad patches.
// A component's pixel count is not an estimate of the number or size of defects.
function components(pixels: Uint8Array, w: number, h: number): Inspection {
  const mask = new Uint8Array(w * h)
  const queue = new Uint32Array(w * h)
  const neighbours = [-w - 1, -w, -w + 1, -1, 1, w - 1, w, w + 1]
  const minSpan = Math.max(14, Math.round(Math.min(w, h) * 0.07))
  let regions = 0
  // The response has a six-pixel blank border, including at both row ends.
  for (let p = 0; p < pixels.length; p++) {
    if (!pixels[p]) continue
    pixels[p] = 0
    queue[0] = p
    let left = w, top = h, right = 0, bottom = 0, size = 1
    for (let i = 0; i < size; i++) {
      const j = queue[i]
      const x = j % w
      const y = Math.floor(j / w)
      left = Math.min(left, x)
      right = Math.max(right, x)
      top = Math.min(top, y)
      bottom = Math.max(bottom, y)
      for (const offset of neighbours) {
        const k = j + offset
        if (pixels[k]) {
          pixels[k] = 0
          queue[size++] = k
        }
      }
    }
    const span = Math.max(right - left, bottom - top) + 1
    if (span < minSpan || size > span * Math.min(9, span / 3)) continue
    regions++
    for (let i = 0; i < size; i++) mask[queue[i]] = 1
  }
  return { reason: null, mask, regions }
}

export function inspectSurface({ width: w, height: h, data }: Raster): Inspection {
  if (!Number.isInteger(w) || !Number.isInteger(h) || w < 1 || h < 1 ||
      Math.max(w, h) > MAX_SIDE || data.length !== w * h * 4) {
    throw new RangeError('Invalid surface raster')
  }
  if (Math.min(w, h) < 64) return { reason: 'small' }

  const n = w * h
  const gray = new Uint8Array(n)
  let sum = 0, squared = 0, clipped = 0
  for (let p = 0, i = 0; p < n; p++, i += 4) {
    const v = (77 * data[i] + 150 * data[i + 1] + 29 * data[i + 2]) >> 8
    gray[p] = v
    if (data[i + 3] < 255) return { reason: 'exposure' }
    if (v <= 8 || v >= 247) clipped++
    sum += v
    squared += v * v
  }
  if (clipped > n * 0.35) return { reason: 'exposure' }
  if (squared / n - (sum / n) ** 2 < 16) return { reason: 'contrast' }

  const smooth = new Uint8Array(n)
  let detail = 0
  for (let y = 1; y < h - 1; y++) {
    for (let p = y * w + 1; p < (y + 1) * w - 1; p++) {
      const sides = gray[p - 1] + gray[p + 1] + gray[p - w] + gray[p + w]
      detail += Math.abs(4 * gray[p] - sides)
      smooth[p] = (4 * gray[p] + sides) >> 3
    }
  }
  detail /= (w - 2) * (h - 2)
  // Opposite flanks must both be brighter. A lone step edge is insufficient.
  // Adjust for busy surfaces using the mean absolute four-neighbour Laplacian.
  const threshold = Math.max(16, detail * 0.65)
  const response = new Uint8Array(n)
  const offsets = [2, 5].flatMap((d) => [d, w * d, (w + 1) * d, (w - 1) * d])
  let hits = 0
  for (let y = 6; y < h - 6; y++) {
    for (let p = y * w + 6; p < (y + 1) * w - 6; p++) {
      const target = smooth[p] + threshold
      for (let i = 0; i < offsets.length; i++) {
        const offset = offsets[i]
        if (smooth[p - offset] >= target && smooth[p + offset] >= target) {
          response[p] = 1
          hits++
          break
        }
      }
    }
  }
  if (hits > (w - 12) * (h - 12) * 0.16 || detail > 95) return { reason: 'texture' }
  if (detail < 1 && hits < 14) return { reason: 'soft' }
  return components(response, w, h)
}
