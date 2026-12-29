// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import { mapChanges, exportChanges } from '../src/mapChanges.ts'
import type { Target } from '../src/tehran.ts'

const marker = (id: number): Target => ({
  id: 'absent-' + id, lat: 35.7, lon: 51.3 + id / 1000, kind: 'absent', district: 5,
  priority: 10, evidence: ['sidewalk=no'], ways: [id],
})
const old = { timestamp: '2025-01-02T00:00:00Z', sha256: 'a'.repeat(64),
  candidates: [marker(1), marker(2), marker(3)] }
const city = { timestamp: '2025-05-02T00:00:00Z', sha256: 'b'.repeat(64),
  candidates: [{ ...marker(1), priority: 77 }, { ...marker(2), lat: 35.701 }, marker(9)] }

test('screening diff separates changed positions from score churn, additions and removals', () => {
  const data = mapChanges(old, city).data!
  assert.deepEqual(data.rows.map(r => [r.id, r.change]), [
    ['absent-2', 'revised'], ['absent-9', 'added'], ['absent-3', 'removed'],
  ])
  const report = exportChanges(data)
  assert.deepEqual(report.features[2].geometry.coordinates, [marker(3).lon, marker(3).lat])
  assert.equal(report.features[2].properties.after, null)
  assert.equal(report.features[0].properties.position_only, true)
  assert.equal(report.features[0].properties.offset_m, 111)
  assert.equal(report.features[0].properties.before!.lat, 35.7)
  assert.ok(report.features.every(f => !f.properties.verified))
  assert.equal(report.to_sha256, city.sha256)
  assert.equal(report.from_sha256, old.sha256)
})

test('no change claim from an identical, missing, reversed or ambiguous source epoch', () => {
  for (const timestamp of [old.timestamp, '2024-01-01T00:00:00Z', 'invalid'])
    assert.ok(mapChanges(old, { ...city, timestamp }).error)
  assert.ok(mapChanges(old, { ...city, sha256: old.sha256 }).error)
  assert.ok(mapChanges(old, { ...city, candidates: [marker(1), marker(1)] }).error)
  const same = mapChanges(old, { ...city, candidates: old.candidates })
  assert.deepEqual(same.data?.rows, [])
})

test('overpass uses the same bounded circle on both sides and only a newer timestamp', () => {
  const live = { timestamp: '2025-05-02T12:00:00Z', lon: 51.3, lat: 35.7, radius: 300,
    ways: [], candidates: [marker(1), marker(8)] }
  assert.ok(mapChanges(old, city, { ...live, timestamp: city.timestamp }).error)
  const data = mapChanges(old, city, live).data!
  assert.equal(data.before_count, 2)
  assert.equal(data.after_count, 1)
  assert.deepEqual(data.rows.map(r => r.id), ['absent-2'])
  assert.equal(data.from, city.timestamp)
  assert.equal(data.to_sha256, null)
  assert.deepEqual(data.scope, { center: [51.3, 35.7], radius_m: 300 })
})

test('the archived Tehran baseline has provenance, unique IDs and no scores from a later model', () => {
  const input = new URL('../../docs/open-data/tehran-baseline.json', import.meta.url)
  const archive = JSON.parse(readFileSync(input, 'utf8'))
  assert.equal(archive.timestamp, '2026-01-01T21:21:30Z')
  assert.equal(archive.sha256, 'd2f0d6b5ff0ade58aaeb40ac0a7c78886cbf8eb905c22bba08ca5a17d838df2f')
  assert.match(archive.attribution, /OpenStreetMap contributors/)
  assert.equal(archive.candidates.length, 202)
  assert.equal(new Set(archive.candidates.map((r: Target) => r.id)).size, 202)
  assert.ok(archive.candidates.every((r: Target) => !('linkScore' in r) && !('priority' in r)))
})

test('only changed evidence at the same position counts as a non-spatial revision', () => {
  const current = { ...city, candidates: [{ ...marker(1), evidence: ['sidewalk:both=no'] }] }
  const revision = mapChanges(old, current).data!.rows[0]
  assert.equal(revision.change, 'revised')
  assert.equal(revision.position_only, false)
  assert.equal(revision.offset_m, 0)
})
