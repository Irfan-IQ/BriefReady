import type { Chat, Project } from '../types/api'

export interface WorkspaceContext {
  projects: Project[]
  chats: Chat[]
  loading: boolean
  error: string
  openProjectCreate: () => void
  refreshWorkspace: () => void
}

export function relativeTime(value: string) {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(value)) / 60000))
  if (!Number.isFinite(minutes)) return ''
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} hr ago`
  const days = Math.floor(hours / 24)
  return `${days} ${days === 1 ? 'day' : 'days'} ago`
}

export function projectActivityAt(project: Project, chats: Chat[]) {
  return chats.reduce((latest, chat) => chat.project_id === project.id && Date.parse(chat.updated_at) > Date.parse(latest) ? chat.updated_at : latest, project.updated_at)
}
