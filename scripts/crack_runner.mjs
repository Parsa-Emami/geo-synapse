// SPDX-License-Identifier: MIT
// Offline bridge for scripts.train_crack. The deployed TypeScript code supplies
// both training features and the exact masks compared against publisher labels.
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { FEATURES, extractor, crackScores, crackMask, crackQuality, inspectCracks } from '../web/src/crack.ts'
import { inspectSurface } from '../web/src/surface.ts'

const [phase, directory] = process.argv.slice(2)
const read = name => readFileSync(join(directory, name))
const model = phase === 'train' ? null : JSON.parse(read('model.json'))
const results = []
for (const {id, width, height, split} of JSON.parse(read('cases.json'))) {
  if (split !== phase) continue
  const image = {width, height, data: new Uint8ClampedArray(read(id + '.rgba'))}
  if (phase === 'train') {
    const feature = extractor(image)
    const indices = read(id + '.idx')
    const matrix = new Float32Array(FEATURES * indices.length / 4)
    for (let i = 0; i < indices.length / 4; i++)
      matrix.set(feature(indices.readUInt32LE(i * 4)), i * FEATURES)
    writeFileSync(join(directory, id + '.f32'), matrix)
    continue
  }

  const target = read(id + '.labels')
  const measure = (result) => {
    let tp = 0, fp = 0, fn = 0
    for (let i = 0; i < target.length; i++) {
      const hit = result.mask?.[i] === 1
      if (target[i]) hit ? tp++ : fn++
      else if (hit) fp++
    }
    return {tp, fp, fn, abstained: Number(result.reason !== null)}
  }
  const baseline = inspectSurface(image)
  if (phase === 'tune') {
    const scores = crackQuality(baseline) === null ? crackScores(image, model) : null
    for (let step = -6; step <= 20; step++) {
      const cutoff = step / 4
      const result = scores ? crackMask(scores, width, height, cutoff) : baseline
      results.push({id, cutoff, ...measure(result)})
    }
  } else if (phase === 'test') {
    results.push({id, baseline: measure(baseline), mlp: measure(inspectCracks(image, model))})
  } else throw Error('Unknown phase')
}
console.log(JSON.stringify(results))
