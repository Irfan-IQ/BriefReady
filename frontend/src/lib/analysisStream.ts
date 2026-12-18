import type { AnalysisResponse } from '../types/api'

const stageLabels: Record<string, string> = {
  analysis_started: 'Reading request',
  source_processed: 'Extracting requirements',
  extraction_completed: 'Checking extracted requirements',
  verification_completed: 'Reconciling findings',
  reconciliation_completed: 'Preparing outputs',
  outputs_completed: 'Finishing analysis',
}

export async function readAnalysisStream(response: Response, onProgress?: (stage: string) => void): Promise<AnalysisResponse> {
  if (!response.body) throw new Error('Analysis progress stream is unavailable')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let result: AnalysisResponse | null = null
  while (true) {
    const { value, done } = await reader.read()
    buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n')
    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const frame = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      const event = frame.match(/^event: (.+)$/m)?.[1]
      const data = frame.match(/^data: (.+)$/m)?.[1]
      if (event && stageLabels[event]) onProgress?.(stageLabels[event])
      if (event === 'result' && data) result = JSON.parse(data) as AnalysisResponse
      if (event === 'error') {
        const failure = data ? JSON.parse(data) as { message?: string } : null
        throw new Error(failure?.message || 'Analysis failed')
      }
      boundary = buffer.indexOf('\n\n')
    }
    if (done) break
  }
  if (!result) throw new Error('Analysis ended without a result')
  return result
}
