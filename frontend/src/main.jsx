import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import ChatWorkspace from './ChatWorkspace'
import HomeView from './HomeView'

const isChat = /^\/chat\/?$/.test(window.location.pathname)

createRoot(document.getElementById('root')).render(
  <StrictMode>
    {isChat ? <ChatWorkspace /> : <HomeView />}
  </StrictMode>,
)
