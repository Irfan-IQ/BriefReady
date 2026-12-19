const runtimeURL = 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1/dist/transformers.min.js'
let model

async function loadModel() {
  const { env, pipeline } = await import(runtimeURL)
  env.allowLocalModels = false
  env.backends.onnx.wasm.numThreads = 1
  return pipeline('automatic-speech-recognition', 'Xenova/whisper-base', {
    revision: '6e0b7661dae4c3b55a0781ab5f021ddd673d57b8',
    device: 'wasm',
    dtype: 'q8',
    progress_callback: event => {
      if (event.status === 'initiate' && event.file.endsWith('.onnx')) {
        self.postMessage({ type: 'loading' })
      }
    },
  })
}

self.onmessage = async ({ data }) => {
  try {
    model ??= loadModel()
    const transcribe = await model
    if (data.type === 'prepare') return
    self.postMessage({ type: 'running' })
    const result = await transcribe(data.samples, {
      task: 'transcribe',
      ...(data.language && { language: data.language }),
      chunk_length_s: 30,
      stride_length_s: 5,
      do_sample: false,
    })
    self.postMessage({ type: 'result', text: result.text.trim() })
  } catch {
    self.postMessage({ type: 'error' })
  }
}
