// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { stroke, sampled, runs } from '../src/drawing.ts'

test('brush fills segments without wrapping at edges and skips unknown pixels', () => {
  const labels = new Uint8Array(18).fill(255)
  stroke(labels, 6, {x:0,y:0}, {x:5,y:0}, 0, 1)
  stroke(labels, 6, {x:5,y:2}, {x:5,y:2}, 1, 0)
  stroke(labels, 6, {x:1,y:0}, {x:3,y:0}, 0, 255)
  assert.deepEqual(runs(labels, 6), [[0,0,1,1],[0,4,2,1],[1,5,1,0],[2,4,2,0]])
  assert.throws(() => runs(labels, 4))
  labels[3] = 17
  assert.throws(() => runs(labels, 6))
})
test('a single unsampled mark cannot be submitted as a reference', () => {
  const mask = new Uint8Array(384*384).fill(255)
  mask[0] = 1
  assert.equal(sampled(mask, 384), false)
  mask[385] = 0
  assert.equal(sampled(mask, 384), true)
})
