export type ProductFeature = {
  id: string
  preview: 'inputs' | 'clarifications' | 'versions'
  title: string
  description: string
  locationLabel: string
  actionLabel: string
  route: string
}

export type ProductUpdate = {
  id: string
  title: string
  publishedAt: string
  features: ProductFeature[]
}

export const productUpdates: ProductUpdate[] = [{
  id: 'briefready-update-2026-12-v1',
  title: 'Meet the latest BriefReady updates',
  publishedAt: '2026-12-19',
  features: [
    {
      id: 'multiple-inputs', preview: 'inputs',
      title: 'One Brief, More Ways to Start',
      description: 'Start with PDF, Word, text, Markdown or CSV files, paste your requirements, or record a voice note. BriefReady brings supported inputs into a common format for analysis.',
      locationLabel: 'Workspace → New → New Chat → Attach files or Record voice note',
      actionLabel: 'Explore Input Options', route: '/app/new',
    },
    {
      id: 'client-clarifications', preview: 'clarifications',
      title: 'Collect Client Clarifications Easily',
      description: 'Turn unanswered requirement questions into a shareable client form. Collect responses through its link and review them to resolve unclear requirements. Sign in and save your analysis to a project to create a form.',
      locationLabel: 'Project analysis → Suggested Questions → Create clarification form',
      actionLabel: 'View Clarification Features', route: '/app/projects',
    },
    {
      id: 'version-tracker', preview: 'versions',
      title: 'Track Changes Across Brief Versions',
      description: 'Review how project requirements evolve, compare two recorded versions, and inspect additions, modifications and contradictions in the comparison graph.',
      locationLabel: 'Projects → Select a project → Version History',
      actionLabel: 'Explore Version Tracker', route: '/app/projects',
    },
  ],
}]

export const ACTIVE_RELEASE_ID = 'briefready-update-2026-12-v1'
export const activeRelease = productUpdates.find((release) => release.id === ACTIVE_RELEASE_ID)!

export type ReleaseProgress = { acknowledged: boolean; step: number }
const memory = new Map<string, ReleaseProgress>()

export function releaseStorageKey(identity: string, releaseId: string) {
  return `briefready:updates:${encodeURIComponent(identity)}:${releaseId}`
}

export function readReleaseProgress(key: string, count: number): ReleaseProgress {
  let value: Partial<ReleaseProgress> | undefined = memory.get(key)
  try {
    const stored = localStorage.getItem(key)
    if (stored) value = JSON.parse(stored)
  } catch { /* Keep the in-memory fallback when browser storage is unavailable. */ }
  return {
    acknowledged: value?.acknowledged === true,
    step: typeof value?.step === 'number' && Number.isInteger(value.step) ? Math.max(0, Math.min(count - 1, value.step)) : 0,
  }
}

export function writeReleaseProgress(key: string, value: ReleaseProgress) {
  memory.set(key, value)
  try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* Session fallback still prevents repeated display. */ }
}

export function featureDestination(feature: ProductFeature, pathname: string): { route: string; hint: string } {
  const project = pathname.match(/^\/app\/p\/([^/]+)/)?.[1]
  const analysis = pathname.match(/^\/app\/p\/[^/]+\/c\/[^/]+\/r\/[^/]+$/)
  if (feature.preview === 'versions') return {
    route: project ? `/app/p/${project}/versions` : feature.route,
    hint: project ? 'Choose two recorded versions in Compare versions to inspect changes and contradictions.' : 'Choose a project, then open Version History. A comparison needs two recorded versions.',
  }
  if (feature.preview === 'clarifications') return {
    route: analysis ? `${pathname}#suggested-questions` : project ? `/app/p/${project}` : feature.route,
    hint: 'Open a project chat and its analysis, then find Suggested Questions → Create clarification form. Creating forms requires signing in; clients respond through the shared link.',
  }
  return { route: feature.route, hint: 'Use Attach files to add documents, type your requirements, or use Record voice note. Voice transcription requires the audio service.' }
}
