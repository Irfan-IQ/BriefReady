import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { IntroSplash } from './components/IntroSplash'
import { AuthProvider } from './lib/auth'
import './index.css'
import '@fontsource-variable/inter'
import './workspace.css'
import './intro.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <IntroSplash />
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
)

