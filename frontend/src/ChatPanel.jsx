import { useState } from 'react'
import ReactMarkdown from 'react-markdown'

function ChatPanel({ reviewId, apiUrl }) {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loadingMessages, setLoadingMessages] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  const authHeaders = () => ({
    'Content-Type': 'application/json',
    Authorization: `Bearer ${localStorage.getItem('access_token')}`,
  })

  const loadMessages = async () => {
    setLoadingMessages(true)
    setError('')
    try {
      const response = await fetch(`${apiUrl}/reviews/${reviewId}/messages`, {
        headers: authHeaders(),
      })
      const data = await response.json()
      if (!response.ok) {
        setError(data.detail || 'Could not load the conversation')
        return
      }
      setMessages(data)
    } catch {
      setError('Could not connect to the server.')
    } finally {
      setLoadingMessages(false)
    }
  }

  const toggle = () => {
    const next = !open
    setOpen(next)
    if (next && messages.length === 0) {
      loadMessages()
    }
  }

  const sendMessage = async (e) => {
    e.preventDefault()
    const question = input.trim()
    if (!question || sending) return

    setSending(true)
    setError('')
    setInput('')
    setMessages((prev) => [
      ...prev,
      { id: `tmp-${Date.now()}`, role: 'user', content: question },
    ])

    try {
      const response = await fetch(`${apiUrl}/reviews/${reviewId}/chat`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({ message: question }),
      })
      const data = await response.json()

      if (!response.ok) {
        // Remove the optimistic message and give the text back to the user
        setMessages((prev) => prev.slice(0, -1))
        setInput(question)
        setError(data.detail || 'Could not get an answer')
        return
      }

      setMessages((prev) => [
        ...prev,
        { id: `ans-${Date.now()}`, role: 'assistant', content: data.answer },
      ])
    } catch {
      setMessages((prev) => prev.slice(0, -1))
      setInput(question)
      setError('Could not connect to the server.')
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="mt-4">
      <button
        type="button"
        onClick={toggle}
        className="px-3 py-2 text-sm bg-gray-700 text-white rounded-md hover:bg-gray-800"
      >
        {open ? 'Hide chat' : 'Ask a follow-up'}
      </button>

      {open && (
        <div className="mt-3 bg-white border rounded-md p-4">
          {loadingMessages ? (
            <p className="text-sm text-gray-500">Loading conversation...</p>
          ) : (
            <div className="space-y-3 max-h-96 overflow-y-auto mb-4">
              {messages.length === 0 && (
                <p className="text-sm text-gray-500">
                  Ask anything about this code or its review, for example
                  &quot;Why is this a bug?&quot; or &quot;Show me a fixed version.&quot;
                </p>
              )}

              {messages.map((message) => (
                <div
                  key={message.id}
                  className={
                    message.role === 'user'
                      ? 'ml-auto max-w-[85%] bg-blue-600 text-white rounded-lg px-3 py-2 text-sm whitespace-pre-wrap'
                      : 'mr-auto max-w-[85%] bg-gray-100 text-gray-800 rounded-lg px-3 py-2 text-sm prose prose-sm'
                  }
                >
                  {message.role === 'user' ? (
                    message.content
                  ) : (
                    <ReactMarkdown>{message.content}</ReactMarkdown>
                  )}
                </div>
              ))}

              {sending && (
                <p className="text-sm text-gray-500">Thinking...</p>
              )}
            </div>
          )}

          {error && <p className="text-red-500 text-sm mb-3">{error}</p>}

          <form onSubmit={sendMessage} className="flex gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about this review..."
              maxLength={2000}
              className="flex-1 px-3 py-2 border border-gray-300 rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              className="px-4 py-2 bg-blue-600 text-white text-sm rounded-md hover:bg-blue-700 disabled:bg-gray-400"
            >
              Send
            </button>
          </form>
        </div>
      )}
    </div>
  )
}

export default ChatPanel