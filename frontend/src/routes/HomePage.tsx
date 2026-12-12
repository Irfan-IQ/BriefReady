import { Link } from 'react-router-dom'
import { useState } from 'react'
import {
  ArrowRight, FileText, HelpCircle, ListChecks, Layers,
  Mail, FileUp, Mic, PhoneCall, GitBranch, History, Users,
  CheckCircle2, AlertTriangle, Circle,
} from 'lucide-react'

export default function HomePage() {
  return (
    <div className="home-page">
      <HomeNav />
      <Hero />
      <ProblemStrip />
      <HowItWorks />
      <FourOutputs />
      <EvidenceProof />
      <InputSources />
      <GmailSection />
      <ProjectsSection />
      <AudienceStrip />
      <FinalCta />
      <HomeFooter />
    </div>
  )
}

function HomeNav() {
  return (
    <header className="home-nav">
      <Link to="/" className="home-wordmark"><span>Brief</span><strong>Ready.</strong></Link>
      <nav className="home-nav-links" aria-label="Home navigation">
        <a href="#how">How it works</a>
        <a href="#outputs">Outputs</a>
        <a href="#gmail">Gmail</a>
        <a href="#audience">For teams</a>
      </nav>
      <Link to="/app" className="primary-button">Open workspace</Link>
    </header>
  )
}

function Hero() {
  return (
    <section className="home-hero">
      <div className="home-hero-copy">
        <h1>Turn a vague client request into a <em>clear, actionable brief.</em></h1>
        <p>Paste the message. Get what's settled, what's shaky, and what to ask — every line backed by the client's own words.</p>
        <div className="home-hero-actions">
          <Link to="/app" className="primary-button">Try the sample request <ArrowRight size={14} /></Link>
          <Link to="/app" className="secondary-button">Open workspace</Link>
        </div>
        <p className="home-hero-trust">Mock mode is on by default. No account. No data sent anywhere.</p>
      </div>
      <HeroDemo />
    </section>
  )
}

function HeroDemo() {
  return (
    <div className="hero-demo" aria-hidden="true">
      <div className="hero-demo-head">
        <span className="hero-demo-chip">Client email</span>
        <span className="hero-demo-chip subtle">Read-only preview</span>
      </div>
      <p className="hero-demo-body">
        Hey, we need a landing site for the bakery launch.{' '}
        <span className="hl hl-confirmed demo-fade-1">Not more than 3 pages</span>, and it should look{' '}
        <span className="hl hl-unclear demo-fade-2">modern</span>. We want to take orders online —
        <span className="hl hl-missing demo-fade-3">&nbsp;payment setup TBD</span>. Launch by end of month.
      </p>
      <ul className="hero-demo-chips">
        <li className="demo-fade-1"><CheckCircle2 size={14} /> <span>Confirmed</span><em>“Not more than 3 pages”</em></li>
        <li className="demo-fade-2"><AlertTriangle size={14} /> <span>Unclear</span><em>“modern” — needs a reference</em></li>
        <li className="demo-fade-3"><Circle size={14} /> <span>Missing</span><em>Payment gateway not named</em></li>
      </ul>
    </div>
  )
}

