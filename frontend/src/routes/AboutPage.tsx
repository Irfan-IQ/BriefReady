import './about.css'

type TeamMember = {
  number: string
  initials: string
  name: string
  role: string
  githubUrl: string
  linkedinUrl: string
}

const teamMembers: TeamMember[] = [
  { number: '01', initials: 'SK', name: 'Siddharth Krishna S', role: 'Backend Development', githubUrl: 'https://github.com/siddharthbuilds', linkedinUrl: 'https://www.linkedin.com/in/siddharthkrishna07/' },
  { number: '02', initials: 'AR', name: 'Adhitya R', role: 'Backend Development', githubUrl: 'https://github.com/adhityarangaraj', linkedinUrl: 'https://www.linkedin.com/in/adhitya-r-241450406/' },
  { number: '03', initials: 'IH', name: 'Irfan Ul Haq N', role: 'AI/ML & Agentic Systems', githubUrl: 'https://github.com/Irfan-IQ/', linkedinUrl: 'https://www.linkedin.com/in/irfan-ul-haq-9298b332a/' },
  { number: '04', initials: 'MS', name: 'Mohan S', role: 'Frontend Development', githubUrl: 'https://github.com/msmohan2007-web', linkedinUrl: 'https://www.linkedin.com/in/mohan-s-969a09384/' },
  { number: '05', initials: 'GN', name: 'Gokul Nath N', role: 'Design & UI/UX', githubUrl: 'https://github.com/gokulnov1907-debug', linkedinUrl: 'https://www.linkedin.com/in/gokul-nath-n/' },
]

function GeometricMotif({ variant }: { variant: string }) {
  switch (variant) {
    case '01':
      return (
        <svg className="br-team-geo" viewBox="0 0 112 112" aria-hidden="true" fill="none">
          <rect x="20" y="20" width="72" height="72" rx="18" stroke="currentColor" strokeWidth="1.2" opacity=".55" />
          <rect x="26" y="26" width="60" height="60" rx="15" stroke="currentColor" strokeWidth="1.2" strokeDasharray="4 4" transform="rotate(45 56 56)" opacity=".75" />
          <circle cx="56" cy="12" r="2.5" fill="currentColor" opacity=".7" />
          <circle cx="56" cy="100" r="2.5" fill="currentColor" opacity=".7" />
        </svg>
      )
    case '02':
      return (
        <svg className="br-team-geo" viewBox="0 0 112 112" aria-hidden="true" fill="none">
          <polygon points="56,12 94,34 94,78 56,100 18,78 18,34" stroke="currentColor" strokeWidth="1.2" opacity=".58" />
          <circle cx="56" cy="56" r="36" stroke="currentColor" strokeWidth="1.2" strokeDasharray="5 5" opacity=".75" />
          <circle cx="94" cy="56" r="2.5" fill="currentColor" opacity=".7" />
          <circle cx="18" cy="56" r="2.5" fill="currentColor" opacity=".7" />
        </svg>
      )
    case '03':
      return (
        <svg className="br-team-geo" viewBox="0 0 112 112" aria-hidden="true" fill="none">
          <ellipse cx="56" cy="56" rx="46" ry="22" stroke="currentColor" strokeWidth="1.2" transform="rotate(-28 56 56)" opacity=".68" />
          <ellipse cx="56" cy="56" rx="46" ry="22" stroke="currentColor" strokeWidth="1.2" transform="rotate(28 56 56)" opacity=".48" />
          <circle cx="20" cy="36" r="2.5" fill="currentColor" opacity=".75" />
          <circle cx="92" cy="76" r="2.5" fill="currentColor" opacity=".75" />
        </svg>
      )
    case '04':
      return (
        <svg className="br-team-geo" viewBox="0 0 112 112" aria-hidden="true" fill="none">
          <circle cx="56" cy="56" r="42" stroke="currentColor" strokeWidth="1.2" opacity=".52" />
          <rect x="24" y="24" width="64" height="64" rx="14" stroke="currentColor" strokeWidth="1.2" transform="rotate(15 56 56)" opacity=".72" />
          <line x1="56" y1="8" x2="56" y2="18" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" opacity=".75" />
          <line x1="56" y1="94" x2="56" y2="104" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" opacity=".75" />
        </svg>
      )
    default:
      return (
        <svg className="br-team-geo" viewBox="0 0 112 112" aria-hidden="true" fill="none">
          <circle cx="56" cy="56" r="44" stroke="currentColor" strokeWidth="1.2" strokeDasharray="3 5" opacity=".72" />
          <circle cx="48" cy="56" r="32" stroke="currentColor" strokeWidth="1.2" opacity=".48" />
          <circle cx="64" cy="56" r="32" stroke="currentColor" strokeWidth="1.2" opacity=".48" />
          <circle cx="56" cy="12" r="2.5" fill="currentColor" opacity=".75" />
        </svg>
      )
  }
}

