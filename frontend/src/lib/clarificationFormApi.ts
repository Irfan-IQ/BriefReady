import { ApiHttpError, isMockMode } from './api'
import type {
  ApplicationStatusResponse,
  ApplyPreviewRequest,
  ApplyPreviewResponse,
  ApplySubmissionRequest,
  ApplySubmissionResponse,
  ClarificationFormSource,
  DeveloperSubmissionResponse,
  FormCreate,
  FormResponse,
  FormSuggestionsRequest,
  FormSuggestionsResponse,
  FormSummary,
  FormUpdate,
  GenerateFormRequest,
  PublicFormResponse,
  PublishResponse,
  QuestionCreate,
  QuestionResponse,
  QuestionUpdate,
  ReviewUpdate,
  SubmissionRequest,
  SubmissionResponse,
} from '../types/clarificationForm'

const baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const FORM_BASE = '/api/v1/clarification-form'

function parseErrorBody(body: unknown, status: number): { message: string; code?: string } {
  if (body && typeof body === 'object') {
    const obj = body as {
      error?: { code?: string; message?: string }
      detail?: string | Array<{ msg?: string }>
      message?: string
    }
    if (obj.error?.message) {
      return { message: obj.error.message, code: obj.error.code }
    }
    if (typeof obj.detail === 'string') {
      return { message: obj.detail }
    }
    if (Array.isArray(obj.detail) && obj.detail[0]?.msg) {
      return { message: obj.detail[0].msg }
    }
    if (typeof obj.message === 'string') {
      return { message: obj.message }
    }
  }
  return { message: `Request failed (${status})` }
}

async function privateRequest<T>(
  routePath: string,
  init?: RequestInit,
  onUnauthorized?: () => void,
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}${routePath}`, {
      ...init,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new Error('Cannot reach the BriefReady API. Check that the backend is running.', { cause: err })
  }
  if (!response.ok) {
    if (response.status === 401 && onUnauthorized) {
      onUnauthorized()
    }
    const body = await response.json().catch(() => null)
    const { message, code } = parseErrorBody(body, response.status)
    throw new ApiHttpError(message, response.status, code)
  }
  if (response.status === 204) {
    return undefined as T
  }
  return response.json() as Promise<T>
}

async function publicRequest<T>(
  routePath: string,
  init?: RequestInit,
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}${routePath}`, {
      ...init,
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new Error('Unable to connect. Please check your internet connection and try again.', { cause: err })
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const { message, code } = parseErrorBody(body, response.status)
    throw new ApiHttpError(message, response.status, code)
  }
  if (response.status === 204) {
    return undefined as T
  }
  return response.json() as Promise<T>
}

export interface ClarificationFormApi {
  createForm(input: FormCreate): Promise<FormResponse>
  getFormSuggestions(projectId: string, input: FormSuggestionsRequest): Promise<FormSuggestionsResponse>
  getChatFormSuggestions(chatId: string, input: FormSuggestionsRequest): Promise<FormSuggestionsResponse>
  generateForm(projectId: string, input: GenerateFormRequest): Promise<FormResponse>
  generateChatForm(chatId: string, input: GenerateFormRequest): Promise<FormResponse>
  generateAndPublishProjectForm(projectId: string, input: GenerateFormRequest): Promise<PublishResponse>
  generateAndPublishChatForm(chatId: string, input: GenerateFormRequest): Promise<PublishResponse>
  getFormSuggestionsForSource(source: ClarificationFormSource, input: FormSuggestionsRequest): Promise<FormSuggestionsResponse>
  generateFormForSource(source: ClarificationFormSource, input: GenerateFormRequest): Promise<FormResponse>
  generateAndPublishFormForSource(source: ClarificationFormSource, input: GenerateFormRequest): Promise<PublishResponse>
  getForm(formId: string): Promise<FormResponse>
  updateForm(formId: string, input: FormUpdate): Promise<FormResponse>
  deleteForm(formId: string): Promise<void>
  duplicateForm(formId: string): Promise<FormResponse>
  listProjectForms(projectId: string): Promise<FormSummary[]>
  listChatForms(chatId: string): Promise<FormSummary[]>
  listFormsForSource(source: ClarificationFormSource): Promise<FormSummary[]>
  addQuestion(formId: string, input: QuestionCreate): Promise<QuestionResponse>
  updateQuestion(formId: string, questionId: string, input: QuestionUpdate): Promise<QuestionResponse>
  confirmQuestionLinkage(formId: string, questionId: string): Promise<QuestionResponse>
  reorderQuestions(formId: string, questionIds: string[]): Promise<FormResponse>
  deleteQuestion(formId: string, questionId: string): Promise<void>
  publishForm(formId: string): Promise<PublishResponse>
  rotateToken(formId: string): Promise<PublishResponse>
  closeForm(formId: string): Promise<FormResponse>
  revokeForm(formId: string): Promise<FormResponse>
  listSubmissions(formId: string): Promise<DeveloperSubmissionResponse[]>
  getSubmission(formId: string, submissionId: string): Promise<DeveloperSubmissionResponse>
  reviewSubmission(formId: string, submissionId: string, input: ReviewUpdate): Promise<DeveloperSubmissionResponse>
  applyPreview(formId: string, submissionId: string, input: ApplyPreviewRequest): Promise<ApplyPreviewResponse>
  applySubmission(formId: string, submissionId: string, input: ApplySubmissionRequest): Promise<ApplySubmissionResponse>
  getApplicationStatus(formId: string, submissionId: string): Promise<ApplicationStatusResponse>
}

