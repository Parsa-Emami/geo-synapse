// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { catalogue, directory, exportCoverage, linePhotos, type MetroData, type Photo } from '../src/metro.ts'

const read = (name: string) => JSON.parse(readFileSync(new URL('../../docs/open-data/' + name + '.json',
  import.meta.url), 'utf8'))
const network: MetroData = read('metro')
const base: Photo[] = read('metro-photos').photos
const links = read('metro-stop-links')
const extra = read('metro-extra').photos

test('original 26 reviewed photographs resolve to 30 service stops, never to the whole line', () => {
  const index = catalogue(network, base, links, [])
  assert.equal(index.photoCount, 26)
  assert.equal(index.rows.length, 165)
  assert.equal(index.rows.filter(r => r.photos.length).length, 30)
  const ids = (line: string, ordinal: number) => index.byLine.get(line)![ordinal - 1].photos.map(p => p.id)
  assert.deepEqual(ids('3', 15), [164557084, 157701821])
  assert.deepEqual(ids('3', 15), ids('6', 14))
  assert.deepEqual(ids('3', 16), [83261390])
  assert.deepEqual(ids('4', 10), [83261390])
  assert.deepEqual(ids('5', 11), ids('5H', 1))
  assert.deepEqual(ids('1', 1), [])
  assert.deepEqual(ids('1P', 4), [141580748])
  assert.deepEqual(ids('4A', 2), [107722058])
})

test('all extra photographs require explicit in-range membership and unique image identifiers', () => {
  const index = catalogue(network, base, links, extra)
  assert.equal(index.photoCount, base.length + extra.length)
  for (const line of network.lines) {
    const rows = index.byLine.get(line.id)!
    assert.deepEqual(rows.map(r => r.station), line.stations)
    const photos = linePhotos(rows)
    assert.equal(photos.length, [...base, ...extra].filter(p => p.lines.includes(line.id)).length)
    assert.ok(photos.every((p, i) => i === 0 || (photos[i - 1].captured || '') >= (p.captured || '')))
    for (const row of rows) for (const p of row.photos) {
      const mapping = links[p.id] ?? extra.find(e => e.id === p.id).stops
      assert.equal(mapping[line.id], row.ordinal)
    }
  }
  const sample = { ...base[0], id: 1, lines: ['1'], stops: { '1': 1 } }
  for (const stops of [{}, { '1': 0 }, { '1': 1.5 }, { '1': 1000 }, { '1': 1, '2': 1 }, { X: 1 }]) {
    assert.throws(() => catalogue(network, base, links, [{ ...sample, stops }]))
  }
  assert.throws(() => catalogue(network, base, links, [sample, sample]))
  assert.throws(() => catalogue(network, base, {}, []))
})

test('directory finds Persian aliases and excludes unlinked city street photos', () => {
  const index = catalogue(network, base, links, [])
  const missing = directory(index.rows, '', 'missing').entries
  const covered = directory(index.rows, '', 'covered').entries
  assert.equal(covered.length + missing.length, index.rows.length)
  assert.ok(missing.every(r => r.photos.length === 0))
  assert.deepEqual(directory(index.rows, 'تئاترشهر', 'all').entries.map(r => r.stop.line.id), ['3', '4'])
  assert.equal(directory(index.rows, 'ميدان وليعصر', 'covered').entries.length, 2)
  assert.equal(directory(index.rows, 'تئاتر شهر', 'missing').entries.length, 0)
  assert.equal(directory(index.rows, 'قلهک', 'all').entries.length, 1)
  assert.throws(() => catalogue(network, base, links, [{ ...read('tehran-streets').photos[0], stops: {} }]))
})

test('coverage export includes every stop once and preserves unknown as unknown', () => {
  const index = catalogue(network, base, links, extra)
  const data = exportCoverage(network, index)
  assert.equal(data.snapshot_utc, network.timestamp)
  assert.equal(data.attribution, network.attribution)
  assert.equal(new Set(data.features.map(f => f.id)).size, index.rows.length)
  for (const [i, f] of data.features.entries()) {
    const { station, photos } = index.rows[i]
    assert.deepEqual(f.geometry.coordinates, [station.lon, station.lat])
    assert.equal(f.properties.current_condition, null)
    assert.equal(f.properties.photo_count, photos.length)
    const nearby = photos.map(p => p.category === 'street' || p.nearby === true)
    assert.equal(f.properties.nearby_only, nearby.length > 0 && nearby.every(Boolean))
    assert.deepEqual(f.properties.photos.map(p => p.nearby), nearby)
    assert.equal(f.properties.latest_capture, photos[0]?.captured ?? null)
    assert.equal(f.properties.coverage, photos.length ? 'archive' : 'unknown')
    assert.deepEqual(f.properties.photos.map(p => p.page), photos.map(p => p.page))
    assert.deepEqual(f.properties.photos.map(p => p.source), photos.map(p => p.source || 'ویکی‌انبار'))
  }
})

