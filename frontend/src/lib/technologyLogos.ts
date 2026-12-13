// Resolves a technology name (as returned by the recommendation engine) to a
// local logo asset under /technology-logos/*.svg. Matching is case-insensitive
// and ignores punctuation, whitespace and common version suffixes.
//
// For compound names like "Node.js (Express)" the resolver returns multiple
// logos in source order so callers can render a balanced logo group.

export type LogoSource = 'devicon' | 'simpleicons'

export interface LogoAsset {
  key: string
  src: string
  label: string
  // simple-icons assets are monochrome and often need a brand tint applied via
  // CSS; devicon assets already carry brand colors.
  source: LogoSource
}

const BASE = '/technology-logos'

const asset = (key: string, file: string, label: string, source: LogoSource): LogoAsset => ({
  key,
  src: `${BASE}/${file}`,
  label,
  source,
})

// Canonical entries, keyed by a normalized slug.
const CATALOG: Record<string, LogoAsset> = {
  react: asset('react', 'react.svg', 'React', 'devicon'),
  reactnative: asset('reactnative', 'react-native.svg', 'React Native', 'devicon'),
  nextjs: asset('nextjs', 'nextjs.svg', 'Next.js', 'devicon'),
  vue: asset('vue', 'vue.svg', 'Vue.js', 'devicon'),
  angular: asset('angular', 'angular.svg', 'Angular', 'devicon'),
  svelte: asset('svelte', 'svelte.svg', 'Svelte', 'devicon'),
  sveltekit: asset('sveltekit', 'sveltekit.svg', 'SvelteKit', 'devicon'),
  nuxt: asset('nuxt', 'nuxt.svg', 'Nuxt.js', 'devicon'),
  html5: asset('html5', 'html5.svg', 'HTML5', 'devicon'),
  css3: asset('css3', 'css3.svg', 'CSS3', 'devicon'),
  javascript: asset('javascript', 'javascript.svg', 'JavaScript', 'devicon'),
  typescript: asset('typescript', 'typescript.svg', 'TypeScript', 'devicon'),
  tailwind: asset('tailwind', 'tailwind.svg', 'Tailwind CSS', 'devicon'),
  bootstrap: asset('bootstrap', 'bootstrap.svg', 'Bootstrap', 'devicon'),

  fastapi: asset('fastapi', 'fastapi.svg', 'FastAPI', 'devicon'),
  nodejs: asset('nodejs', 'nodejs.svg', 'Node.js', 'devicon'),
  express: asset('express', 'express.svg', 'Express', 'devicon'),
  django: asset('django', 'django.svg', 'Django', 'devicon'),
  flask: asset('flask', 'flask.svg', 'Flask', 'devicon'),
  nestjs: asset('nestjs', 'nestjs.svg', 'NestJS', 'devicon'),
  spring: asset('spring', 'spring.svg', 'Spring Boot', 'devicon'),
  laravel: asset('laravel', 'laravel.svg', 'Laravel', 'devicon'),
  rails: asset('rails', 'rails.svg', 'Ruby on Rails', 'devicon'),

  python: asset('python', 'python.svg', 'Python', 'devicon'),
  java: asset('java', 'java.svg', 'Java', 'devicon'),
  go: asset('go', 'go.svg', 'Go', 'devicon'),
  rust: asset('rust', 'rust.svg', 'Rust', 'simpleicons'),
  php: asset('php', 'php.svg', 'PHP', 'devicon'),

  postgresql: asset('postgresql', 'postgresql.svg', 'PostgreSQL', 'devicon'),
  sqlite: asset('sqlite', 'sqlite.svg', 'SQLite', 'devicon'),
  mongodb: asset('mongodb', 'mongodb.svg', 'MongoDB', 'devicon'),
  mysql: asset('mysql', 'mysql.svg', 'MySQL', 'devicon'),
  mariadb: asset('mariadb', 'mariadb.svg', 'MariaDB', 'devicon'),
  redis: asset('redis', 'redis.svg', 'Redis', 'devicon'),
  firebase: asset('firebase', 'firebase.svg', 'Firebase', 'devicon'),
  elasticsearch: asset('elasticsearch', 'elasticsearch.svg', 'Elasticsearch', 'devicon'),
  prisma: asset('prisma', 'prisma.svg', 'Prisma', 'devicon'),
  sqlalchemy: asset('sqlalchemy', 'sqlalchemy.svg', 'SQLAlchemy', 'simpleicons'),

  auth0: asset('auth0', 'auth0.svg', 'Auth0', 'simpleicons'),
  supabase: asset('supabase', 'supabase.svg', 'Supabase', 'simpleicons'),
  clerk: asset('clerk', 'clerk.svg', 'Clerk', 'simpleicons'),

  vercel: asset('vercel', 'vercel.svg', 'Vercel', 'simpleicons'),
  flyio: asset('flyio', 'flyio.svg', 'Fly.io', 'simpleicons'),
  awsecs: asset('awsecs', 'aws-ecs.svg', 'AWS ECS', 'simpleicons'),
  awss3: asset('awss3', 'aws-s3.svg', 'Amazon S3', 'simpleicons'),
  aws: asset('aws', 'aws.svg', 'AWS', 'simpleicons'),
  azure: asset('azure', 'azure.svg', 'Microsoft Azure', 'devicon'),
  gcp: asset('gcp', 'gcp.svg', 'Google Cloud', 'devicon'),
  render: asset('render', 'render.svg', 'Render', 'simpleicons'),
  railway: asset('railway', 'railway.svg', 'Railway', 'simpleicons'),
  netlify: asset('netlify', 'netlify.svg', 'Netlify', 'devicon'),
  cloudflare: asset('cloudflare', 'cloudflare.svg', 'Cloudflare', 'devicon'),
  githubactions: asset('githubactions', 'github-actions.svg', 'GitHub Actions', 'simpleicons'),

  docker: asset('docker', 'docker.svg', 'Docker', 'devicon'),
  kubernetes: asset('kubernetes', 'kubernetes.svg', 'Kubernetes', 'devicon'),
  nginx: asset('nginx', 'nginx.svg', 'Nginx', 'devicon'),

  socketio: asset('socketio', 'socketio.svg', 'Socket.IO', 'devicon'),
  rabbitmq: asset('rabbitmq', 'rabbitmq.svg', 'RabbitMQ', 'devicon'),
  kafka: asset('kafka', 'kafka.svg', 'Apache Kafka', 'devicon'),
  celery: asset('celery', 'celery.svg', 'Celery', 'simpleicons'),

  gemini: asset('gemini', 'gemini.svg', 'Google Gemini', 'simpleicons'),
  openai: asset('openai', 'openai.svg', 'OpenAI', 'simpleicons'),
  anthropic: asset('anthropic', 'anthropic.svg', 'Anthropic', 'simpleicons'),
  huggingface: asset('huggingface', 'huggingface.svg', 'Hugging Face', 'simpleicons'),
  pytorch: asset('pytorch', 'pytorch.svg', 'PyTorch', 'devicon'),
  tensorflow: asset('tensorflow', 'tensorflow.svg', 'TensorFlow', 'devicon'),
  langchain: asset('langchain', 'langchain.svg', 'LangChain', 'simpleicons'),

  stripe: asset('stripe', 'stripe.svg', 'Stripe', 'simpleicons'),

  flutter: asset('flutter', 'flutter.svg', 'Flutter', 'devicon'),
  kotlin: asset('kotlin', 'kotlin.svg', 'Kotlin', 'devicon'),
  swift: asset('swift', 'swift.svg', 'Swift', 'devicon'),
  electron: asset('electron', 'electron.svg', 'Electron', 'devicon'),
}

