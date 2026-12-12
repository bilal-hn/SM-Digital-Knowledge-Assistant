import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import HomeView from './HomeView'
import './home.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <HomeView />
  </StrictMode>,
)
