// SPDX-License-Identifier: MIT
import { useAccelerator, type Provider, type Scope, type VisionRequest, type VisionResult } from './vision'

export function runVision(photo: ImageData, scope: Scope, cpu: boolean,
                          progress: (name: Provider) => void,
                          complete: (result: VisionResult | null) => void) {
  let current: Worker | undefined
  let settled = false
  let timeout: number | undefined
  function stop() {
    window.clearTimeout(timeout)
    current?.terminate()
    current = undefined
  }
  function start(provider: Provider) {
    if (settled) return
    window.clearTimeout(timeout)
    progress(provider)
    function fail() {
      stop()
      if (provider === 'webgpu') start('wasm')
      else { settled = true; complete(null) }
    }
    try {
      const job = provider === 'webgpu'
        ? new Worker(new URL('./gpu.worker.ts', import.meta.url), { type: 'module' })
        : new Worker(new URL('./cpu.worker.ts', import.meta.url), { type: 'module' })
      current = job
      timeout = window.setTimeout(fail, 60000)
      job.onmessage = (e: MessageEvent<VisionResult | null>) => {
        if (job !== current) return
        if (!e.data || e.data.provider !== provider) return fail()
        stop()
        settled = true
        complete(e.data)
      }
      job.onmessageerror = job.onerror = () => { if (current === job) fail() }
      job.postMessage({ photo, scope, base: document.baseURI } satisfies VisionRequest)
    } catch { fail() }
  }
  async function choose() {
    if (!cpu && navigator.gpu) {
      // Some devices expose the API but never resolve the adapter request.
      timeout = window.setTimeout(() => start('wasm'), 4000)
      try {
        const adapter = await navigator.gpu.requestAdapter()
        if (useAccelerator(adapter) && !current && !settled) return start('webgpu')
      } catch { /* Unsupported adapter. Continue with WASM. */ }
    }
    if (!current && !settled) start('wasm')
  }
  void choose()
  return () => { settled = true; stop() }
}
