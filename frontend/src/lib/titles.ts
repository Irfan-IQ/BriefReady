// Derive project / chat titles from the first lines of a pasted message.
// Mirrors backend/app/titles.py; keep both aligned. See docs/COMPOSER_FLOW.md.

const MAX_LEN = 60
const TRAILING_PUNCT = /[.,:;!?\-—]+$/

function collapseWhitespace(value: string): string {
  return value.replace(/\s+/g, ' ').trim()
}

function trimToWordBoundary(value: string, limit: number): string {
  if (value.length <= limit) return value
  const cut = value.lastIndexOf(' ', limit)
  if (cut <= 0) return value.slice(0, limit).replace(/\s+$/, '')
  return value.slice(0, cut).replace(/\s+$/, '')
}

export function deriveTitle(raw: string | null | undefined, fallback: string): string {
  if (!raw) return fallback
  const collapsed = collapseWhitespace(raw)
  if (!collapsed) return fallback
  const trimmed = trimToWordBoundary(collapsed, MAX_LEN).replace(TRAILING_PUNCT, '').trim()
  return trimmed || fallback
}

export const deriveProjectTitle = (raw: string | null | undefined) =>
  deriveTitle(raw, 'Untitled project')

export const deriveChatTitle = (raw: string | null | undefined) =>
  deriveTitle(raw, 'New chat')
