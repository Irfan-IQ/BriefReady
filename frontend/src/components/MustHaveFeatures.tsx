import { useMemo, useState } from 'react'
import { ListChecks, Quote } from 'lucide-react'
import { useAuth } from '../lib/auth'
import type { ExtractedRequirement } from '../types/api'

interface MustHaveFeaturesProps {
  requirements: ExtractedRequirement[]
  runId: string
  projectId?: string
  chatId?: string
}

function buildStorageKey(
  userScope: string,
  projectId: string | undefined,
  chatId: string | undefined,
  runId: string,
): string {
  return `briefready:must-have:v1:${userScope}:${projectId || 'standalone'}:${chatId || 'none'}:${runId}`
}

function loadCompletedIds(storageKey: string, validIds: Set<string>): Set<string> {
  try {
    const raw = localStorage.getItem(storageKey)
    if (!raw) return new Set()
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return new Set()
    return new Set(
      parsed.filter((id): id is string => typeof id === 'string' && validIds.has(id)),
    )
  } catch {
    return new Set()
  }
}

function saveCompletedIds(storageKey: string, ids: Set<string>): void {
  try {
    localStorage.setItem(storageKey, JSON.stringify(Array.from(ids)))
  } catch {
    // Ignore storage quota or privacy mode errors; checklist stays interactive in React state.
  }
}

export function MustHaveFeatures({
  requirements,
  runId,
  projectId,
  chatId,
}: MustHaveFeaturesProps) {
  const { state: authState } = useAuth()
  const userScope = authState.kind === 'user' ? authState.user.id : 'guest'
  const storageKey = buildStorageKey(userScope, projectId, chatId, runId)

  const validIds = useMemo(
    () => new Set(requirements.map((item) => item.id)),
    [requirements],
  )

  const [persisted, setPersisted] = useState<{ key: string; ids: Set<string> }>(() => ({
    key: storageKey,
    ids: loadCompletedIds(storageKey, validIds),
  }))
  const [evidenceState, setEvidenceState] = useState<{ key: string; id: string | null }>({
    key: storageKey,
    id: null,
  })
  const expandedEvidenceId = evidenceState.key === storageKey ? evidenceState.id : null

  const completedIds = useMemo(() => {
    const source = persisted.key === storageKey ? persisted.ids : loadCompletedIds(storageKey, validIds)
    const filtered = new Set<string>()
    for (const id of source) {
      if (validIds.has(id)) filtered.add(id)
    }
    return filtered
  }, [persisted, storageKey, validIds])

  const completedCount = completedIds.size
  const totalCount = requirements.length
  const progressPct = totalCount > 0 ? Math.round((completedCount / totalCount) * 100) : 0

  function toggleFeature(requirementId: string) {
    const next = new Set(completedIds)
    if (next.has(requirementId)) next.delete(requirementId)
    else next.add(requirementId)
    setPersisted({ key: storageKey, ids: next })
    saveCompletedIds(storageKey, next)
  }

  return (
    <aside className="mhf-panel" aria-label="Confirmed Requirements">
      <div className="mhf-head">
        <h4>
          <ListChecks size={15} aria-hidden />
          <span>Confirmed Requirements</span>
        </h4>
        <p className="mhf-subtitle">
          Requirements marked confirmed from the client&apos;s request. Check them off as you address them.
        </p>
      </div>

      {totalCount === 0 ? (
        <div className="mhf-empty">
          <strong>No confirmed requirements yet</strong>
          <p>
            Clarify the client&apos;s request to identify confirmed requirements for this project.
          </p>
        </div>
      ) : (
        <>
          <div className="mhf-progress-wrap">
            <div className="mhf-counter">
              <span>{completedCount} of {totalCount} checked off</span>
            </div>
            <div
              className="mhf-progress-track"
              role="progressbar"
              aria-label="Confirmed requirements checked off"
              aria-valuemin={0}
              aria-valuemax={totalCount}
              aria-valuenow={completedCount}
            >
              <div className="mhf-progress-fill" style={{ width: `${progressPct}%` }} />
            </div>
          </div>

          <ul className="mhf-list">
            {requirements.map((requirement) => {
              const checked = completedIds.has(requirement.id)
              const checkboxId = `mhf-${runId}-${requirement.id}`
              const primaryEvidence = requirement.evidence[0]
              const evidenceOpen = expandedEvidenceId === requirement.id

              return (
                <li key={requirement.id} className={`mhf-row ${checked ? 'is-completed' : ''}`}>
                  <div className="mhf-row-main">
                    <input
                      id={checkboxId}
                      type="checkbox"
                      className="mhf-checkbox"
                      checked={checked}
                      onChange={() => toggleFeature(requirement.id)}
                    />
                    <label htmlFor={checkboxId} className="mhf-label">
                      {requirement.statement}
                    </label>
                    {primaryEvidence && (
                      <button
                        type="button"
                        className={`mhf-evidence-btn ${evidenceOpen ? 'is-active' : ''}`}
                        aria-expanded={evidenceOpen}
                        aria-label={`View supporting evidence for ${requirement.statement}`}
                        title="View supporting evidence"
                        onClick={() =>
                          setEvidenceState((prev) => ({
                            key: storageKey,
                            id: prev.key === storageKey && prev.id === requirement.id ? null : requirement.id,
                          }))
                        }
                      >
                        <Quote size={12} aria-hidden />
                      </button>
                    )}
                  </div>
                  {primaryEvidence && evidenceOpen && (
                    <blockquote className="mhf-evidence-quote">
                      “{primaryEvidence.quote}”
                    </blockquote>
                  )}
                </li>
              )
            })}
          </ul>
        </>
      )}
    </aside>
  )
}
