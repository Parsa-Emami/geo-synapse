// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { inspectSurface, MAX_SIDE } from '../src/surface.ts'

function raster(pixel: (x: number, y: number) => number, width = 160, height = 128) {
  const data = new Uint8ClampedArray(width * height * 4)
  for (let i = 0; i < width * height; i++) {
    const v = pixel(i % width, Math.floor(i / width))
    data.set([v, v, v, 255], 4 * i)
  }
  return { width, height, data }
}

test('abstains on unusable or ambiguous photos and rejects malformed buffers', () => {
  const gray = () => 128
  assert.equal(inspectSurface(raster(gray, 63)).reason, 'small')
  assert.equal(inspectSurface(raster(() => 255)).reason, 'exposure')
  assert.equal(inspectSurface(raster(gray)).reason, 'contrast')
  assert.equal(inspectSurface(raster((x) => 80 + x)).reason, 'soft')
  assert.equal(inspectSurface(raster((x, y) => ((x + y) % 2 ? 40 : 210))).reason, 'texture')
  assert.throws(() => inspectSurface(raster(gray, MAX_SIDE + 1)), RangeError)
  assert.throws(() => inspectSurface({ ...raster(gray), width: 64 }), RangeError)
})

test('two separated thin valleys are localized without modifying the photo', () => {
  const photo = raster((x, y) => x === 25 || Math.abs(x - 90 - 0.23 * y) <= 2 ? 42 : 160)
  const original = photo.data.slice()
  const result = inspectSurface(photo)
  assert.equal(result.reason, null)
  assert.equal(result.regions, 2)
  assert.equal(result.mask[64 * photo.width + 25], 1)
  assert.equal(result.mask[64 * photo.width + 105], 1)
  assert.equal(result.mask[64 * photo.width + 60], 0)
  assert.deepEqual(photo.data, original)
})

test('a wavy diagonal valley is one region under an illumination gradient', () => {
  const photo = raster((x, y) => Math.abs(x - y - 5 * Math.sin(y / 16)) < 1.5 ? 30 : 95 + x / 2)
  const result = inspectSurface(photo)
  assert.equal(result.reason, null)
  assert.equal(result.regions, 1)
})

test('a single shadow edge, a broad dark patch and isolated specks produce no candidates', () => {
  const photo = raster((x, y) => {
    if (x > 30 && x < 80 && y > 30 && y < 90) return 55
    if (x % 25 === 0 && y % 25 === 0) return 40
    return x < 94 ? 120 : 180
  })
  const result = inspectSurface(photo)
  assert.equal(result.reason, null)
  assert.equal(result.regions, 0)
  assert.ok(result.mask.every((p) => !p))
})

test('a transparent cutout cannot be reported as a dark line', () => {
  const photo = raster((x) => x === 75 ? 0 : 128)
  for (let y = 0; y < photo.height; y++) photo.data[(y * photo.width + 75) * 4 + 3] = 0
  assert.equal(inspectSurface(photo).reason, 'exposure')
})
