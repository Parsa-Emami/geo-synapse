// SPDX-License-Identifier: MIT
// One public preview on stdin as raw, unmodified RGBA bytes. No network or paths.
import { readFileSync } from 'node:fs'
import { inspectCracks } from '../web/src/crack.ts'
import model from '../web/src/crack-model.json' with { type: 'json' }

const [width, height] = process.argv.slice(2).map(Number)
const data = new Uint8ClampedArray(readFileSync(0))
const result = inspectCracks({width, height, data}, model)
if (result.reason) console.log(JSON.stringify({reason: result.reason}))
else console.log(JSON.stringify({reason: null, mask: Buffer.from(result.mask).toString('base64')}))