export interface PublicClarificationFormApi {
  getPublicForm(token: string, signal?: AbortSignal): Promise<PublicFormResponse>
  submitPublicForm(token: string, input: SubmissionRequest, signal?: AbortSignal): Promise<SubmissionResponse>
}

export function createClarificationFormApi(onUnauthorized?: () => void): ClarificationFormApi {
  const req = <T>(path: string, init?: RequestInit) => privateRequest<T>(path, init, onUnauthorized)

  const api: ClarificationFormApi = {
    createForm: (input) => req(FORM_BASE, { method: 'POST', body: JSON.stringify(input) }),
    getFormSuggestions: (projectId, input) =>
      req(`${FORM_BASE}/projects/${encodeURIComponent(projectId)}/suggestions`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    getChatFormSuggestions: (chatId, input) =>
      req(`${FORM_BASE}/chats/${encodeURIComponent(chatId)}/suggestions`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    generateForm: (projectId, input) =>
      req(`${FORM_BASE}/projects/${encodeURIComponent(projectId)}/generate`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    generateChatForm: (chatId, input) =>
      req(`${FORM_BASE}/chats/${encodeURIComponent(chatId)}/generate`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    generateAndPublishProjectForm: (projectId, input) =>
      req(`${FORM_BASE}/projects/${encodeURIComponent(projectId)}/generate-and-publish`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    generateAndPublishChatForm: (chatId, input) =>
      req(`${FORM_BASE}/chats/${encodeURIComponent(chatId)}/generate-and-publish`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    getFormSuggestionsForSource: (source, input) =>
      source.kind === 'project'
        ? api.getFormSuggestions(source.projectId, input)
        : api.getChatFormSuggestions(source.chatId, input),
    generateFormForSource: (source, input) =>
      source.kind === 'project'
        ? api.generateForm(source.projectId, input)
        : api.generateChatForm(source.chatId, input),
    generateAndPublishFormForSource: (source, input) =>
      source.kind === 'project'
        ? api.generateAndPublishProjectForm(source.projectId, input)
        : api.generateAndPublishChatForm(source.chatId, input),
    getForm: (formId) => req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}`),
    updateForm: (formId, input) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}`, {
        method: 'PATCH',
        body: JSON.stringify(input),
      }),
    deleteForm: (formId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}`, { method: 'DELETE' }),
    duplicateForm: (formId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/duplicate`, { method: 'POST' }),
    listProjectForms: (projectId) =>
      req(`${FORM_BASE}/projects/${encodeURIComponent(projectId)}`),
    listChatForms: (chatId) =>
      req(`${FORM_BASE}/chats/${encodeURIComponent(chatId)}`),
    listFormsForSource: (source) =>
      source.kind === 'project'
        ? api.listProjectForms(source.projectId)
        : api.listChatForms(source.chatId),
    addQuestion: (formId, input) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/questions`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    updateQuestion: (formId, questionId, input) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/questions/${encodeURIComponent(questionId)}`, {
        method: 'PATCH',
        body: JSON.stringify(input),
      }),
    confirmQuestionLinkage: (formId, questionId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/questions/${encodeURIComponent(questionId)}/confirm-linkage`, {
        method: 'POST',
      }),
    reorderQuestions: (formId, questionIds) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/questions/order`, {
        method: 'POST',
        body: JSON.stringify({ question_ids: questionIds }),
      }),
    deleteQuestion: (formId, questionId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/questions/${encodeURIComponent(questionId)}`, {
        method: 'DELETE',
      }),
    publishForm: (formId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/publish`, { method: 'POST' }),
    rotateToken: (formId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/rotate-token`, { method: 'POST' }),
    closeForm: (formId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/close`, { method: 'POST' }),
    revokeForm: (formId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/revoke`, { method: 'POST' }),
    listSubmissions: (formId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/submissions`),
    getSubmission: (formId, submissionId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/submissions/${encodeURIComponent(submissionId)}`),
    reviewSubmission: (formId, submissionId, input) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/submissions/${encodeURIComponent(submissionId)}/review`, {
        method: 'PATCH',
        body: JSON.stringify(input),
      }),
    applyPreview: (formId, submissionId, input) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/submissions/${encodeURIComponent(submissionId)}/apply-preview`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    applySubmission: (formId, submissionId, input) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/submissions/${encodeURIComponent(submissionId)}/apply`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    getApplicationStatus: (formId, submissionId) =>
      req(`${FORM_BASE}/manage/${encodeURIComponent(formId)}/submissions/${encodeURIComponent(submissionId)}/application`),
  }
  return api
}

export const publicClarificationFormApi: PublicClarificationFormApi = {
  getPublicForm: (token, signal) =>
    publicRequest(`${FORM_BASE}/${encodeURIComponent(token)}`, { signal }),
  submitPublicForm: (token, input, signal) =>
    publicRequest(`${FORM_BASE}/${encodeURIComponent(token)}/submit`, {
      method: 'POST',
      body: JSON.stringify(input),
      signal,
    }),
}

// --- Mock implementation for mock-mode development ---
const mockForms = new Map<string, FormResponse>()
const mockTokens = new Map<string, string>() // token -> formId
const mockSubmissions = new Map<string, DeveloperSubmissionResponse[]>() // formId -> submissions

function nowIso(): string {
  return new Date().toISOString()
}

function makeMockId(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`
}

export const mockClarificationFormApi: ClarificationFormApi = {
  async createForm(input) {
    const id = makeMockId('form')
    const now = nowIso()
    const form: FormResponse = {
      id,
      project_id: input.project_id ?? null,
      chat_id: input.chat_id ?? null,
      title: input.title,
      description: input.description ?? '',
      brief_summary: input.brief_summary ?? '',
      status: 'draft',
      expires_at: input.expires_at ?? null,
      published_at: null,
      closed_at: null,
      revoked_at: null,
      created_at: now,
      updated_at: now,
      max_submissions: input.max_submissions ?? 1,
      questions: (input.questions ?? []).map((q, idx) => ({
        ...q,
        id: makeMockId('q'),
        display_order: q.display_order ?? idx + 1,
        created_at: now,
        updated_at: now,
      })),
    }
    mockForms.set(id, form)
    return structuredClone(form)
  },
  async getFormSuggestions(projectId, input) {
    return {
      project_id: projectId,
      source_type: input.source_type ?? 'project_ledger',
      analysis_run_id: input.analysis_run_id ?? null,
      ledger_fingerprint: 'mock-fp-1',
      proposed_brief_summary: '',
      suggestions: [],
      warnings: [],
    }
  },
  async getChatFormSuggestions(chatId, input) {
    return {
      project_id: `standalone:${chatId}`,
      source_type: input.source_type ?? 'analysis_run',
      analysis_run_id: input.analysis_run_id ?? null,
      ledger_fingerprint: 'mock-fp-standalone',
      proposed_brief_summary: '',
      suggestions: [],
      warnings: [],
    }
  },
  async generateForm(projectId, input) {
    return mockClarificationFormApi.createForm({
      project_id: projectId,
      title: input.title,
      description: input.description,
      brief_summary: input.brief_summary,
      expires_at: input.expires_at,
      max_submissions: input.max_submissions,
      questions: [],
    })
  },
  async generateChatForm(chatId, input) {
    return mockClarificationFormApi.createForm({
      chat_id: chatId,
      title: input.title,
      description: input.description,
      brief_summary: input.brief_summary,
      expires_at: input.expires_at,
      max_submissions: input.max_submissions,
      questions: [],
    })
  },
  async generateAndPublishProjectForm(projectId, input) {
    const draft = await mockClarificationFormApi.generateForm(projectId, input)
    return mockClarificationFormApi.publishForm(draft.id)
  },
  async generateAndPublishChatForm(chatId, input) {
    const draft = await mockClarificationFormApi.generateChatForm(chatId, input)
    return mockClarificationFormApi.publishForm(draft.id)
  },
  async getFormSuggestionsForSource(source, input) {
    return source.kind === 'project'
      ? mockClarificationFormApi.getFormSuggestions(source.projectId, input)
      : mockClarificationFormApi.getChatFormSuggestions(source.chatId, input)
  },
  async generateFormForSource(source, input) {
    return source.kind === 'project'
      ? mockClarificationFormApi.generateForm(source.projectId, input)
      : mockClarificationFormApi.generateChatForm(source.chatId, input)
  },
  async generateAndPublishFormForSource(source, input) {
    return source.kind === 'project'
      ? mockClarificationFormApi.generateAndPublishProjectForm(source.projectId, input)
      : mockClarificationFormApi.generateAndPublishChatForm(source.chatId, input)
  },
  async getForm(formId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    return structuredClone(form)
  },
  async updateForm(formId, input) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    Object.assign(form, input, { updated_at: nowIso() })
    return structuredClone(form)
  },
  async deleteForm(formId) {
    mockForms.delete(formId)
  },
  async duplicateForm(formId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    return mockClarificationFormApi.createForm({
      project_id: form.project_id,
      chat_id: form.chat_id,
      title: `${form.title} (Copy)`,
      description: form.description,
      brief_summary: form.brief_summary,
      expires_at: form.expires_at,
      max_submissions: form.max_submissions,
      questions: form.questions.map((q) => ({
        question_text: q.question_text,
        question_type: q.question_type,
        description: q.description,
        required: q.required,
        display_order: q.display_order,
        options: q.options,
        validation_config: q.validation_config,
      })),
    })
  },
  async listProjectForms(projectId) {
    return Array.from(mockForms.values())
      .filter((f) => f.project_id === projectId)
      .map((f) => ({
        id: f.id,
        project_id: f.project_id,
        chat_id: f.chat_id,
        title: f.title,
        status: f.status,
        expires_at: f.expires_at,
        published_at: f.published_at,
        submission_count: (mockSubmissions.get(f.id) ?? []).length,
      }))
  },
  async listChatForms(chatId) {
    return Array.from(mockForms.values())
      .filter((f) => f.project_id === null && f.chat_id === chatId)
      .map((f) => ({
        id: f.id,
        project_id: f.project_id,
        chat_id: f.chat_id,
        title: f.title,
        status: f.status,
        expires_at: f.expires_at,
        published_at: f.published_at,
        submission_count: (mockSubmissions.get(f.id) ?? []).length,
      }))
  },
  async listFormsForSource(source) {
    return source.kind === 'project'
      ? mockClarificationFormApi.listProjectForms(source.projectId)
      : mockClarificationFormApi.listChatForms(source.chatId)
  },
  async addQuestion(formId, input) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    const now = nowIso()
    const q: QuestionResponse = {
      ...input,
      id: makeMockId('q'),
      created_at: now,
      updated_at: now,
    }
    form.questions.push(q)
    form.updated_at = now
    return structuredClone(q)
  },
  async updateQuestion(formId, questionId, input) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    const q = form.questions.find((item) => item.id === questionId)
    if (!q) throw new ApiHttpError('Question not found', 404)
    Object.assign(q, input, { updated_at: nowIso() })
    return structuredClone(q)
  },
  async confirmQuestionLinkage(formId, questionId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    const q = form.questions.find((item) => item.id === questionId)
    if (!q) throw new ApiHttpError('Question not found', 404)
    return structuredClone(q)
  },
  async reorderQuestions(formId, questionIds) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    const byId = new Map(form.questions.map((q) => [q.id, q]))
    form.questions = questionIds
      .map((id, idx) => {
        const q = byId.get(id)
        if (!q) return null
        return { ...q, display_order: idx + 1 }
      })
      .filter((q): q is QuestionResponse => q !== null)
    return structuredClone(form)
  },
  async deleteQuestion(formId, questionId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    form.questions = form.questions.filter((q) => q.id !== questionId)
  },
  async publishForm(formId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    const token = `mock_${makeMockId('tok')}_${makeMockId('sec')}`
    form.status = 'published'
    form.published_at = nowIso()
    mockTokens.set(token, formId)
    return {
      ...structuredClone(form),
      public_token: token,
      share_url: `${window.location.origin}/clarification/${token}`,
    }
  },
  async rotateToken(formId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    for (const [tok, fid] of mockTokens.entries()) {
      if (fid === formId) mockTokens.delete(tok)
    }
    const token = `mock_${makeMockId('tok')}_${makeMockId('sec')}`
    mockTokens.set(token, formId)
    return {
      ...structuredClone(form),
      public_token: token,
      share_url: `${window.location.origin}/clarification/${token}`,
    }
  },
  async closeForm(formId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    form.status = 'closed'
    form.closed_at = nowIso()
    return structuredClone(form)
  },
  async revokeForm(formId) {
    const form = mockForms.get(formId)
    if (!form) throw new ApiHttpError('Form not found', 404)
    form.status = 'revoked'
    form.revoked_at = nowIso()
    return structuredClone(form)
  },
  async listSubmissions(formId) {
    return structuredClone(mockSubmissions.get(formId) ?? [])
  },
  async getSubmission(formId, submissionId) {
    const sub = (mockSubmissions.get(formId) ?? []).find((s) => s.id === submissionId)
    if (!sub) throw new ApiHttpError('Submission not found', 404)
    return structuredClone(sub)
  },
  async reviewSubmission(formId, submissionId, input) {
    const subs = mockSubmissions.get(formId) ?? []
    const sub = subs.find((s) => s.id === submissionId)
    if (!sub) throw new ApiHttpError('Submission not found', 404)
    sub.review_status = input.review_status
    sub.developer_note = input.developer_note ?? sub.developer_note
    sub.reviewed_at = input.review_status === 'reviewed' ? nowIso() : null
    return structuredClone(sub)
  },
  async applyPreview(formId, submissionId) {
    return {
      form_id: formId,
      submission_id: submissionId,
      project_id: mockForms.get(formId)?.project_id ?? 'mock-project',
      review_status: 'reviewed',
      eligible: true,
      eligibility_reasons: [],
      ledger_fingerprint: 'mock-fp-1',
      items: [],
      warnings: [],
    }
  },
  async applySubmission(_formId, _submissionId, input) {
    return {
      application_id: makeMockId('app'),
      status: 'completed',
      analysis_run_id: null,
      replayed: false,
      applied_question_ids: input.question_ids,
      skipped_question_ids: [],
      requirements_resolved: [],
      requirements_remaining_unresolved: [],
      new_requirements: [],
      requirements_needing_review: [],
      warnings: [],
      project_outputs: {},
    }
  },
  async getApplicationStatus(formId, submissionId) {
    return {
      application_id: makeMockId('app'),
      submission_id: submissionId,
      form_id: formId,
      project_id: mockForms.get(formId)?.project_id ?? 'mock-project',
      status: 'completed',
      selected_question_ids: [],
      resulting_analysis_run_id: null,
      result_summary: {},
      failure_code: null,
      created_at: nowIso(),
      completed_at: nowIso(),
    }
  },
}

export const clarificationFormApi: ClarificationFormApi = isMockMode
  ? mockClarificationFormApi
  : createClarificationFormApi()