// Aliases: normalized input slug -> canonical catalog key.
const ALIASES: Record<string, string> = {
  reactjs: 'react',
  reactdotjs: 'react',
  next: 'nextjs',
  nextdotjs: 'nextjs',
  vuejs: 'vue',
  vuedotjs: 'vue',
  vue3: 'vue',
  vue2: 'vue',
  nuxt3: 'nuxt',
  postgresql16: 'postgresql',
  postgresql15: 'postgresql',
  postgres16: 'postgresql',
  postgres15: 'postgresql',
  python3: 'python',
  html: 'html5',
  css: 'css3',
  angularjs: 'angular',
  nuxtjs: 'nuxt',
  nuxt3: 'nuxt',
  js: 'javascript',
  ts: 'typescript',
  tailwindcss: 'tailwind',
  node: 'nodejs',
  nodedotjs: 'nodejs',
  expressjs: 'express',
  expressdotjs: 'express',
  springboot: 'spring',
  rubyonrails: 'rails',
  ror: 'rails',
  postgres: 'postgresql',
  pg: 'postgresql',
  mongodbatlas: 'mongodb',
  mongo: 'mongodb',
  supabaseauth: 'supabase',
  awsecs: 'awsecs',
  ecs: 'awsecs',
  amazonecs: 'awsecs',
  s3: 'awss3',
  amazons3: 'awss3',
  awss3: 'awss3',
  amazonwebservices: 'aws',
  googlecloud: 'gcp',
  gcloud: 'gcp',
  microsoftazure: 'azure',
  geminiapi: 'gemini',
  googlegemini: 'gemini',
  rn: 'reactnative',
  reactnative: 'reactnative',
  k8s: 'kubernetes',
  githubactions: 'githubactions',
  gha: 'githubactions',
  apachekafka: 'kafka',
  huggingfacetransformers: 'huggingface',
  hf: 'huggingface',
}

export function normalizeName(raw: string): string {
  return raw
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^a-z0-9]+/g, '')
}

export function resolveLogo(name: string): LogoAsset | null {
  if (!name) return null
  const slug = normalizeName(name)
  if (!slug) return null
  const canonical = ALIASES[slug] ?? slug
  return CATALOG[canonical] ?? null
}

// Split compound names such as "Node.js (Express)" or "React + TypeScript" into
// their parts so each can resolve to its own logo.
export function splitCompound(name: string): string[] {
  const parts = name
    .replace(/[()[\]{}]/g, ' ')
    .split(/\s*(?:\+|\/|&|,|\band\b|\bwith\b)\s*/i)
    .map((part) => part.trim())
    .filter(Boolean)
  return parts.length > 0 ? parts : [name]
}

export function resolveCompoundLogos(name: string): { assets: LogoAsset[]; unresolved: string[] } {
  const parts = splitCompound(name)
  const assets: LogoAsset[] = []
  const unresolved: string[] = []
  const seen = new Set<string>()
  for (const part of parts) {
    const found = resolveLogo(part)
    if (found && !seen.has(found.key)) {
      assets.push(found)
      seen.add(found.key)
    } else if (!found) {
      unresolved.push(part)
    }
  }
  return { assets, unresolved }
}
