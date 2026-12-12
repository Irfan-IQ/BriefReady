import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'

export function HomePage() {
  return (
    <div className="home-page">
      <header className="home-nav">
        <Link to="/" className="home-wordmark"><span>Brief</span><strong>Ready.</strong></Link>
        <Link to="/app" className="primary-button">Open workspace</Link>
      </header>
      <section className="home-hero">
        <h1>Turn a vague client request into a <em>clear, actionable brief.</em></h1>
        <p>Paste the message. Get what's settled, what's shaky, and what to ask — every line backed by the client's own words.</p>
        <div className="home-hero-actions">
          <Link to="/app" className="primary-button">Try the sample request <ArrowRight size={14} /></Link>
          <Link to="/app" className="secondary-button">Open workspace</Link>
        </div>
      </section>
      <section className="home-placeholder">
        <p>Marketing page content is being built in phase 2.</p>
      </section>
    </div>
  )
}
