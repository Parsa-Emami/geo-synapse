// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { paired } from '../src/paired.ts'

test('missing answers are excluded only from the paired denominator', () => {
  assert.deepEqual(
    paired([
      [1, null],
      [null, 2],
      [undefined, 4],
      [3, 2],
      [1, 4],
    ]),
    { first: 3, second: 4, shared: 2, mad: 2, delta: 1 },
  )
  assert.deepEqual(
    paired([
      [null, 2],
      [4, undefined],
    ]),
    { first: 1, second: 1, shared: 0, mad: null, delta: null },
  )
})
test('switching sides changes only direction and marginal coverage', () => {
  const a = paired([
      [2, 4],
      [5, 4],
      [5, null],
    ]),
    b = paired([
      [4, 2],
      [4, 5],
      [null, 5],
    ])
  assert.deepEqual(a, { ...b, first: b.second, second: b.first, delta: -b.delta! })
  assert.equal(paired([[5, 5]]).delta, 0)
})
