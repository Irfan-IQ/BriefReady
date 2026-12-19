import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  ArrowRight, Brain, BrainCircuit, ClipboardCheck, ClipboardList, Cpu, Database,
  FileAudio, FileInput, FileSpreadsheet, FileText, GitCompare, History, KeyRound,
  Mail, Network, Plug, SearchCheck, Share2, ShieldCheck, Sparkles, Workflow,
} from 'lucide-react'
import { TechnologyLogo } from '../components/TechnologyLogo'
import { clarificationPresets } from '../lib/clarificationPresets'
import { technologyPresets } from '../lib/technologyPresets'
import './under-the-hood.css'

type Weights = Record<string, number>
const topsisQuestions = [
  { name: 'Which payment gateway should be integrated?', scores: [1, 1, .6, .8, 1] },
  { name: 'How should users authenticate?', scores: [.9, .9, .5, .8, .9] },
  { name: 'What are the preferred brand colours?', scores: [.3, .1, .2, .5, .2] },
]
const criteria = ['Business impact', 'Dependency blocking', 'Urgency', 'Scope ambiguity', 'Rework risk']
const stacks = [
  { name: 'React + FastAPI + PostgreSQL', logos: 'React + FastAPI + PostgreSQL', scores: [.86, .78, .84, .83, .86, .62] },
  { name: 'React + Node.js + PostgreSQL', logos: 'React + Node.js + PostgreSQL', scores: [.82, .8, .8, .8, .78, .75] },
  { name: 'Next.js + Node.js + MongoDB', logos: 'Next.js + Node.js + MongoDB', scores: [.88, .86, .84, .72, .76, .73] },
]
const techCriteria = ['Development speed', 'Deployment simplicity', 'Scalability', 'Cost efficiency', 'Maintainability', 'Team familiarity']

function normalise(values: Weights) { const total = Object.values(values).reduce((sum, item) => sum + item, 0); return Object.values(values).map((item) => item / total) }
function topsis(weights: number[]) {
  const denominators = weights.map((_, i) => Math.sqrt(topsisQuestions.reduce((sum, q) => sum + q.scores[i] ** 2, 0)))
  const weighted = topsisQuestions.map((q) => q.scores.map((score, i) => score / denominators[i] * weights[i]))
  const positive = weights.map((_, i) => Math.max(...weighted.map((row) => row[i])))
  const negative = weights.map((_, i) => Math.min(...weighted.map((row) => row[i])))
  return topsisQuestions.map((q, row) => {
    const fromPositive = Math.sqrt(weighted[row].reduce((sum, value, i) => sum + (value - positive[i]) ** 2, 0))
    const fromNegative = Math.sqrt(weighted[row].reduce((sum, value, i) => sum + (value - negative[i]) ** 2, 0))
    return { ...q, score: fromNegative / (fromPositive + fromNegative) }
  }).sort((a, b) => b.score - a.score)
}

const navItems = [
  { id: 'pipeline', label: 'Pipeline', icon: Workflow },
  { id: 'stack', label: 'Technology Stack', icon: Cpu },
  { id: 'conversion', label: 'Input Conversion', icon: FileInput },
  { id: 'extraction', label: 'Extraction & Verification', icon: SearchCheck },
  { id: 'engines', label: 'Decision Engines', icon: Brain },
  { id: 'forms', label: 'Clarification Forms', icon: ClipboardList },
  { id: 'context', label: 'Context & Versioning', icon: History },
  { id: 'platform', label: 'Integrations & Platform', icon: Plug },
] as const

function Section({ id, eyebrow, title, lead, children }: { id: string; eyebrow: string; title: string; lead?: string; children: ReactNode }) {
  return (
    <section id={id} className="hood-section">
      <div className="hood-heading"><span>{eyebrow}</span><h2>{title}</h2>{lead && <p className="hood-lead">{lead}</p>}</div>
      {children}
    </section>
  )
}
function TechCard({ name, icon, children }: { name: string; icon?: ReactNode; children: ReactNode }) {
  return (
    <article className="hood-card tech-card">
      {icon ?? <TechnologyLogo name={name} size={34} />}
      <div><h3>{name}</h3><p>{children}</p></div>
    </article>
  )
}
function FeatureCard({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <article className="hood-card feature-card">
      <span className="feature-icon">{icon}</span>
      <h3>{title}</h3>
      <p>{children}</p>
    </article>
  )
}

