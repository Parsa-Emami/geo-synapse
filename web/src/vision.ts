// SPDX-License-Identifier: MIT
// The two spatial scales match the frozen ONNX evaluations.
export type Provider = 'webgpu' | 'wasm'
export type Scope = 'scene' | 'surface'
export type VisionRequest = { photo: ImageData; base: string; scope: Scope }
export type VisionResult = {
  overlay: ImageData; pixels: number; pavement: number; cracks: number; provider: Provider
}

// Prefer plain WASM to GPU emulation. Older Chromium exposed the flag directly.
export function useAccelerator(adapter: { info?: { isFallbackAdapter?: boolean; architecture?: string };
                                          isFallbackAdapter?: boolean } | null) {
  return !!adapter && !adapter.isFallbackAdapter && !adapter.info?.isFallbackAdapter &&
    !/swiftshader|llvmpipe/i.test(adapter.info?.architecture ?? '')
}

export function channels(pixels: Uint8ClampedArray) {
  const n = pixels.length / 4
  const out = new Float32Array(3*n)
  for (let i = 0; i < n; i++)
    for (let c = 0; c < 3; c++) out[c*n+i] = pixels[4*i+c]/255
  return out
}

export function gray(pixels: Uint8ClampedArray) {
  const out = new Float32Array(pixels.length / 4)
  for (let i = 0; i < out.length; i++) {
    const j = i*4
    out[i] = Math.round(.299*pixels[j] + .587*pixels[j+1] + .114*pixels[j+2])/255
  }
  return out
}

export function binary(values: unknown, edge: number, threshold: number) {
  if (!(values instanceof Float32Array) || values.length !== edge*edge ||
      !(threshold > 0 && threshold < 1)) throw Error('Unexpected output')
  return Uint8Array.from(values, p => {
    if (!(p >= 0 && p <= 1)) throw Error('Invalid probability')
    return Number(p >= threshold)
  })
}

// Lift coarse pavement to the 512 grid, then place each independent 256 tile.
// In surface mode the user, not the pavement network, identifies the crop as ground.
export function combine(walk: Uint8Array | null, tiles: Uint8Array[]) {
  if ((walk && walk.length !== 192*192) || tiles.length !== 4 ||
      tiles.some(t => t.length !== 256*256)) throw Error('Unexpected mask geometry')
  const mask = new Uint8Array(512*512)
  let pavement = 0, cracks = 0
  for (let y = 0; y < 512; y++) {
    for (let x = 0; x < 512; x++) {
      if (walk && !walk[Math.floor(y*192/512)*192+Math.floor(x*192/512)]) continue
      const crack = tiles[2*(y>>8)+(x>>8)][(y%256)*256+(x%256)]
      if (walk) pavement++
      if (crack) cracks++
      mask[y*512+x] = crack ? 2 : walk ? 1 : 0
    }
  }
  return { mask, pavement, cracks, pixels: mask.length }
}
