// SPDX-License-Identifier: MIT
// Use exactly the same screening rules in the offline build and interactive refresh.
import { readFileSync, writeFileSync } from 'node:fs'
import { predict } from './src/sidewalk.ts'

const [source, output] = process.argv.slice(2)
const ways = JSON.parse(readFileSync(source, 'utf8'))
const candidates = predict(ways)
writeFileSync(output, JSON.stringify(candidates))
