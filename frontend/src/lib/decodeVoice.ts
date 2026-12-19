export async function decodeVoice(blob: Blob): Promise<Float32Array<ArrayBuffer>> {
  // decodeAudioData resamples to the context rate. Rendering mixes all channels to mono.
  const decoder = new OfflineAudioContext(1, 1, 16000)
  const audio = await decoder.decodeAudioData(await blob.arrayBuffer())
  const mono = audio.numberOfChannels === 1 ? audio : await mixToMono(audio)
  const samples = mono.getChannelData(0).slice()
  if (!samples.some(sample => Math.abs(sample) > 0.003)) {
    throw new Error('No speech was audible. Check your microphone and try again.')
  }
  return samples
}

async function mixToMono(audio: AudioBuffer): Promise<AudioBuffer> {
  const mixer = new OfflineAudioContext(1, audio.length, 16000)
  const source = mixer.createBufferSource()
  source.buffer = audio
  source.connect(mixer.destination)
  source.start()
  return mixer.startRendering()
}
