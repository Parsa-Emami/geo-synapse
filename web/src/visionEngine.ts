// SPDX-License-Identifier: MIT
import { binary, channels, combine, gray, type Provider, type VisionRequest, type VisionResult } from './vision'
import walk from '../../docs/open-data/p6-model.json'
import fracture from '../../docs/open-data/fracture.json'

type Runtime = typeof import('onnxruntime-web')
type Session = import('onnxruntime-web').InferenceSession

async function verified(base: string, file: string, expected: string) {
  const url = new URL('models/' + file, base)
  if (url.origin !== self.location.origin) throw Error('Unexpected origin')
  const response = await fetch(url, { redirect: 'error', mode: 'same-origin' })
  if (!response.ok) throw Error('Model unavailable')
  const data = await response.arrayBuffer()
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', data))
  if (Array.from(digest, b => b.toString(16).padStart(2, '0')).join('') !== expected)
    throw Error('Model mismatch')
  return new Uint8Array(data)
}

async function infer(ort: Runtime, provider: Provider, { photo, base, scope }: VisionRequest): Promise<VisionResult> {
  const canvas = new OffscreenCanvas(photo.width, photo.height)
  canvas.getContext('2d')!.putImageData(photo, 0, 0)
  function resize(size: number) {
    const ctx = new OffscreenCanvas(size, size).getContext('2d', { willReadFrequently: true })!
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(canvas, 0, 0, size, size)
    return ctx
  }
  async function open(file: string, sha: string) {
    const bytes = await verified(base, file, sha)
    return ort.InferenceSession.create(bytes, { executionProviders: [provider], graphOptimizationLevel: 'all' })
  }
  async function run(session: Session, input: string, output: string, data: Float32Array,
                     size: number, threshold: number) {
    const t = new ort.Tensor('float32', data, [1, data.length/(size*size), size, size])
    const result = await session.run({ [input]: t })
    try {
      return binary(result[output].data, size, threshold)
    } finally {
      t.dispose()
      for (const value of Object.values(result)) value.dispose()
    }
  }
  let pavement = null
  if (scope === 'scene') {
    const session = await open('tehran-sidewalk.onnx', walk.sha256)
    try {
      const input = channels(resize(192).getImageData(0, 0, 192, 192).data)
      pavement = await run(session, 'rgb', 'walk', input, 192, walk.threshold)
    } finally { await session.release() }
  }
  const ctx = resize(512)
  const session = await open('fracture.onnx', fracture.sha256)
  const tiles = []
  try {
    for (let i = 0; i < 4; i++) {
      const input = gray(ctx.getImageData((i%2)*256, (i>>1)*256, 256, 256).data)
      tiles.push(await run(session, 'gray', 'crack', input, 256, fracture.threshold))
    }
  } finally { await session.release() }
  const { mask, ...stats } = combine(pavement, tiles)
  const { data, width, height } = photo
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const m = mask[Math.floor(y*512/height)*512 + Math.floor(x*512/width)]
      const offset = (y*width+x)*4
      if (m === 2) data.set([255, 112, 18, 255], offset)
      else if (m === 1) {
        data[offset] *= .65
        data[offset+1] = data[offset+1]*.65 + 82
        data[offset+2] = data[offset+2]*.65 + 73
      }
    }
  }
  return { ...stats, overlay: photo, provider }
}

export function start(ort: Runtime, wasm: string, provider: Provider) {
  ort.env.wasm.numThreads = 1
  ort.env.wasm.proxy = false
  ort.env.wasm.wasmPaths = { wasm: new URL(wasm, self.location.href).href }
  self.onmessage = async (e: MessageEvent<VisionRequest>) => {
    try {
      const result = await infer(ort, provider, e.data)
      self.postMessage(result, { transfer: [result.overlay.data.buffer] })
    } catch {
      self.postMessage(null)
    }
  }
}
