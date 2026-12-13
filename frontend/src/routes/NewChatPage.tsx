import { ChatComposer } from '../components/ChatComposer'

export function NewChatPage() {
  return <div className="content-wrap br-new-chat-page">
    <span className="page-eyebrow">NEW CHAT</span>
    <h1 className="page-title">Start a chat</h1>
    <p className="page-sub">Paste a client request to begin. BriefReady creates a project when you submit it.</p>
    <ChatComposer scope={{ kind: 'home' }} heading="Analyse a client request" />
  </div>
}
