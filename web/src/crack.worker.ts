// SPDX-License-Identifier: MIT
import { inspectCracks } from './crack.ts'
import model from './crack-model.json'

self.onmessage = (event: MessageEvent<ImageData>) => {
  self.postMessage(inspectCracks(event.data, model))
}
