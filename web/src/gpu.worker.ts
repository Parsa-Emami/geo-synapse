// SPDX-License-Identifier: MIT
import * as ort from 'onnxruntime-web/webgpu'
import wasm from 'onnxruntime-web/ort-wasm-simd-threaded.asyncify.wasm?url'
import { start } from './visionEngine'
start(ort, wasm, 'webgpu')
