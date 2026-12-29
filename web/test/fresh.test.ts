// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import { test, type TestContext } from 'node:test'
import { refresh } from '../src/fresh.ts'

const lat = 35.7012551, lon = 51.4052694
const request = () => refresh(lat, lon, new AbortController().signal)
const timestamp = '2024-07-01T00:00:00Z'
const osm3s = { timestamp_osm_base: timestamp }
const segment = {
  type: 'way', id: 1, nodes: [2, 3], tags: { highway: 'footway', smoothness: 'bad' },
  geometry: [{ lat, lon }, { lat: lat + 0.0001, lon }],
}

// Never contact the public service from automation.
let now = Date.now()
function mockFetch(t: TestContext, callback: typeof fetch) {
  now += 180_000
  t.mock.method(Date, 'now', () => now)
  return t.mock.method(globalThis, 'fetch', callback)
}

test('one bounded POST, complete ways, prediction restricted to the review circle', async t => {
  const halo = {
    ...segment, id: 4, nodes: [5, 6],
    geometry: [{ lat: lat + 0.0029, lon }, { lat: lat + 0.0035, lon }],
  }
  const road = {
    type: 'way', id: 7, nodes: [8, 9], tags: { highway: 'residential' },
    geometry: [{ lat, lon: lon + 0.001 }, { lat: lat + 0.0001, lon: lon + 0.001 }],
  }
  const fetch = mockFetch(t, async () => Response.json({ osm3s, elements: [segment, halo, road] }))
  const result = await request()
  assert.equal(result.radius, 300)
  assert.equal(result.timestamp, timestamp)
  assert.deepEqual(result.ways, [segment, halo, road])
  assert.deepEqual(result.candidates.map(p => [p.kind, p.ways]), [['rough', [1]]])
  const [endpoint, options] = fetch.mock.calls[0].arguments
  assert.equal(endpoint, 'https://overpass.private.coffee/api/interpreter')
  assert.equal(options!.method, 'POST')
  assert.equal(options!.credentials, 'omit')
  assert.equal(options!.referrerPolicy, 'no-referrer')
  assert.equal(options!.redirect, 'error')
  assert.equal(options!.cache, 'no-store')
  const query = (options!.body as URLSearchParams).get('data')!
  assert.ok(query.endsWith('way["highway"](around:360,35.70126,51.40527);out body geom;'))
  await assert.rejects(request(), /ثانیه/)
  assert.equal(fetch.mock.callCount(), 1)
})

test('empty valid result is distinguishable from a provider error', async t => {
  mockFetch(t, async () => Response.json({ osm3s, elements: [] }))
  assert.deepEqual(await request(), { timestamp, radius: 300, ways: [], candidates: [] })
})

test('boundary selection uses the same local projection as the map overlay', async t => {
  const elements = [299.8, 300.2].map((metres, i) => {
    const y = lat + metres / 111_000
    return { ...segment, id: i + 1, nodes: [i * 2 + 1, i * 2 + 2],
      geometry: [{ lat: y, lon: lon - 0.0001 }, { lat: y, lon: lon + 0.0001 }] }
  })
  mockFetch(t, async () => Response.json({ osm3s, elements }))
  assert.deepEqual((await request()).candidates.map(c => c.ways), [[1]])
})

test('aborted or invalid centers never send coordinates', async t => {
  const fetch = mockFetch(t, async () => { throw new Error() })
  await assert.rejects(refresh(lat, lon, AbortSignal.abort()), { name: 'AbortError' })
  for (const [y, x] of [[0, 0], [NaN, lon], [lat, Infinity], [lon, lat]]) {
    await assert.rejects(refresh(y, x, new AbortController().signal), /تهران/)
  }
  assert.equal(fetch.mock.callCount(), 0)
})

test('rejection of partial, malformed, inconsistent or undated data is atomic', async t => {
  let body: unknown
  mockFetch(t, async () => Response.json(body))
  for (body of [
    { elements: [] },
    { osm3s, elements: [segment], remark: 'runtime error' },
    { osm3s: { timestamp_osm_base: '2024-02-31T10:00:00Z' }, elements: [] },
    { osm3s: { timestamp_osm_base: '2099-10-01T10:00:00Z' }, elements: [] },
    { osm3s, elements: [segment, segment] },
    { osm3s, elements: [segment, { ...segment, id: 4, nodes: [3, 5] }] },
    { osm3s, elements: [segment, { ...segment, id: 6, geometry: [null, null] }] },
    { osm3s, elements: [{ ...segment, geometry: [{ lat: 99, lon }, { lat, lon }] }] },
    { osm3s, elements: [{ ...segment, tags: { highway: 'footway', smoothness: 7 } }] },
    { osm3s, elements: [{ ...segment, nodes: [2, 3, 4] }] },
    { osm3s, elements: [{ ...segment, id: Number.MAX_SAFE_INTEGER + 1 }] },
  ]) {
    now += 31_000
    await assert.rejects(request(), /نامعتبر/)
  }
})

test('size cap also applies when compressed transfer size understates the decoded size', async t => {
  mockFetch(t, async () => new Response(' '.repeat(4 * 1024 * 1024 + 1),
    { headers: { 'content-length': '1000' } }))
  await assert.rejects(request(), /حجم/)
})

test('no automatic retries and rate limits survive a failed call', async t => {
  const fetch = mockFetch(t, async () => new Response('', {
    status: 429, headers: { 'retry-after': '90' },
  }))
  await assert.rejects(request(), /ظرفیت/)
  now += 45_000
  await assert.rejects(request(), /ثانیه/)
  assert.equal(fetch.mock.callCount(), 1)
})

test('caller cancellation takes precedence over service errors', async t => {
  const controller = new AbortController()
  mockFetch(t, async (_, init) => {
    controller.abort()
    init!.signal!.throwIfAborted()
    throw new Error()
  })
  await assert.rejects(refresh(lat, lon, controller.signal), { name: 'AbortError' })
})

test('provider outage and timeout are actionable, not zero candidates', async t => {
  mockFetch(t, async () => new Response('', { status: 503 }))
  await assert.rejects(request(), /در دسترس نیست/)
  now += 31_000
  t.mock.method(AbortSignal, 'timeout', () => AbortSignal.abort())
  await assert.rejects(request(), /زمان دریافت/)
})

test('only a separate explicit request sends a pin to the second provider', async t => {
  const fetch = mockFetch(t, async () => new Response('', { status: 504 }))
  await assert.rejects(request(), /در دسترس نیست/)
  assert.equal(fetch.mock.callCount(), 1)
  const signal = new AbortController().signal
  await assert.rejects(refresh(lat, lon, signal, 'Overpass-API.de'), /در دسترس نیست/)
  assert.equal(fetch.mock.calls[1].arguments[0], 'https://overpass-api.de/api/interpreter')
  await assert.rejects(refresh(lat, lon, signal, 'Overpass-API.de'), /ثانیه/)
  await assert.rejects(request(), /ثانیه/)
  await assert.rejects(refresh(lat, lon, signal, 'untrusted' as never), /نامعتبر/)
  assert.equal(fetch.mock.callCount(), 2)
})
