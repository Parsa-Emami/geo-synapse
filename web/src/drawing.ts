// SPDX-License-Identifier: MIT
export type Ink = 0 | 1 | 255
export type Pixel = { x: number; y: number }

// Write exact labels, independent of canvas antialiasing and browser pixel ratio.
export function stroke(labels: Uint8Array, width: number, a: Pixel, b: Pixel, radius: number, ink: Ink) {
  const height = labels.length / width
  const steps = Math.max(1, Math.abs(a.x-b.x), Math.abs(a.y-b.y))
  for (let i = 0; i <= steps; i++) {
    const x = Math.round(a.x+(b.x-a.x)*i/steps)
    const y = Math.round(a.y+(b.y-a.y)*i/steps)
    for (let row = Math.max(0, y-radius); row <= Math.min(height-1, y+radius); row++) {
      const dx = Math.floor(Math.sqrt(radius*radius-(row-y)**2))
      labels.fill(ink, row*width+Math.max(x-dx, 0), row*width+Math.min(width, x+dx+1))
    }
  }
}

export function runs(labels: Uint8Array, width: number) {
  const result: number[][] = []
  if (!Number.isInteger(width) || width < 1 || labels.length % width) throw Error('Invalid dimensions')
  for (let start = 0; start < labels.length;) {
    const ink = labels[start], x = start % width
    const end = start + width - x
    let j = start+1
    while (j < end && labels[j] === ink) j++
    if (ink !== 255) {
      if (ink !== 1 && ink !== 0) throw Error('Unknown label')
      result.push([Math.floor(start/width), x, j-start, ink])
    }
    start = j
  }
  return result
}

// A tiny brush mark can vanish when the human reference is sampled at model scale.
export function sampled(labels: Uint8Array, width: number) {
  const height = labels.length/width
  for (let y = 0; y < 192; y++) {
    const row = Math.floor((y+.5)*height/192)
    for (let x = 0; x < 192; x++)
      if (labels[row*width+Math.floor((x+.5)*width/192)] !== 255) return true
  }
  return false
}