function ProblemStrip() {
  const items = [
    { n: '01', title: 'A simple request, many gaps', body: 'Clients write in plain language. Half of the brief is implied, the other half is missing.' },
    { n: '02', title: 'Sort what\'s stated, vague and missing', body: 'Three extractors read the message, cross-check each other, and classify every detail.' },
    { n: '03', title: 'Get clarity before you build', body: 'A brief grounded in the client\'s own words. Questions ready for the ones that aren\'t.' },
  ]
  return (
    <section className="home-strip" aria-labelledby="problem-heading">
      <h2 id="problem-heading" className="home-section-title">From message to clarity.</h2>
      <ol className="numbered-cards">
        {items.map((item) => (
          <li key={item.n}>
            <span className="numbered-badge">{item.n}</span>
            <div>
              <strong>{item.title}</strong>
              <p>{item.body}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}

function HowItWorks() {
  const steps = [
    { label: 'Capture', detail: 'Pasted text, Gmail message, or thread.' },
    { label: 'Normalise', detail: 'Clean whitespace, keep original spans.' },
    { label: 'Extract', detail: 'LLM, NLP and Regex run in parallel.' },
    { label: 'Reconcile', detail: 'Overlap check between the three extractors.' },
    { label: 'Classify', detail: 'Each finding tagged Confirmed, Unclear or Missing.' },
    { label: 'Deliver', detail: 'Brief, questions, plan and stack — every line cited.' },
  ]
  const [active, setActive] = useState(2)
  return (
    <section className="home-how" id="how" aria-labelledby="how-heading">
      <h2 id="how-heading" className="home-section-title">How it works.</h2>
      <p className="home-section-sub">One pipeline. No step hidden behind a wall of jargon.</p>
      <ol className="pipeline" role="list">
        {steps.map((step, index) => (
          <li
            key={step.label}
            className={`pipeline-step ${active === index ? 'active' : ''}`}
            onMouseEnter={() => setActive(index)}
            onFocus={() => setActive(index)}
            tabIndex={0}
          >
            <span className="pipeline-dot">{String(index + 1).padStart(2, '0')}</span>
            <strong>{step.label}</strong>
            {index < steps.length - 1 && <span className="pipeline-arrow" aria-hidden>→</span>}
          </li>
        ))}
      </ol>
      <div className="pipeline-detail" role="status" aria-live="polite">
        <strong>{steps[active].label}.</strong> {steps[active].detail}
      </div>
      <div className="pipeline-branch">
        <div className="branch-diamond">All three agree?</div>
        <div className="branch-paths">
          <span className="branch-yes">Yes → Confirmed</span>
          <span className="branch-no">Partial → Unclear, re-check</span>
        </div>
      </div>
    </section>
  )
}

function FourOutputs() {
  const outputs = [
    { icon: <FileText size={18} />, title: 'Verified brief', snippet: 'Pages: 3 (max)', note: 'Each line linked to a quote.', to: '/app' },
    { icon: <HelpCircle size={18} />, title: 'Clarifying questions', snippet: 'Which payment gateway…?', note: 'TOPSIS-ranked. Copy-ready message.', pill: 'High', to: '/app' },
    { icon: <ListChecks size={18} />, title: 'Action plan', snippet: 'API endpoints → Database', note: 'Dependency DAG, stages, blockers.', to: '/app' },
    { icon: <Layers size={18} />, title: 'Stack recommendation', snippet: 'MERN · 92 / 100', note: 'Re-ranks live by your priority.', to: '/app' },
  ]
  return (
    <section className="home-outputs" id="outputs" aria-labelledby="outputs-heading">
      <h2 id="outputs-heading" className="home-section-title">Four outputs. Every one evidence-first.</h2>
      <div className="outputs-grid">
        {outputs.map((item) => (
          <Link key={item.title} to={item.to} className="output-card">
            <span className="output-icon">{item.icon}</span>
            <strong>{item.title}</strong>
            <div className="output-snippet">
              <code>{item.snippet}</code>
              {item.pill && <span className="output-pill">{item.pill}</span>}
            </div>
            <p>{item.note}</p>
          </Link>
        ))}
      </div>
    </section>
  )
}

function EvidenceProof() {
  return (
    <section className="home-proof" aria-labelledby="proof-heading">
      <h2 id="proof-heading" className="home-section-title">No assumption becomes a requirement.</h2>
      <div className="proof-split">
        <article className="proof-source">
          <span className="proof-label">Original request</span>
          <p>
            Need a landing site for the bakery launch.{' '}
            <mark className="hl-confirmed">Not more than 3 pages</mark>, looks{' '}
            <mark className="hl-unclear">modern</mark>, orders online —
            <mark className="hl-missing">&nbsp;payment setup TBD</mark>.
          </p>
        </article>
        <article className="proof-findings">
          <span className="proof-label">Findings</span>
          <ul>
            <li><span className="status-dot status-dot-confirmed" /> <strong>3-page limit.</strong> <em>“Not more than 3 pages”</em></li>
            <li><span className="status-dot status-dot-unclear" /> <strong>Visual style vague.</strong> <em>“modern”</em> — ask for references.</li>
            <li><span className="status-dot status-dot-missing" /> <strong>Payment gateway not chosen.</strong> No quote.</li>
          </ul>
        </article>
      </div>
      <p className="proof-caption">Hover a finding in the workspace → its source span glows. Nothing is on the brief that the client did not say.</p>
    </section>
  )
}

function InputSources() {
  const items = [
    { icon: <FileText size={16} />, label: 'Paste text', ready: true },
    { icon: <Mail size={16} />, label: 'Gmail', ready: true },
    { icon: <FileUp size={16} />, label: 'PDF', ready: false },
    { icon: <Mic size={16} />, label: 'Voice note', ready: false },
    { icon: <PhoneCall size={16} />, label: 'Call recording', ready: false },
  ]
  return (
    <section className="home-inputs" aria-labelledby="inputs-heading">
      <h2 id="inputs-heading" className="home-section-title">Any input, one pipeline.</h2>
      <ul className="input-chips">
        {items.map((item) => (
          <li key={item.label} className={item.ready ? 'ready' : 'soon'}>
            {item.icon}
            <span>{item.label}</span>
            {!item.ready && <em>Coming soon</em>}
          </li>
        ))}
      </ul>
    </section>
  )
}

function GmailSection() {
  return (
    <section className="home-gmail" id="gmail" aria-labelledby="gmail-heading">
      <div>
        <h2 id="gmail-heading" className="home-section-title">Gmail, without surprises.</h2>
        <p className="home-section-sub">Read client mail → analyse → draft a clarification reply → you review and send.</p>
        <p className="home-gmail-promise"><strong>Drafts only.</strong> BriefReady never sends email.</p>
      </div>
      <ol className="gmail-flow" role="list">
        <li><span>01</span>Read inbox metadata</li>
        <li><span>02</span>Import a selected message or thread</li>
        <li><span>03</span>Analyse through the same pipeline</li>
        <li><span>04</span>Preview a reply, create a Gmail draft</li>
      </ol>
    </section>
  )
}

function ProjectsSection() {
  return (
    <section className="home-projects" aria-labelledby="projects-heading">
      <h2 id="projects-heading" className="home-section-title">Projects, context and change tracking.</h2>
      <div className="projects-grid">
        <article>
          <GitBranch size={18} className="home-icon" aria-hidden />
          <strong>Shared project context</strong>
          <p>Background and preferences carry across every chat in a project.</p>
        </article>
        <article>
          <History size={18} className="home-icon" aria-hidden />
          <strong>Brief versions</strong>
          <p>v1 → v2 → v3. Every edit lands as a new version. Nothing overwritten.</p>
        </article>
        <article>
          <ListChecks size={18} className="home-icon" aria-hidden />
          <strong>What changed</strong>
          <p>Compare runs and brief versions as scope shifts between client replies.</p>
        </article>
      </div>
    </section>
  )
}

function AudienceStrip() {
  return (
    <section className="home-audience" id="audience" aria-labelledby="audience-heading">
      <h2 id="audience-heading" className="home-section-title">Built for people who work with clients.</h2>
      <ul className="audience-chips">
        <li><Users size={14} /> Freelancers</li>
        <li><Users size={14} /> Small teams</li>
        <li><Users size={14} /> Agencies</li>
      </ul>
    </section>
  )
}

function FinalCta() {
  return (
    <section className="home-cta">
      <h2>Stop guessing what the client meant.</h2>
      <p>Open the workspace, paste a request, read the brief. No account needed in sample mode.</p>
      <div className="home-hero-actions">
        <Link to="/app" className="primary-button">Open workspace <ArrowRight size={14} /></Link>
      </div>
    </section>
  )
}

function HomeFooter() {
  return (
    <footer className="home-footer">
      <span>BriefReady</span>
      <a href="https://github.com/" target="_blank" rel="noreferrer">Open-source roadmap</a>
    </footer>
  )
}
