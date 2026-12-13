import { useMemo, useState, type ReactNode } from 'react'
import { ArrowDown, BrainCircuit, Database, GitBranch, Network, ShieldCheck, Sparkles } from 'lucide-react'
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

function Section({ id, eyebrow, title, children }: { id: string; eyebrow: string; title: string; children: ReactNode }) {
  return <section id={id} className="hood-section"><div className="hood-heading"><span>{eyebrow}</span><h2>{title}</h2></div>{children}</section>
}
function TechCard({ name, children }: { name: string; children: ReactNode }) { return <article className="hood-card tech-card"><TechnologyLogo name={name} size={40} /><div><h3>{name}</h3><p>{children}</p></div></article> }

export function UnderTheHoodPage() {
  const [clarificationPreset, setClarificationPreset] = useState<keyof typeof clarificationPresets>('balanced')
  const [technologyPreset, setTechnologyPreset] = useState<keyof typeof technologyPresets>('balanced')
  const rankedQuestions = useMemo(() => topsis(normalise(clarificationPresets[clarificationPreset])), [clarificationPreset])
  const rankedStacks = useMemo(() => { const weights = normalise(technologyPresets[technologyPreset]); return stacks.map((item) => ({ ...item, score: item.scores.reduce((sum, score, i) => sum + score * weights[i], 0) })).sort((a, b) => b.score - a.score) }, [technologyPreset])
  return <div className="hood-page">
    <header className="hood-hero"><span className="hood-eyebrow">THE ENGINE BEHIND BRIEFREADY</span><h1>Built for clarity. <em>Engineered for execution.</em></h1><p>Turn ambiguous requests into clear briefs, useful questions, and practical plans.</p><div className="hood-pillars"><b><BrainCircuit />Hybrid extraction</b><b><ShieldCheck />Evidence-backed</b><b><Network />Deterministic decisions</b><b><Database />Persistent context</b></div></header>
    <nav className="hood-anchor-nav" aria-label="Under the Hood sections">{[['stack','Technology Stack'],['architecture','Architecture'],['extraction','Extraction'],['engines','Decision Engines'],['context','Project Context']].map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</nav>

    <Section id="why" eyebrow="WHY IT EXISTS" title="From intent to action"><p className="hood-lead">Make the unknowns visible before implementation.</p><div className="hood-grid three"><TechCard name="Understand">Separate facts from assumptions.</TechCard><TechCard name="Clarify">Prioritise unanswered questions.</TechCard><TechCard name="Execute">Build briefs and task plans.</TechCard></div></Section>

    <Section id="stack" eyebrow="TECHNOLOGY STACK" title="The technologies powering BriefReady"><div className="hood-stack-groups"><div><h3>Frontend</h3><div className="hood-grid three"><TechCard name="React">Workspace and review UI.</TechCard><TechCard name="TypeScript">Typed client contracts.</TechCard><TechCard name="Vite">Build tooling.</TechCard><TechCard name="React Router">Application routes.</TechCard></div></div><div><h3>Backend and language processing</h3><div className="hood-grid three"><TechCard name="Python">Analysis and ranking engines.</TechCard><TechCard name="FastAPI">Validated API boundary.</TechCard><TechCard name="PostgreSQL">Projects and history.</TechCard><TechCard name="Google Gemini">Semantic extraction.</TechCard><TechCard name="spaCy + Regex">Linguistic and explicit-pattern extraction.</TechCard></div></div></div></Section>

    <Section id="architecture" eyebrow="SYSTEM ARCHITECTURE" title="A clear path from request to output"><div className="hood-architecture">{[['01','Prepare','Validate and preserve the source'],['02','Extract','Combine semantic, linguistic, and pattern signals'],['03','Verify','Compare findings and retain evidence'],['04','Decide','Rank questions, stacks, and dependencies'],['05','Remember','Keep project history and brief versions']].map(([num,title,copy], index, items) => <article key={num} className="architecture-layer"><span>{num}</span><div><h3>{title}</h3><p>{copy}</p></div>{index < items.length - 1 && <ArrowDown aria-hidden="true" />}</article>)}</div></Section>

    <Section id="extraction" eyebrow="HYBRID REQUIREMENT EXTRACTION" title="Three extraction methods. One evidence-backed understanding."><div className="hood-grid three"><TechCard name="Google Gemini">Understands client intent, requested features and contextual ambiguity, returning structured extraction data.</TechCard><TechCard name="spaCy">Uses linguistic structures and conservative rules as an independent non-LLM extractor.</TechCard><TechCard name=".* Regex">Detects explicit quantities, dates, deadlines and other recognisable constraints deterministically.</TechCard></div><article className="hood-card hood-wide"><GitBranch /><div><h3>Comparison and Reconciliation Engine</h3><p>Results are compared against the preserved source text. Supported findings receive evidence spans; disagreements remain unclear unless the implemented reconciliation path can select a supported finding. Multiple methods improve cross-checking, not a guarantee of accuracy.</p></div></article><div className="hood-example"><b>Illustrative example</b><p>“Build an e-commerce website with no more than five pages. It should support online payments.”</p><span>Gemini: e-commerce and payments</span><span>spaCy: website actions and entities</span><span>Regex: maximum five pages</span></div></Section>

    <Section id="classification" eyebrow="EVIDENCE-BACKED CLASSIFICATION" title="Every requirement has a reason to exist."><div className="hood-grid three"><article className="hood-card status confirmed"><h3>Confirmed</h3><p>Explicitly supported by the client’s request and linked to source evidence.</p></article><article className="hood-card status vague"><h3>Vague</h3><p>Mentioned, but not specific enough for confident implementation.</p></article><article className="hood-card status missing"><h3>Missing</h3><p>Not provided; represented as a clarification need without invented evidence.</p></article></div><div className="hood-example"><b>“I need a website with online payments.”</b><p><strong>Confirmed:</strong> Website must support online payments. &nbsp; <strong>Vague:</strong> Which payment gateway? &nbsp; <strong>Missing:</strong> Delivery deadline.</p></div></Section>

    <Section id="engines" eyebrow="DECISION ENGINES" title="Not every unanswered question is equally important."><div className="hood-algorithm"><div><span className="hood-algorithm-name">TOPSIS</span><h3>Technique for Order Preference by Similarity to Ideal Solution</h3><p>The deterministic ranking engine scores questions by business impact, dependency blocking, urgency, scope ambiguity and rework risk. It can rerank existing questions without another Gemini request.</p><p className="formula">Cᵢ = Dᵢ⁻ / (Dᵢ⁺ + Dᵢ⁻)</p></div><div className="hood-criteria">{criteria.map((item) => <span key={item}>{item}</span>)}</div></div><div className="hood-demo"><div className="hood-demo-head"><b>Illustrative TOPSIS ranking</b><div>{(Object.keys(clarificationPresets) as Array<keyof typeof clarificationPresets>).map((item) => <button className={item === clarificationPreset ? 'selected' : ''} onClick={() => setClarificationPreset(item)} key={item}>{item}</button>)}</div></div>{rankedQuestions.map((item, index) => <div className="rank-row" key={item.name}><b>0{index + 1}</b><span>{item.name}</span><strong>{item.score.toFixed(3)}</strong></div>)}</div>
      <div className="hood-action"><div><span className="hood-algorithm-name">DAG + KAHN’S ALGORITHM</span><h3>From requirements to the right execution order.</h3><p>Actionable Draft models task prerequisites as a directed acyclic graph. Kahn’s algorithm processes zero-in-degree tasks, updates dependents and detects cycles—producing a valid topological order in O(V + E).</p></div><ol><li>Define project requirements</li><li>Design database schema</li><li>Implement authentication <small>Awaiting: authentication approach</small></li><li>Integrate payment gateway</li><li>Build frontend interface</li><li>Testing and deployment</li></ol></div>
      <div className="hood-mcda"><span className="hood-algorithm-name">MCDA · MULTI-CRITERIA DECISION ANALYSIS</span><h3>The best technology stack depends on your priorities.</h3><p>Candidate stacks are rule-based, matched to project features and checked for compatibility. Scores use development speed, deployment simplicity, scalability, cost efficiency, maintainability and team familiarity.</p><div className="hood-demo-head"><b>Illustrative weighted ranking</b><div>{(['speed','scale','budget'] as Array<keyof typeof technologyPresets>).map((item) => <button className={item === technologyPreset ? 'selected' : ''} onClick={() => setTechnologyPreset(item)} key={item}>{item === 'speed' ? 'Faster development' : item === 'scale' ? 'Scalability' : 'Cost efficiency'}</button>)}</div></div>{rankedStacks.map((item, index) => <div className="stack-rank" key={item.name}><TechnologyLogo name={item.logos} size={30} /><span><b>{index === 0 ? 'Recommended · ' : ''}{item.name}</b><small>{techCriteria.map((criterion, i) => `${criterion}: ${item.scores[i].toFixed(2)}`).join(' · ')}</small></span><strong>{item.score.toFixed(3)}</strong></div>)}</div></Section>

    <Section id="context" eyebrow="PROJECT CONTEXT AND HISTORY" title="Multiple conversations. One shared understanding."><div className="hood-context"><article>Conversation 01<br/><b>Initial requirements</b><p>“Build an e-commerce website with product listings and payments.”</p></article><article className="context-core"><Database /><b>Shared Project Context</b><p>Original request · identified requirements · unresolved questions · relevant decisions · latest available brief</p></article><article>Conversation 02<br/><b>Further clarification</b><p>“Use Stripe for payments and include order tracking.”</p></article></div><p className="hood-lead">Project routes, SQLAlchemy models and PostgreSQL persistence retain relevant project history. The context builder uses stored knowledge as background rather than treating every historical message as unlimited prompt content.</p><div className="hood-version"><b>Initial brief</b><ArrowDown /><b>Client clarifications</b><ArrowDown /><b>Updated brief</b></div></Section>

    <footer className="hood-closing"><Sparkles /><p>“BriefReady uses AI to understand the request, deterministic algorithms to organise decisions, and persistent project context to maintain continuity throughout development.”</p></footer>
  </div>
}
