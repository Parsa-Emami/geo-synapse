// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { binary, channels, combine, gray, useAccelerator } from '../src/vision.ts'

test('browser packs RGB in channel-first order and normalizes grayscale', () => {
  const sample = new Uint8ClampedArray([255,0,0,255,0,255,0,255])
  assert.deepEqual([...channels(sample)], [1,0,0,1,0,0])
  assert.deepEqual([...gray(sample)].map(p => Math.round(p*255)), [76,150])
})
test('invalid or malformed model outputs fail closed', () => {
  for (const x of [NaN, Infinity, -1, 1.1]) assert.throws(() => binary(Float32Array.of(x), 1, .5))
  assert.throws(() => binary(Float32Array.of(.9), 2, .2))
  assert.equal(binary(Float32Array.of(.5), 1, .5)[0], 1)
})
test('quadrants are assembled top left to bottom right, then clipped to the predicted walkway', () => {
  const tiles = Array.from({length: 4}, (_, i) => {
    const tile = new Uint8Array(256*256)
    tile[i] = 1
    return tile
  })
  const manual = combine(null, tiles)
  assert.equal(manual.cracks, 4)
  assert.equal(manual.pavement, 0)
  for (const i of [0, 257, 512*256+2, 512*256+259]) assert.equal(manual.mask[i], 2)
  const walk = new Uint8Array(192*192)
  walk.fill(1, 192*96)
  const result = combine(walk, tiles)
  assert.equal(result.pavement, 512*256)
  assert.equal(result.cracks, 2)
  assert.equal(result.mask[257], 0)
  assert.equal(result.mask[512*256+3], 1)
  assert.throws(() => combine(walk, tiles.slice(1)))
})

test('software GPU adapters select WASM without attempting the larger runtime', () => {
  assert.equal(useAccelerator(null), false)
  assert.equal(useAccelerator({ isFallbackAdapter: true }), false)
  assert.equal(useAccelerator({ info: { isFallbackAdapter: true } }), false)
  assert.equal(useAccelerator({ info: { architecture: 'SwiftShader' } }), false)
  assert.equal(useAccelerator({ info: { isFallbackAdapter: false } }), true)
})
