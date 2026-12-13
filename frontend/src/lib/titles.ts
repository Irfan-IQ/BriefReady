// Derive project titles and short offline chat titles from client messages.
// Mirrors backend/app/titles.py; keep both aligned. See docs/COMPOSER_FLOW.md.

const MAX_LEN = 60
const TRAILING_PUNCT = /[.,:;!?\-—]+$/
const HEADER = /^(?:from|to|date|subject|cc|bcc):/i
const WORDS = /[A-Za-z][A-Za-z0-9'-]*/g
const CHAT_STOPWORDS = new Set([
  'a', 'an', 'and', 'are', 'as', 'at', 'be', 'build', 'by', 'can', 'could', 'create',
  'do', 'for', 'from', 'have', 'i', 'in', 'is', 'it', 'make', 'me', 'my', 'need',
  'of', 'on', 'our', 'please', 'should', 'some', 'that', 'the', 'their', 'this',
  'to', 'us', 'want', 'we', 'with', 'would', 'you', 'your',
])
const CHAT_TOPICS = [
  ['landing', 'page'], ['web', 'app'], ['mobile', 'app'], ['booking', 'system'],
  ['online', 'store'], ['website'], ['dashboard'], ['app'], ['logo'],
  ['report'], ['presentation'], ['portal'], ['store'], ['api'],
  ['automation'], ['integration'], ['chatbot'], ['campaign'],
]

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

function titleCase(words: string[]): string {
  return words.map((word, index) => ['api', 'ui', 'ux', 'crm'].includes(word.toLowerCase())
    ? word.toUpperCase()
    : index > 0 && word.toLowerCase() === 'with' ? 'with'
    : word.toLowerCase().replace(/(^|[-'])[a-z]/g, (part) => part.toUpperCase()),
  ).join(' ')
}

export function deriveChatTitle(raw: string | null | undefined): string {
  if (!raw?.trim()) return 'New chat'
  const lines = raw.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !HEADER.test(line))
  const words = (lines.join(' ') || raw).match(WORDS) ?? []
  const lowered = words.map((word) => word.toLowerCase())

  for (let index = 0; index < words.length; index += 1) {
    for (const topic of CHAT_TOPICS) {
      if (index + topic.length > words.length) continue
      if (!topic.every((part, offset) => lowered[index + offset] === part)) continue
      const before = words.slice(Math.max(0, index - 3), index).filter((word) => !CHAT_STOPWORDS.has(word.toLowerCase()))
      const phrase = [...before.slice(-2), ...words.slice(index, index + topic.length)]
      if (before.length === 0 && lowered[index + topic.length] === 'with') {
        const after: string[] = []
        for (const word of words.slice(index + topic.length + 1, index + topic.length + 5)) {
          if (CHAT_STOPWORDS.has(word.toLowerCase())) break
          after.push(word)
          if (after.length === 2) break
        }
        if (after.length) phrase.push('with', ...after)
      }
      return deriveTitle(titleCase(phrase), 'New chat')
    }
  }

  const keywords = words.filter((word) => !CHAT_STOPWORDS.has(word.toLowerCase()))
  return deriveTitle(titleCase(keywords.slice(0, 4)), 'New chat')
}
