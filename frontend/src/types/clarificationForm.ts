/** Contracts mirroring backend/app/clarification_forms.py and backend/app/clarification_form_integration.py */

export type ClarificationQuestionType =
  | 'single_choice'
  | 'multiple_choice'
  | 'short_text'
  | 'long_text'
  | 'number'
  | 'date'
  | 'boolean'

export type ClarificationFormStatus = 'draft' | 'published' | 'closed' | 'revoked'

export interface OptionDefinition {
  id: string
  label: string
}

export interface ValidationConfig {
  min_length?: number | null
  max_length?: number | null
  minimum?: number | null
  maximum?: number | null
  min_date?: string | null
  max_date?: string | null
  min_selections?: number | null
  max_selections?: number | null
  allow_other?: boolean
  allow_unsure?: boolean
  unit?: string | null
}

export interface ChoiceAnswerValue {
  selected: string[]
  other_text?: string
}

export type ClarificationAnswerValue =
  | ChoiceAnswerValue
  | string
  | number
  | boolean
  | null

export interface QuestionDefinition {
  question_text: string
  question_type: ClarificationQuestionType
  description?: string | null
  required: boolean
  display_order: number
  options: OptionDefinition[]
  validation_config: ValidationConfig
  source_metadata?: Record<string, unknown> | null
}

export type QuestionCreate = QuestionDefinition

export interface QuestionUpdate {
  question_text?: string
  question_type?: ClarificationQuestionType
  description?: string | null
  required?: boolean
  options?: OptionDefinition[]
  validation_config?: ValidationConfig
}

export interface QuestionResponse extends QuestionDefinition {
  id: string
  created_at: string
  updated_at: string
}

export interface PublicQuestionResponse {
  id: string
  question_text: string
  description: string | null
  question_type: ClarificationQuestionType
  required: boolean
  display_order: number
  options: OptionDefinition[]
  validation_config: ValidationConfig
}

export type ClarificationFormSource =
  | { kind: 'project'; projectId: string }
  | { kind: 'chat'; chatId: string }

export interface FormCreate {
  project_id?: string | null
  chat_id?: string | null
  title: string
  description?: string
  brief_summary?: string
  expires_at?: string | null
  source_metadata?: Record<string, unknown> | null
  questions?: QuestionCreate[]
  max_submissions?: number
}

export interface FormUpdate {
  title?: string
  description?: string
  brief_summary?: string
  expires_at?: string | null
  max_submissions?: number
}

export interface FormResponse {
  id: string
  project_id: string | null
  chat_id?: string | null
  title: string
  description: string
  brief_summary: string
  status: ClarificationFormStatus
  expires_at: string | null
  published_at: string | null
  closed_at: string | null
  revoked_at: string | null
  created_at: string
  updated_at: string
  questions: QuestionResponse[]
  max_submissions: number
}

export interface FormSummary {
  id: string
  project_id: string | null
  chat_id?: string | null
  title: string
  status: ClarificationFormStatus
  expires_at: string | null
  published_at: string | null
  submission_count: number
}

export interface PublishResponse extends FormResponse {
  public_token: string
  share_url: string | null
}

export interface PublicFormResponse {
  id: string
  title: string
  description: string
  brief_summary: string
  expires_at: string | null
  questions: PublicQuestionResponse[]
}

export interface SubmissionRequest {
  answers: Record<string, ClarificationAnswerValue>
  respondent_name?: string | null
  respondent_email?: string | null
  idempotency_key?: string | null
}

export interface SubmissionResponse {
  id: string
  form_id: string
  respondent_name: string | null
  respondent_email: string | null
  submitted_at: string
  answers: Record<string, ClarificationAnswerValue>
}

export interface DeveloperSubmissionResponse extends SubmissionResponse {
  review_status: 'unreviewed' | 'reviewed'
  reviewed_at: string | null
  developer_note: string | null
}

export interface ReviewUpdate {
  review_status: 'unreviewed' | 'reviewed'
  developer_note?: string | null
}

/* --- Option B Pipeline Integration Contracts --- */

export interface RequirementRevisionRef {
  stable_id: string
  history_length: number
  fingerprint: string
  lifecycle: string
}

export interface QuestionProvenance {
  schema_version: number
  source_type: 'project_ledger' | 'analysis_run'
  project_id: string
  analysis_run_id?: string | null
  source_question_id: string
  stable_requirement_ids: string[]
  requirement_revisions: RequirementRevisionRef[]
  ambiguity: string
  blocking: boolean
  linkage_status: 'verified' | 'needs_review' | 'unlinked' | 'stale'
  warnings: string[]
  original_snapshot: Record<string, unknown>
}

export interface FormSuggestionsRequest {
  source_type?: 'project_ledger' | 'analysis_run'
  analysis_run_id?: string | null
  question_ids?: string[] | null
  blocking_only?: boolean
  max_questions?: number
}

export interface SuggestedFormQuestion {
  source_question_id: string
  question_text: string
  question_type: ClarificationQuestionType
  description?: string | null
  required: boolean
  display_order: number
  options: OptionDefinition[]
  validation_config: ValidationConfig
  priority: number
  blocking: boolean
  ambiguity: string
  reason: string
  provenance: QuestionProvenance
  warnings: string[]
}

export interface FormSuggestionsResponse {
  project_id: string
  source_type: 'project_ledger' | 'analysis_run'
  analysis_run_id?: string | null
  ledger_fingerprint: string
  proposed_brief_summary: string
  suggestions: SuggestedFormQuestion[]
  warnings: string[]
}

export interface GenerateFormRequest extends FormSuggestionsRequest {
  title: string
  description?: string
  brief_summary?: string
  expires_at?: string | null
  max_submissions?: number
}

export interface ApplyPreviewRequest {
  question_ids?: string[] | null
}

export interface ApplyPreviewItem {
  question_id: string
  question_text: string
  question_type: string
  rendered_response: string
  meaningful: boolean
  unresolved_reason?: string | null
  stable_requirement_ids: string[]
  requirement_states: Record<string, unknown>[]
  linkage_status: string
  warnings: string[]
}

export interface ApplyPreviewResponse {
  form_id: string
  submission_id: string
  project_id: string
  review_status: string
  eligible: boolean
  eligibility_reasons: string[]
  ledger_fingerprint: string
  items: ApplyPreviewItem[]
  warnings: string[]
}

export interface ApplySubmissionRequest {
  question_ids: string[]
  request_token: string
  expected_ledger_fingerprint?: string | null
  chat_id?: string | null
}

export interface ApplySubmissionResponse {
  application_id: string
  status: string
  analysis_run_id?: string | null
  replayed: boolean
  applied_question_ids: string[]
  skipped_question_ids: string[]
  requirements_resolved: string[]
  requirements_remaining_unresolved: string[]
  new_requirements: string[]
  requirements_needing_review: string[]
  warnings: string[]
  project_outputs: Record<string, unknown>
}

export interface ApplicationStatusResponse {
  application_id: string
  submission_id: string
  form_id: string
  project_id: string
  status: string
  selected_question_ids: string[]
  resulting_analysis_run_id?: string | null
  result_summary: Record<string, unknown>
  failure_code?: string | null
  created_at: string
  completed_at?: string | null
}
