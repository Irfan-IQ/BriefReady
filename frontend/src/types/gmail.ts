import type { AnalysisRun } from './api'

export interface GmailConnectionStatus {
  connected: boolean
  email: string | null
  scopes: string[]
}

export interface GmailEmailSummary {
  id: string
  thread_id: string
  sender_name: string
  sender_email: string
  recipients: string[]
  subject: string
  timestamp: string | null
  snippet: string
  unread: boolean
  has_attachments: boolean
}

export interface GmailEmailDetail extends GmailEmailSummary {
  body_text: string
  message_id_header: string | null
  references_header: string | null
  reply_to: string | null
}

export interface GmailEmailPage {
  messages: GmailEmailSummary[]
  next_page_token: string | null
  result_size_estimate: number
}

export interface GmailThreadDetail {
  id: string
  messages: GmailEmailDetail[]
}

export interface GmailSourceMessage {
  gmail_message_id: string
  gmail_thread_id: string
  sender: string
  subject: string
  timestamp: string | null
  original_content: string
  start: number
  end: number
  body_start: number
  body_end: number
}

export interface GmailImportResponse {
  imported: boolean
  source_key: string
  source_metadata: {
    source_type: 'gmail'
    selection: 'message' | 'thread'
    gmail_message_id: string
    gmail_thread_id: string
    messages: GmailSourceMessage[]
  }
  analysis: AnalysisRun
}

export interface GmailImportRequest {
  project_id: string
  chat_id: string
  source_type: 'message' | 'thread'
  source_id: string
  project_type?: 'software' | 'hardware' | 'other' | 'unknown'
  reanalyze?: boolean
}

export interface GmailReplyPreview {
  recipient: string
  subject: string
  body: string
  original_message_id: string
  thread_id: string
  project_id: string
  analysis_id: string
  question_ids: string[]
}

export interface GmailDraftResponse {
  draft_id: string
  created: boolean
}
