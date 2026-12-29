// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { test } from 'node:test'
import { crackMask, inspectCracks } from '../src/crack.ts'
import model from '../src/crack-model.json' with { type: 'json' }

function raster(background: number, line?: number) {
  const width = 256, height = 128
  const data = new Uint8ClampedArray(width * height * 4)
  for (let p = 0; p < width * height; p++) {
    const v = (p % width === 105 || p % width === 106) ? line ?? background : background
    data.set([v, v, v, 255], p * 4)
  }
  return {width, height, data}
}

test('the deployed model marks a synthetic thin valley and retains quality controls', () => {
  const image = raster(160, 40)
  const original = image.data.slice()
  const result = inspectCracks(image, model)
  assert.equal(result.reason, null)
  assert.equal(result.regions, 1)
  assert.equal(result.mask[105 + 20 * image.width], 1)
  assert.equal(result.mask[30 + 20 * image.width], 0)
  assert.deepEqual(image.data, original)
  assert.equal(inspectCracks(raster(128), model).reason, 'contrast')
  assert.equal(inspectCracks(raster(255), model).reason, 'exposure')
  assert.throws(() => inspectCracks(image, { ...model, hidden: [] }), /Invalid crack model/)
})

test('filter does not merge separate edge specks across adjacent rows', () => {
  const scores = new Float32Array(32 * 16)
  scores.fill(2, 24, 40)
  const result = crackMask(scores, 32, 16, 1)
  assert.equal(result.reason, null)
  assert.equal(result.regions, 0)
  assert.equal(result.mask.reduce((a, b) => a + b), 0)
  assert.equal(crackMask(scores.fill(2), 32, 16, 1).reason, 'texture')
})

test('evaluation is tied to deployed bytes and includes abstentions as empty masks', () => {
  const file = readFileSync(new URL('../src/crack-model.json', import.meta.url))
  const report = JSON.parse(readFileSync(new URL('../../docs/open-data/crack-results.json', import.meta.url), 'utf8'))
  assert.equal(createHash('sha256').update(file).digest('hex'), report.weights_sha256)
  assert.equal(report.cutoff, model.cutoff)
  assert.equal(report.test_rows.length, 20)
  const ids = new Set<string>()
  for (const row of report.test_rows) {
    ids.add(row.id)
    assert.ok(['20220820', 'sidewalk'].includes(row.group))
    assert.equal(row.mlp.tp + row.mlp.fn, row.baseline.tp + row.baseline.fn)
  }
  assert.equal(ids.size, 20)
  for (const method of ['mlp', 'baseline']) {
    const totals = report.all[method]
    for (const key of ['tp', 'fp', 'fn', 'abstained']) {
      assert.equal(totals[key], report.test_rows.reduce(
        (sum: number, row: Record<string, Record<string, number>>) => sum + row[method][key], 0))
    }
    assert.equal(totals.f1, +(2 * totals.tp / (2 * totals.tp + totals.fp + totals.fn)).toFixed(6))
  }
})