test('a separately credited archive keeps its timestamp and never moves a stop to the camera position', () => {
  const entry = {
    ...base[0], id: 42, lines: ['1'], stops: { '1': 1 },
    source: 'Test archive', page: 'https://example.org/item', lat: 35.8, lon: 51.4,
    captured: '2020-01-03', captured_at: '2020-01-03T12:00:00+03:30',
  }
  const index = catalogue(network, [], {}, [entry])
  const { features } = exportCoverage(network, index)
  assert.equal(features[0].properties.photos[0].source, entry.source)
  assert.equal(features[0].properties.photos[0].captured_at, entry.captured_at)
  assert.notDeepEqual(features[0].geometry.coordinates, [entry.lon, entry.lat])
  assert.equal(features.filter(f => f.properties.photo_count).length, 1)
})

test('a publication day is never used as a capture day or evidence of recency', () => {
  const item = {
    ...base[0], id: 42, lines: ['1'], stops: { '1': 1 },
    captured: null, date_basis: 'publication', published: '2026-09-01',
  }
  const older = { ...item, id: 43, published: '2025-01-01' }
  const archive = catalogue(network, [], {}, [older, item])
  const exported = exportCoverage(network, archive).features[0].properties
  assert.equal(exported.latest_capture, null)
  assert.deepEqual(exported.photos.map(p => p.published), [item.published, older.published])
  assert.ok(exported.photos.every(p => p.captured === null))
  const dated = { ...item, id: 44, captured: '2010-01-01', date_basis: 'source' }
  const mixed = catalogue(network, [], {}, [item, dated, older])
  assert.equal(exportCoverage(network, mixed).features[0].properties.latest_capture, dated.captured)
  assert.throws(() => catalogue(network, [], {}, [{ ...item, published: undefined }]))
  assert.throws(() => catalogue(network, [], {}, [{ ...item, date_basis: 'exif' }]))
})

test('capture window is inclusive, excludes mere publications and keeps the complete archive for export', () => {
  const entry = { ...base[0], id: 41, lines: ['3', '4'], stops: { '3': 16, '4': 10 }, captured: '2026-01-01' }
  const old = { ...entry, id: 42, captured: '2025-12-31', published: '2026-02-01' }
  const undated = {
    ...entry, id: 43, lines: ['1'], stops: { '1': 1 }, station: 'تجریش',
    captured: null, date_basis: 'publication', published: '2026-03-01',
  }
  const index = catalogue(network, [], {}, [entry, old, undated])
  const before = exportCoverage(network, index)
  const hit = directory(index.rows, 'تئاترشهر', 'covered', '2026-01-01')
  assert.equal(hit.entries.length, 2)
  assert.equal(hit.unique, 1)
  assert.equal(hit.covered, 2)
  assert.equal(hit.missing, 0)
  assert.ok(hit.entries.every(e => e.photos.length === 1 && e.photos[0].id === entry.id))
  const gaps = directory(index.rows, '', 'missing', '2026-01-01')
  assert.equal(gaps.missing, index.rows.length - 2)
  assert.equal(gaps.entries.length, gaps.missing)
  assert.ok(gaps.entries.some(r => r.stop.station.name === 'تجریش' && !r.photos.length))
  assert.equal(directory(index.rows, '', 'covered', '2026-01-02').entries.length, 0)
  assert.equal(directory(index.rows, '', 'all').unique, 3)
  assert.equal(directory(index.rows, '', 'all', '2026-01-02').entries.length, index.rows.length)
  assert.deepEqual(exportCoverage(network, index), before)
})

test('a dated park overview does not imply an image of the station itself', () => {
  const index = catalogue(network, base, links, extra)
  const row = directory(index.rows, 'بوستان گفتگو', 'covered', '2026-01-01').entries[0]
  const photo = row.photos.find(p => p.id === 195045080)
  assert.equal(photo?.nearby, true)
  const result = exportCoverage(network, index).features.find(f => f.id === '7/5')!
  assert.equal(result.properties.photos.find(p => p.id === photo!.id)?.nearby, true)
  assert.equal(result.properties.nearby_only, false)
})
