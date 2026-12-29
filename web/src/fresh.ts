// SPDX-License-Identifier: MIT
import { predict, type Way, type Candidate } from './sidewalk.ts'
import { distance } from './tehran.ts'

const radius = 300
const maxBytes = 4 * 1024 * 1024
export const sources = {
  'Private.coffee': 'https://overpass.private.coffee/api/interpreter',
  'Overpass-API.de': 'https://overpass-api.de/api/interpreter',
} as const
export type Source = keyof typeof sources
const nextAllowed: Record<Source, number> = { 'Private.coffee': 0, 'Overpass-API.de': 0 }

class CheckError extends Error {}
const invalid = 'پاسخ نقشه ناقص یا نامعتبر بود. کمی بعد دوباره بررسی کنید.'
const tooLarge = 'حجم داده از حد مجاز گذشت. نقطه‌ای در محدوده‌ای خلوت‌تر انتخاب کنید.'

function query(lat: number, lon: number) {
  // Request whole ways, with extra context for junctions just outside the review circle.
  const around = `(around:${radius + 60},${lat.toFixed(5)},${lon.toFixed(5)})`
  // Road geometry also matters when deciding whether opposing ends form a candidate.
  return `[out:json][timeout:15][maxsize:33554432];way["highway"]${around};out body geom;`
}

async function readBody(response: Response): Promise<unknown> {
  if (!response.body) throw new CheckError(invalid)
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let bytes = 0
  let text = ''
  try {
    if (Number(response.headers.get('content-length')) > maxBytes) throw new CheckError(tooLarge)
    // Count decoded transport bytes even if the server compresses or streams the response.
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      bytes += value.byteLength
      if (bytes > maxBytes) throw new CheckError(tooLarge)
      text += decoder.decode(value, { stream: true })
    }
    return JSON.parse(text + decoder.decode())
  } catch (error) {
    void reader.cancel().catch(() => {})
    throw error instanceof CheckError ? error : new CheckError(invalid)
  } finally {
    reader.releaseLock()
  }
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function id(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0
}

function way(value: unknown): value is Way {
  if (!record(value) || value.type !== 'way' || !id(value.id)) return false
  const { tags, nodes, geometry } = value
  return record(tags) && typeof tags.highway === 'string' && tags.highway.length > 0 &&
    Object.values(tags).every(tag => typeof tag === 'string') &&
    Array.isArray(nodes) && nodes.length >= 2 && nodes.every(id) &&
    Array.isArray(geometry) && nodes.length === geometry.length &&
    geometry.every(p => record(p) &&
      typeof p.lat === 'number' && Math.abs(p.lat) <= 90 &&
      typeof p.lon === 'number' && Math.abs(p.lon) <= 180)
}

function parse(payload: unknown) {
  // Overpass may report timeouts or memory exhaustion alongside partial results in HTTP 200.
  if (!record(payload) || 'remark' in payload || !record(payload.osm3s) ||
      !Array.isArray(payload.elements)) throw new CheckError(invalid)
  const timestamp = payload.osm3s.timestamp_osm_base
  if (typeof timestamp !== 'string' || !/^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(timestamp) ||
      !Number.isFinite(Date.parse(timestamp)) || Date.parse(timestamp) > Date.now() + 300_000 ||
      new Date(timestamp).toISOString() !== timestamp.slice(0, -1) + '.000Z') {
    throw new CheckError(invalid)
  }
  const ways: Way[] = []
  const seen = new Set<number>()
  const nodes = new Map<number, Way['geometry'][number]>()
  for (const item of payload.elements) {
    if (!way(item) || seen.has(item.id)) throw new CheckError(invalid)
    seen.add(item.id)
    item.nodes.forEach((key, i) => {
      const old = nodes.get(key)
      const point = item.geometry[i]
      if (old && (old.lat !== point.lat || old.lon !== point.lon)) throw new CheckError(invalid)
      nodes.set(key, point)
    })
    ways.push(item)
  }
  return { ways, timestamp }
}

export async function refresh(lat: number, lon: number, signal: AbortSignal,
                              source: Source = 'Private.coffee'): Promise<{
  timestamp: string
  ways: Way[]
  candidates: Candidate[]
  radius: number
}> {
  signal.throwIfAborted()
  if (!(lat >= 35.35 && lat <= 36.05 && lon >= 50.8 && lon <= 51.95) ||
      !Number.isFinite(lat) || !Number.isFinite(lon)) {
    throw new CheckError('نقطه‌ای در محدودهٔ تهران انتخاب کنید.')
  }
  if (!Object.hasOwn(sources, source)) throw new CheckError('سرویس نامعتبر است.')
  const wait = Math.ceil((nextAllowed[source] - Date.now()) / 1000)
  if (wait > 0) throw new CheckError(`برای بررسی دوباره ${wait.toLocaleString('fa-IR')} ثانیه صبر کنید.`)
  nextAllowed[source] = Date.now() + 30_000
  const timeout = AbortSignal.timeout(22_000)
  try {
    const response = await fetch(sources[source], {
      method: 'POST',
      body: new URLSearchParams({ data: query(lat, lon) }),
      credentials: 'omit',
      redirect: 'error',
      referrerPolicy: 'no-referrer',
      cache: 'no-store',
      signal: AbortSignal.any([signal, timeout]),
    })
    if (response.status !== 200) {
      void response.body?.cancel().catch(() => {})
      if (response.status === 429) {
        const delay = Number(response.headers.get('retry-after'))
        if (Number.isSafeInteger(delay) && delay > 30) nextAllowed[source] = Date.now() + delay * 1000
        throw new CheckError('ظرفیت درخواست‌ها پر شده است. کمی بعد دوباره بررسی کنید.')
      }
      throw new CheckError('سرویس نقشه در دسترس نیست. می‌توانید سرویس دیگری را انتخاب کنید.')
    }
    const { ways, timestamp } = parse(await readBody(response))
    signal.throwIfAborted()
    // Match the circle used to replace existing markers, including its boundary.
    const center = { lat, lon }
    const candidates = predict(ways).filter(p => distance(p, center) <= radius)
    return { timestamp, ways, candidates, radius }
  } catch (error) {
    signal.throwIfAborted()
    if (timeout.aborted) throw new CheckError('زمان دریافت تمام شد. کمی بعد دوباره بررسی کنید.')
    if (error instanceof CheckError) throw error
    throw new CheckError('دریافت داده ممکن نشد. اتصال اینترنت را بررسی کنید.')
  }
}
