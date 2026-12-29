// SPDX-License-Identifier: MIT
import * as ort from 'onnxruntime-web/wasm'
import wasm from 'onnxruntime-web/ort-wasm-simd-threaded.wasm?url'
import { start } from './visionEngine'
start(ort, wasm, 'wasm')
