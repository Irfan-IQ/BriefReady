import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Check, CheckCircle2, FileText, GitBranch, Link2, MapPin, MessageSquareText, Mic, Plus, Sparkles, TriangleAlert, X } from 'lucide-react'
import { useAuth } from '../lib/auth'
import { authApi, isMockMode } from '../lib/api'
import { activeRelease, featureDestination, readReleaseProgress, releaseStorageKey, writeReleaseProgress, type ProductFeature } from '../lib/productUpdates'
import { Modal } from './Modal'
import './product-updates.css'

export function ProductUpdates({ triggerRef, autoOpen }: { triggerRef: RefObject<HTMLButtonElement | null>; autoOpen: boolean }) {
  const { state } = useAuth()
  if (state.kind === 'loading') return <button type="button" className="updates-entry" aria-label="What's New" disabled><Sparkles size={17} /><span>What's New</span></button>
  const identity = state.kind === 'user' ? `user:${state.user.id}` : 'guest'
  return <ReleaseExperience key={identity} identity={identity} serverSeen={state.kind === 'user' ? state.user.last_seen_release : null} triggerRef={triggerRef} autoOpen={autoOpen} />
}

function ReleaseExperience({ identity, serverSeen, triggerRef, autoOpen }: { identity: string; serverSeen?: string | null; triggerRef: RefObject<HTMLButtonElement | null>; autoOpen: boolean }) {
  const release = activeRelease
  const key = releaseStorageKey(identity, release.id)
  const [initial] = useState(() => readReleaseProgress(key, release.features.length))
  const [acknowledged, setAcknowledged] = useState(initial.acknowledged || serverSeen === release.id)
  const [step, setStep] = useState(initial.step)
  const [mode, setMode] = useState<'walkthrough' | 'overview' | null>(null)
  const [hint, setHint] = useState('')
  const acknowledgedRef = useRef(acknowledged)
  const syncInFlight = useRef(false)
  const navigate = useNavigate()
  const location = useLocation()

  const sync = useCallback(async () => {
    if (!identity.startsWith('user:') || isMockMode || syncInFlight.current || !acknowledgedRef.current) return
    syncInFlight.current = true
    try { await authApi.acknowledgeRelease(release.id) } catch { /* Retry at the next mount, sign-in or online event. Local acknowledgement remains valid. */ }
    finally { syncInFlight.current = false }
  }, [identity, release.id])

  useEffect(() => {
    if (serverSeen !== release.id) void sync()
    window.addEventListener('online', sync)
    return () => window.removeEventListener('online', sync)
  }, [sync, serverSeen, release.id])

  useEffect(() => {
    if (!autoOpen || acknowledged) return
    // Wait for the existing intro to leave before focusing the release dialog.
    let timer: number | undefined
    function showWhenReady() {
      if (!document.getElementById('intro-root')) timer = window.setTimeout(() => setMode('walkthrough'), 0)
    }
    showWhenReady()
    const observer = new MutationObserver(showWhenReady)
    if (document.getElementById('intro-root')) observer.observe(document.body, { childList: true })
    return () => { observer.disconnect(); window.clearTimeout(timer) }
  }, [autoOpen, acknowledged])

  useEffect(() => {
    function onStorage(event: StorageEvent) {
      if (event.key !== key) return
      const progress = readReleaseProgress(key, release.features.length)
      if (progress.acknowledged) {
        acknowledgedRef.current = true
        setAcknowledged(true)
        setMode(null)
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [key, release.features.length])

  const acknowledge = useCallback(() => {
    acknowledgedRef.current = true
    setAcknowledged(true)
    writeReleaseProgress(key, { acknowledged: true, step })
    void sync()
  }, [key, step, sync])

  const close = useCallback(() => { acknowledge(); setMode(null) }, [acknowledge])

  function changeStep(next: number) {
    setStep(next)
    writeReleaseProgress(key, { acknowledged: acknowledgedRef.current, step: next })
  }
  function explore(feature: ProductFeature) {
    const destination = featureDestination(feature, location.pathname)
    close()
    setHint(destination.hint)
    navigate(destination.route)
    if (destination.route.includes('#')) window.setTimeout(() => document.getElementById('suggested-questions')?.scrollIntoView({ block: 'center', behavior: 'instant' }), 0)
  }
  const feature = release.features[step]
  return <>
    <button ref={triggerRef} type="button" className="updates-entry" aria-label="What's New" aria-haspopup="dialog" onClick={() => { setHint(''); setMode('overview') }}><Sparkles size={17} /><span>What's New</span>{!acknowledged && <small>New</small>}</button>
    <Modal open={mode !== null} onClose={close} className={`updates-modal ${mode === 'overview' ? 'updates-overview' : ''}`} title={<><span className="updates-badge"><Sparkles size={12} /> What's New in BriefReady</span><span className="updates-release-title">{release.title}</span></>} subtitle={<><time dateTime={release.publishedAt}>{new Intl.DateTimeFormat('en', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${release.publishedAt}T00:00:00Z`))}</time><span aria-hidden="true"> · </span>Three ways to move your brief forward</>}>
      {mode === 'walkthrough' ? <>
        <div className="updates-step-meta"><span>PRODUCT UPDATES</span><span aria-live="polite" aria-atomic="true">{step + 1} of {release.features.length}: {feature.title}</span></div>
        <div className="updates-slide" key={feature.id}>
          <FeaturePreview kind={feature.preview} />
          <div className="updates-feature-copy"><h3>{feature.title}</h3><p>{feature.description}</p><p className="updates-location"><MapPin size={15} /><span>{feature.locationLabel}</span></p><button type="button" className="updates-explore" onClick={() => explore(feature)}>{feature.actionLabel}<ArrowRight size={15} /></button></div>
        </div>
        <footer className="updates-footer"><div className="updates-progress" aria-label="Walkthrough steps">{release.features.map((item, index) => <button type="button" key={item.id} aria-label={`Step ${index + 1}: ${item.title}`} aria-current={index === step ? 'step' : undefined} onClick={() => changeStep(index)}><span className={index === step ? 'current' : index < step ? 'complete' : ''} /></button>)}</div><div className="updates-controls"><button type="button" className="updates-secondary" onClick={() => changeStep(step - 1)} disabled={step === 0}><ArrowLeft size={15} />Back</button>{step === release.features.length - 1 ? <button type="button" className="updates-primary" onClick={close}>Got it<Check size={16} /></button> : <button type="button" className="updates-primary" onClick={() => changeStep(step + 1)}>Next<ArrowRight size={16} /></button>}</div></footer>
      </> : <>
        <div className="updates-overview-intro"><span className="updates-latest">Latest release</span><p>A smoother start. Clearer answers. A full picture of what changed.</p></div>
        <div className="updates-cards">{release.features.map((item) => <article key={item.id}><FeaturePreview kind={item.preview} compact /><h3>{item.title}</h3><p>{item.description}</p><p className="updates-location"><MapPin size={14} /><span>{item.locationLabel}</span></p><button type="button" className="updates-explore" onClick={() => explore(item)}>{item.actionLabel}<ArrowRight size={14} /></button></article>)}</div>
        <footer className="updates-footer"><span className="updates-footnote">Made for your next clear brief.</span><button type="button" className="updates-primary" onClick={() => { changeStep(0); setMode('walkthrough') }}>View walkthrough<ArrowRight size={16} /></button></footer>
      </>}
    </Modal>
    {hint && <aside className="updates-hint" role="status"><MapPin size={19} /><div><strong>Where to find it</strong><p>{hint}</p></div><button type="button" aria-label="Dismiss feature hint" onClick={() => setHint('')}><X size={17} /></button></aside>}
  </>
}

function FeaturePreview({ kind, compact = false }: { kind: ProductFeature['preview']; compact?: boolean }) {
  return <div className={`updates-preview ${compact ? 'compact' : ''}`} aria-hidden="true">
    <span className="updates-preview-caption">ILLUSTRATIVE PREVIEW</span>
    {kind === 'inputs' ? <div className="updates-input-flow"><div className="updates-input-stack"><span><FileText size={17} />PDF · DOCX · DOC</span><span><MessageSquareText size={17} />Text · MD · CSV</span><span><Mic size={17} /><i className="updates-wave">▂ ▅ ▃ ▇ ▄ ▆ ▂</i> Voice note</span></div><div className="updates-flow-arrow"><ArrowRight size={23} /></div><div className="updates-mini-brief"><span className="updates-mini-brand"><Sparkles size={17} />BriefReady</span><strong>Your next clear brief</strong><span className="updates-skeleton" /><span className="updates-skeleton short" /><p><CheckCircle2 size={13} />Ready for analysis</p></div></div> : kind === 'clarifications' ? <div className="updates-mini-form"><div className="updates-mini-form-head"><span><MessageSquareText size={16} />Client clarifications</span><small>1 question</small></div><strong>What is your target launch date?</strong><div className="updates-fake-field">We are aiming for the end of March.</div><div className="updates-form-bottom"><span><Link2 size={13} />Shareable form link</span><span className="updates-success"><CheckCircle2 size={13} />Response submitted</span></div></div> : <div className="updates-mini-versions"><div className="updates-mini-timeline"><span><GitBranch size={15} />Version 1</span><i /><span className="selected">Version 2</span><i /><span className="selected">Version 3</span></div><div className="updates-mini-diff"><div><span>COMPARING V2 → V3</span><p><Plus size={13} />Client dashboard added</p><p><GitBranch size={13} />Launch date modified</p><p className="updates-conflict"><TriangleAlert size={13} />Contradiction to review</p></div><svg viewBox="0 0 120 95"><path d="M22 24 C65 24 55 20 98 20 M22 24 C65 24 55 72 98 72 M22 70 C65 70 55 72 98 72" fill="none" stroke="#aa86d9" strokeWidth="2" /><path d="M22 70 Q62 40 98 20" fill="none" stroke="#bb7c55" strokeWidth="2" strokeDasharray="4 4" /><g fill="#fff" stroke="#7c3aed" strokeWidth="3"><circle cx="22" cy="24" r="8" /><circle cx="22" cy="70" r="8" /><circle cx="98" cy="20" r="8" /><circle cx="98" cy="72" r="8" /></g></svg></div></div>}
  </div>
}
