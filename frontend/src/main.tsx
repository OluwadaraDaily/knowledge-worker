import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './app/theme.css'
import App from './app/App.tsx'
import { API_BASE, sameHostAsApi } from './shared/lib/api'

const canonical = import.meta.env.DEV
  ? sameHostAsApi(window.location.href, API_BASE)
  : null

if (canonical) {
  window.location.replace(canonical)
} else {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}