export function UnderTheHoodPage() {
  const [clarificationPreset, setClarificationPreset] = useState<keyof typeof clarificationPresets>('balanced')
  const [technologyPreset, setTechnologyPreset] = useState<keyof typeof technologyPresets>('balanced')
  const [activeSection, setActiveSection] = useState<string>(navItems[0].id)
  const rankedQuestions = useMemo(() => topsis(normalise(clarificationPresets[clarificationPreset])), [clarificationPreset])
  const rankedStacks = useMemo(() => { const weights = normalise(technologyPresets[technologyPreset]); return stacks.map((item) => ({ ...item, score: item.scores.reduce((sum, score, i) => sum + score * weights[i], 0) })).sort((a, b) => b.score - a.score) }, [technologyPreset])

  useEffect(() => {
    const targets = navItems.map(({ id }) => document.getElementById(id)).filter((el): el is HTMLElement => !!el)
    if (targets.length === 0) return
    const observer = new IntersectionObserver((entries) => {
      const visible = entries.filter((entry) => entry.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)
      if (visible[0]) setActiveSection(visible[0].target.id)
    }, { rootMargin: '-110px 0px -65% 0px', threshold: 0 })
    targets.forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [])

  return <div className="hood-page">
    <header className="hood-hero">
      <span className="hood-eyebrow">THE ENGINE BEHIND BRIEFREADY</span>
      <h1>Built for clarity. <em>Engineered for execution.</em></h1>
      <p>Whatever a client sends, however it arrives, becomes a clear, evidence-backed brief — nothing slips through.</p>
      <div className="hood-pillars"><b><BrainCircuit />Hybrid extraction</b><b><ShieldCheck />Evidence-backed</b><b><Network />Deterministic decisions</b><b><Database />Persistent context</b></div>
    </header>

    <div className="hood-layout">
      <nav className="hood-sidenav" aria-label="Under the Hood sections">
        <span className="hood-sidenav-label">On this page</span>
        {navItems.map(({ id, label, icon: Icon }) => (
          <a key={id} href={`#${id}`} className={activeSection === id ? 'active' : ''} aria-current={activeSection === id ? 'true' : undefined}>
            <Icon aria-hidden="true" /><span>{label}</span>
          </a>
        ))}
      </nav>

      <div className="hood-main">
        <Section id="pipeline" eyebrow="SYSTEM PIPELINE" title="From raw request to tracked brief">
          <div className="hood-steps">
            {[
              { title: 'Convert', copy: 'Normalise PDFs, DOCX, audio and spreadsheets into clean text', icon: FileInput },
              { title: 'Extract', copy: 'Combine semantic, linguistic and pattern signals', icon: SearchCheck },
              { title: 'Verify', copy: 'Cross-check findings and keep evidence', icon: ShieldCheck },
              { title: 'Decide', copy: 'Rank questions, stacks and task order', icon: Brain },
              { title: 'Track', copy: 'Snapshot and compare changes across versions', icon: History },
              { title: 'Remember', copy: 'Persist context across conversations', icon: Database },
            ].map(({ title, copy, icon: Icon }, index, items) => (
              <div className="hood-step" key={title}>
                <article>
                  <span className="step-badge"><Icon aria-hidden="true" /></span>
                  <div><span className="step-index">{String(index + 1).padStart(2, '0')}</span><h3>{title}</h3><p>{copy}</p></div>
                </article>
                {index < items.length - 1 && <ArrowRight aria-hidden="true" className="hood-step-arrow" />}
              </div>
            ))}
          </div>
        </Section>

        <Section id="stack" eyebrow="TECHNOLOGY STACK" title="The technologies powering BriefReady"
          lead="A typed, modern frontend paired with a Python-native backend built for language and ranking work.">
          <div className="hood-stack-groups">
            <div>
              <h3>Frontend</h3>
              <div className="hood-grid four compact">
                <TechCard name="React">Workspace & review UI</TechCard>
                <TechCard name="TypeScript">Typed client contracts</TechCard>
                <TechCard name="Vite">Build tooling</TechCard>
                <TechCard name="React Router">Application routes</TechCard>
              </div>
            </div>
            <div>
              <h3>Backend & language processing</h3>
              <div className="hood-grid four compact">
                <TechCard name="FastAPI">Validated API boundary</TechCard>
                <TechCard name="PostgreSQL">Projects & history</TechCard>
                <TechCard name="SQLAlchemy">ORM & migrations</TechCard>
                <TechCard name="Google Gemini">Semantic extraction</TechCard>
                <TechCard name="Python">Analysis & ranking engines</TechCard>
                <TechCard name="spaCy + Regex">Linguistic & pattern extraction</TechCard>
              </div>
            </div>
          </div>
        </Section>

        <Section id="conversion" eyebrow="INPUT CONVERSION" title="Any format in, one clean source out"
          lead="Before extraction ever runs, every submission is normalised into plain text so the same pipeline handles it consistently.">
          <div className="hood-grid four compact">
            <FeatureCard icon={<FileText />} title="PDF">Extracts text while preserving document structure.</FeatureCard>
            <FeatureCard icon={<FileText />} title="DOCX">Reads Word briefs section by section.</FeatureCard>
            <FeatureCard icon={<FileAudio />} title="Audio">Transcribes voice notes and calls before extraction.</FeatureCard>
            <FeatureCard icon={<FileSpreadsheet />} title="CSV & Text">Normalises spreadsheets and plain text alike.</FeatureCard>
          </div>
        </Section>

        <Section id="extraction" eyebrow="HYBRID EXTRACTION & VERIFICATION" title="Three methods. One evidence-backed understanding."
          lead="Each method reads the request independently, then every finding is checked against the other two before it's trusted.">
          <div className="hood-grid three compact">
            <TechCard name="Google Gemini">Client intent, requested features & ambiguity</TechCard>
            <TechCard name="spaCy">Independent, non-LLM linguistic structure</TechCard>
            <TechCard name=".* Regex">Explicit quantities, dates & deadlines</TechCard>
          </div>
          <p className="hood-note">Results are reconciled against the source text: supported findings get an evidence span, disagreements stay unclear rather than guessed.</p>
          <div className="hood-status-row">
            <span className="status-chip confirmed">Confirmed — backed by evidence</span>
            <span className="status-chip vague">Vague — mentioned, not specific</span>
            <span className="status-chip missing">Missing — nothing invented</span>
          </div>
        </Section>

        <Section id="engines" eyebrow="DECISION ENGINES" title="Not every unanswered question is equally important."
          lead="Ranking, matching and sequencing run on deterministic algorithms — so the same inputs always produce the same decision, no model call required.">
          <div className="hood-algorithm">
            <div>
              <span className="hood-algorithm-name">TOPSIS</span>
              <h3>Order Preference by Similarity to Ideal Solution</h3>
              <p>Scores questions by impact, blocking, urgency, ambiguity and rework risk — and can rerank instantly, without another Gemini call.</p>
              <p className="formula">Cᵢ = Dᵢ⁻ / (Dᵢ⁺ + Dᵢ⁻)</p>
            </div>
            <div className="hood-criteria">{criteria.map((item) => <span key={item}>{item}</span>)}</div>
          </div>
          <div className="hood-demo">
            <div className="hood-demo-head"><b>Illustrative ranking</b><div>{(Object.keys(clarificationPresets) as Array<keyof typeof clarificationPresets>).map((item) => <button className={item === clarificationPreset ? 'selected' : ''} onClick={() => setClarificationPreset(item)} key={item}>{item}</button>)}</div></div>
            {rankedQuestions.map((item, index) => <div className="rank-row" key={item.name}><b>0{index + 1}</b><span>{item.name}</span><strong>{item.score.toFixed(3)}</strong></div>)}
          </div>

          <div className="hood-mcda">
            <span className="hood-algorithm-name">MCDA · MULTI-CRITERIA DECISION ANALYSIS</span>
            <h3>The best stack depends on your priorities.</h3>
            <p>Candidate stacks are rule-matched to project features, then scored across six criteria.</p>
            <div className="hood-demo-head"><b>Illustrative weighted ranking</b><div>{(['speed', 'scale', 'budget'] as Array<keyof typeof technologyPresets>).map((item) => <button className={item === technologyPreset ? 'selected' : ''} onClick={() => setTechnologyPreset(item)} key={item}>{item === 'speed' ? 'Faster development' : item === 'scale' ? 'Scalability' : 'Cost efficiency'}</button>)}</div></div>
            {rankedStacks.map((item, index) => <div className="stack-rank" key={item.name}><TechnologyLogo name={item.logos} size={28} /><span><b>{index === 0 ? 'Recommended · ' : ''}{item.name}</b><small>{techCriteria.map((criterion, i) => `${criterion}: ${item.scores[i].toFixed(2)}`).join(' · ')}</small></span><strong>{item.score.toFixed(3)}</strong></div>)}
          </div>

          <div className="hood-dag">
            <span className="hood-algorithm-name">DAG + KAHN'S ALGORITHM</span>
            <h3>From requirements to the right execution order</h3>
            <p>Task prerequisites form a directed acyclic graph; Kahn's algorithm produces a valid build order and flags cycles in <strong>O(V + E)</strong>.</p>
          </div>
        </Section>

        <Section id="forms" eyebrow="CLARIFICATION FORMS" title="Ranked questions become a form clients can actually answer"
          lead="The top-ranked questions don't just sit in a list — they become a shareable form, and every answer feeds straight back into the project.">
          <div className="hood-grid four compact">
            <FeatureCard icon={<ClipboardCheck />} title="Build">Top-ranked questions become structured form fields.</FeatureCard>
            <FeatureCard icon={<Share2 />} title="Share">A public link lets the client answer without an account.</FeatureCard>
            <FeatureCard icon={<ShieldCheck />} title="Validate">Responses are checked for completeness and type.</FeatureCard>
            <FeatureCard icon={<GitCompare />} title="Reconcile">Answers merge back into evidence and project context.</FeatureCard>
          </div>
        </Section>

        <Section id="context" eyebrow="PROJECT CONTEXT & VERSIONING" title="Multiple conversations. One tracked understanding."
          lead="Nothing starts from zero — every new message builds on everything the project already knows.">
          <div className="hood-context">
            <article>Conversation 01<br /><b>Initial requirements</b><p>"Build an e-commerce website with product listings and payments."</p></article>
            <article className="context-core"><Database /><b>Shared Project Context</b><p>Requirements · open questions · decisions · latest brief</p></article>
            <article>Conversation 02<br /><b>Further clarification</b><p>"Use Stripe and include order tracking."</p></article>
          </div>
          <p className="hood-note">Every brief update is saved as a snapshot, diffed and matched across conversations to surface what changed — and flag conflicting requests before they cause rework.</p>
        </Section>

        <Section id="platform" eyebrow="INTEGRATIONS & PLATFORM" title="Connected to where requests already happen"
          lead="BriefReady meets client conversations where they already live, and keeps every project locked to the account it belongs to.">
          <div className="hood-grid three compact">
            <FeatureCard icon={<Mail />} title="Gmail Integration">Imports client email threads directly into analysis.</FeatureCard>
            <FeatureCard icon={<KeyRound />} title="Authentication">JWT-based accounts keep projects scoped per user.</FeatureCard>
            <FeatureCard icon={<ShieldCheck />} title="Rate Limiting">Per-user limits protect the API from abuse.</FeatureCard>
          </div>
        </Section>

        <footer className="hood-closing"><Sparkles /><p>AI understands the request. Deterministic algorithms make the decisions. Persistent, versioned context keeps it all continuous — brief after brief.</p></footer>
      </div>
    </div>
  </div>
}