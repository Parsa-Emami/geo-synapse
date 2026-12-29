// SPDX-License-Identifier: MIT
// The training script uses this same extractor and scoring path in Node.
import { inspectSurface, type Inspection } from './surface.ts'

type Raster = { width: number; height: number; data: Uint8ClampedArray }
export type CrackModel = {
  schema: string
  hidden: number[][]
  output: number[]
  cutoff: number
}
export const FEATURES = 21

// Each sample receives surrounding context, never the annotation. Box means and
// deviations take constant time. Squared sums exceed uint32 on 768px crops.
export function extractor({ width: w, height: h, data }: Raster) {
  const stride = w + 1
  const gray = new Uint8Array(w * h)
  const integral = new Uint32Array(stride * (h + 1))
  const squares = new Float64Array(integral.length)
  for (let y = 0; y < h; y++) {
    let sum = 0, sum2 = 0
    for (let x = 0; x < w; x++) {
      const p = y * w + x
      const i = p * 4
      const v = (77 * data[i] + 150 * data[i + 1] + 29 * data[i + 2]) >> 8
      gray[p] = v
      sum += v
      sum2 += v * v
      const j = (y + 1) * stride + x + 1
      integral[j] = integral[j - stride] + sum
      squares[j] = squares[j - stride] + sum2
    }
  }
  // Positive local contrast at the centre of a dark line. Neighbour support
  // helps distinguish coherent streaks from isolated dark aggregate and noise.
  const dark = new Float32Array(w * h)
  for (let y = 0; y < h; y++) {
    const top = Math.max(0, y - 5) * stride, bottom = Math.min(h, y + 6) * stride
    for (let x = 0; x < w; x++) {
      const l = Math.max(0, x - 5), r = Math.min(w, x + 6)
      const mean = (integral[bottom + r] + integral[top + l] - integral[bottom + l] - integral[top + r])
        / ((r - l) * (bottom - top) / stride)
      const p = y * w + x
      dark[p] = Math.max(0, mean - gray[p])
    }
  }
  const support = new Float32Array(w * h)
  for (let p = w + 1; p < w * (h - 1) - 1; p++) {
    if (p % w === 0 || p % w === w - 1) continue
    support[p] = (4 * dark[p] + dark[p - 1] + dark[p + 1] + dark[p - w] + dark[p + w]) / 8
  }
  const directions = [1, w, w + 1, w - 1]
  // Reuse one feature vector for the whole image, including full-resolution scans.
  const row = new Float32Array(FEATURES)
  const radii = [1, 3, 7, 15]
  return (p: number) => {
    const x = p % w, y = Math.floor(p / w)
    const v = gray[p]
    row[0] = v
    for (let k = 0; k < radii.length; k++) {
      const r = radii[k]
      const x0 = Math.max(0, x - r), x1 = Math.min(w, x + r + 1)
      const y0 = Math.max(0, y - r), y1 = Math.min(h, y + r + 1)
      const a = y0 * stride + x0, b = y0 * stride + x1
      const c = y1 * stride + x0, d = y1 * stride + x1
      const count = (x1 - x0) * (y1 - y0)
      const mean = (integral[d] - integral[b] - integral[c] + integral[a]) / count
      const dev = Math.sqrt(Math.max(0, (squares[d] - squares[b] - squares[c] + squares[a]) / count - mean * mean))
      row[1 + 3 * k] = mean - v
      row[2 + 3 * k] = dev
      row[3 + 3 * k] = (mean - v) / (dev + 4)
      // Local valley strength across the most responsive of four directions.
      const l = x0 - x, t = (y0 - y) * w, u = x1 - x - 1, f = (y1 - y - 1) * w
      row[13 + k] = Math.max(
        Math.min(gray[p + l], gray[p + u]), Math.min(gray[p + t], gray[p + f]),
        Math.min(gray[p + l + t], gray[p + u + f]), Math.min(gray[p + u + t], gray[p + l + f]),
      ) - v
    }
    let strongest = 0, total = 0
    const span = Math.min(8, x, y, w - 1 - x, h - 1 - y)
    for (let k = 0; k < directions.length; k++) {
      let evidence = 0
      for (let j = 1; j <= span; j++) {
        const i = j * directions[k]
        evidence += support[p - i] + support[p + i]
      }
      strongest = Math.max(strongest, evidence)
      total += evidence
    }
    row[17] = strongest / (2 * span + 1)
    row[18] = total / (8 * span + 1)
    row[19] = row[17] / (row[18] + 1)
    row[20] = row[17] / (row[8] + 1)
    return row
  }
}

// Scores are raw logits trained with stratified samples, not calibrated probabilities.
export function crackScores(raster: Raster, model: CrackModel) {
  if (model.schema !== 'surface-mlp-v1' || !model.hidden.length ||
      model.hidden.some(unit => unit.length !== FEATURES + 1) || model.output.length !== model.hidden.length + 1)
    throw Error('Invalid crack model')
  const features = extractor(raster)
  const scores = new Float32Array(raster.width * raster.height)
  for (let p = 0; p < scores.length; p++) {
    const row = features(p)
    let score = model.output[model.hidden.length]
    for (let i = 0; i < model.hidden.length; i++) {
      const unit = model.hidden[i]
      let z = unit[FEATURES]
      for (let j = 0; j < FEATURES; j++) z += unit[j] * row[j]
      if (z > 0) score += model.output[i] * z
    }
    scores[p] = score
  }
  return scores
}

// Keep coherent suggestions only and do not join pixels across row boundaries.
export function crackMask(scores: Float32Array, w: number, h: number, cutoff: number): Inspection {
  const mask = new Uint8Array(scores.length)
  const queue = new Uint32Array(scores.length)
  let regions = 0, marked = 0
  for (let p = 0; p < mask.length; p++) {
    if (mask[p] || scores[p] < cutoff) continue
    mask[p] = 2
    queue[0] = p
    let size = 1
    for (let i = 0; i < size; i++) {
      const q = queue[i], x = q % w
      for (let dy = -w; dy <= w; dy += w) {
        if (q + dy < 0 || q + dy >= w * h) continue
        for (let dx = x === 0 ? 0 : -1; dx <= (x === w - 1 ? 0 : 1); dx++) {
          const j = q + dy + dx
          if (!mask[j] && scores[j] >= cutoff) {
            mask[j] = 2
            queue[size++] = j
          }
        }
      }
    }
    if (size < 16) continue
    regions++
    marked += size
    for (let i = 0; i < size; i++) mask[queue[i]] = 1
  }
  for (let i = 0; i < mask.length; i++) if (mask[i] === 2) mask[i] = 0
  if (marked > 0.25 * mask.length) return { reason: 'texture' }
  return { reason: null, mask, regions }
}

// High-frequency texture is a failure mode for the hand-crafted baseline.
// This model sees textured examples in training, but still rejects saturation,
// blur, inadequate contrast and very small crops.
export function crackQuality(quality: Inspection) {
  return quality.reason === 'texture' ? null : quality.reason
}

export function inspectCracks(raster: Raster, model: CrackModel): Inspection {
  const reason = crackQuality(inspectSurface(raster))
  if (reason !== null) return { reason }
  return crackMask(crackScores(raster, model), raster.width, raster.height, model.cutoff)
}
