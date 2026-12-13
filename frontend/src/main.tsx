import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './lib/auth'
import './index.css'
import '@fontsource-variable/inter'
import './workspace.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
)

// The HTML splash covers the first paint while modules load and does not intercept input.
const splash = document.getElementById('startup-splash')
if (splash) {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  window.setTimeout(() => {
    splash.classList.add('is-exiting')
    window.setTimeout(() => splash.remove(), reduced ? 0 : 400)
  }, reduced ? 0 : 850)
}