function GitHubIcon() {
  return <svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><path d="M12 .5a11.5 11.5 0 0 0-3.64 22.41c.58.11.79-.25.79-.56v-2.02c-3.22.7-3.9-1.37-3.9-1.37-.53-1.34-1.29-1.7-1.29-1.7-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.76 2.7 1.25 3.36.96.1-.75.4-1.25.73-1.53-2.57-.29-5.28-1.29-5.28-5.74 0-1.27.45-2.3 1.19-3.12-.12-.29-.52-1.48.11-3.08 0 0 .97-.31 3.16 1.19a11 11 0 0 1 5.75 0c2.19-1.5 3.16-1.19 3.16-1.19.63 1.6.23 2.79.11 3.08.74.82 1.19 1.85 1.19 3.12 0 4.46-2.71 5.44-5.29 5.73.42.36.79 1.05.79 2.12v3.14c0 .31.21.68.8.56A11.5 11.5 0 0 0 12 .5Z" /></svg>
}

function LinkedInIcon() {
  return <svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><path d="M20.45 2H3.55C2.69 2 2 2.68 2 3.52v16.96c0 .84.69 1.52 1.55 1.52h16.9c.86 0 1.55-.68 1.55-1.52V3.52c0-.84-.69-1.52-1.55-1.52ZM7.93 18.75H4.98V9.2h2.95v9.55ZM6.45 7.9a1.71 1.71 0 1 1 0-3.42 1.71 1.71 0 0 1 0 3.42Zm12.3 10.85H15.8V14.1c0-1.11-.02-2.54-1.55-2.54-1.55 0-1.79 1.21-1.79 2.46v4.73H9.51V9.2h2.83v1.3h.04c.39-.74 1.36-1.53 2.79-1.53 2.98 0 3.58 1.96 3.58 4.51v5.27Z" /></svg>
}

function TeamMemberCard({ member }: { member: TeamMember }) {
  return (
    <article className="br-team-card">
      <div className="br-team-card-top">
        <span className="br-team-number" aria-hidden="true">{member.number}</span>
        <span className="br-team-corner-accent" aria-hidden="true" />
      </div>

      <div className="br-team-emblem" aria-hidden="true">
        <GeometricMotif variant={member.number} />
        <span className="br-team-monogram">{member.initials}</span>
      </div>

      <div className="br-team-card-copy">
        <h3>{member.name}</h3>
        <p>{member.role}</p>
      </div>

      <div className="br-team-socials">
        <a
          href={member.githubUrl}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`${member.name} on GitHub (opens in a new tab)`}
          title={`${member.name} on GitHub`}
          className="br-team-social br-team-github"
        >
          <GitHubIcon />
        </a>
        <a
          href={member.linkedinUrl}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`${member.name} on LinkedIn (opens in a new tab)`}
          title={`${member.name} on LinkedIn`}
          className="br-team-social br-team-linkedin"
        >
          <LinkedInIcon />
        </a>
      </div>
    </article>
  )
}

export function AboutPage() {
  return (
    <div className="br-about-page">
      <header className="br-about-intro">
        <span className="br-about-eyebrow">ABOUT US</span>
        <h1>Meet the team behind <span>BriefReady</span></h1>
        <p>
          BriefReady helps turn ambiguous client requests into clear, evidence-backed and actionable project briefs.
          Built by a team passionate about simplifying the journey from requirements to execution.
        </p>
      </header>

      <section className="br-team-section" aria-labelledby="br-team-heading">
        <div className="br-team-heading">
          <h2 id="br-team-heading">Team Rosters</h2>
          <p>Core Team Members &amp; Responsibilities</p>
        </div>
        <div className="br-team-grid">
          {teamMembers.map((member) => (
            <TeamMemberCard key={member.number} member={member} />
          ))}
        </div>
      </section>
    </div>
  )
}
