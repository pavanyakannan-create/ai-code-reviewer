import { useCallback, useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'

const BUSY_STATUSES = ['pending', 'indexing']

const STATUS_STYLES = {
  ready: 'bg-green-100 text-green-800',
  failed: 'bg-red-100 text-red-800',
  pending: 'bg-yellow-100 text-yellow-800',
  indexing: 'bg-yellow-100 text-yellow-800',
}

const messageFrom = (data, fallback) =>
  typeof data?.detail === 'string' ? data.detail : fallback

function RepositoriesPage({ apiUrl, onBack, onLogout }) {
  const [repos, setRepos] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [url, setUrl] = useState('')
  const [branch, setBranch] = useState('')
  const [adding, setAdding] = useState(false)

  const [selectedId, setSelectedId] = useState(null)
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [result, setResult] = useState(null)
  const [askError, setAskError] = useState('')

  // Keep the latest logout handler without making effects re-run on every render
  const logoutRef = useRef(onLogout)
  useEffect(() => {
    logoutRef.current = onLogout
  })

  const request = useCallback(
    async (path, options = {}) => {
      const response = await fetch(`${apiUrl}${path}`, {
        ...options,
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${localStorage.getItem('access_token')}`,
        },
      })
      if (response.status === 401 || response.status === 403) {
        logoutRef.current()
        throw new Error('Your session expired. Please log in again.')
      }
      const data = await response.json()
      return { ok: response.ok, data }
    },
    [apiUrl]
  )

  const loadRepos = useCallback(async () => {
    try {
      const { ok, data } = await request('/repositories')
      if (ok) {
        setRepos(data)
      } else {
        setError(messageFrom(data, 'Could not load repositories'))
      }
    } catch (err) {
      setError(err.message || 'Could not connect to the server.')
    } finally {
      setLoading(false)
    }
  }, [request])

  useEffect(() => {
    loadRepos()
  }, [loadRepos])

  // While any repository is being indexed, refresh the list every few seconds
  const hasBusyRepo = repos.some((repo) => BUSY_STATUSES.includes(repo.status))
  useEffect(() => {
    if (!hasBusyRepo) return undefined
    const timer = setInterval(loadRepos, 4000)
    return () => clearInterval(timer)
  }, [hasBusyRepo, loadRepos])

  const selected = repos.find((repo) => repo.id === selectedId) || null

  const addRepo = async (e) => {
    e.preventDefault()
    if (!url.trim() || adding) return
    setAdding(true)
    setError('')
    try {
      const body = { url: url.trim() }
      if (branch.trim()) body.branch = branch.trim()
      const { ok, data } = await request('/repositories', {
        method: 'POST',
        body: JSON.stringify(body),
      })
      if (!ok) {
        setError(messageFrom(data, 'Could not add the repository'))
        return
      }
      setUrl('')
      setBranch('')
      await loadRepos()
    } catch (err) {
      setError(err.message || 'Could not connect to the server.')
    } finally {
      setAdding(false)
    }
  }

  const deleteRepo = async (repo) => {
    if (!window.confirm(`Remove ${repo.name} and its indexed data?`)) return
    setError('')
    try {
      const { ok, data } = await request(`/repositories/${repo.id}`, {
        method: 'DELETE',
      })
      if (!ok) {
        setError(messageFrom(data, 'Could not delete the repository'))
        return
      }
      if (selectedId === repo.id) {
        setSelectedId(null)
        setResult(null)
      }
      await loadRepos()
    } catch (err) {
      setError(err.message || 'Could not connect to the server.')
    }
  }

  const askQuestion = async (e) => {
    e.preventDefault()
    const text = question.trim()
    if (!text || !selected || asking) return
    setAsking(true)
    setAskError('')
    setResult(null)
    try {
      const { ok, data } = await request(`/repositories/${selected.id}/ask`, {
        method: 'POST',
        body: JSON.stringify({ question: text }),
      })
      if (!ok) {
        setAskError(messageFrom(data, 'Could not get an answer'))
        return
      }
      setResult({ question: text, ...data })
    } catch (err) {
      setAskError(err.message || 'Could not connect to the server.')
    } finally {
      setAsking(false)
    }
  }

  const sourceLink = (repo, source) => {
    if (!repo.branch) return null
    const path = source.file_path.split('/').map(encodeURIComponent).join('/')
    return `${repo.url}/blob/${repo.branch}/${path}#L${source.start_line}-L${source.end_line}`
  }

  return (
    <div className="min-h-screen bg-gray-100 p-8">
      <div className="max-w-5xl mx-auto">
        <div className="flex items-center justify-between mb-6">
          <h1 className="text-2xl font-bold">Repositories</h1>
          <div className="flex gap-3">
            <button
              onClick={onBack}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
            >
              Back to Reviewer
            </button>
            <button
              onClick={onLogout}
              className="px-4 py-2 bg-red-500 text-white rounded-lg hover:bg-red-600"
            >
              Logout
            </button>
          </div>
        </div>

        {/* Connect a repository */}
        <form onSubmit={addRepo} className="bg-white border rounded-lg p-5 mb-6">
          <h2 className="font-medium text-gray-700 mb-3">Connect a public GitHub repository</h2>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input
              type="text"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://github.com/owner/repo"
              className="flex-1 px-3 py-2 border border-gray-300 rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <input
              type="text"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              placeholder="Branch (optional)"
              className="sm:w-48 px-3 py-2 border border-gray-300 rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <button
              type="submit"
              disabled={adding || !url.trim()}
              className="px-4 py-2 bg-blue-600 text-white text-sm rounded-md hover:bg-blue-700 disabled:bg-gray-400"
            >
              {adding ? 'Adding...' : 'Connect'}
            </button>
          </div>
          <p className="text-xs text-gray-500 mt-2">
            Up to 3 repositories, one indexed at a time. Indexing runs on a free
            server, so it can take a minute or two.
          </p>
          {error && <p className="text-red-500 text-sm mt-3">{error}</p>}
        </form>

        {/* Repository list */}
        {loading ? (
          <p className="text-gray-600">Loading repositories...</p>
        ) : repos.length === 0 ? (
          <div className="bg-white p-6 rounded-lg border">
            <p className="text-gray-600">No repositories connected yet.</p>
          </div>
        ) : (
          <div className="space-y-3 mb-6">
            {repos.map((repo) => (
              <div
                key={repo.id}
                className={`bg-white p-4 rounded-lg border shadow-sm ${
                  repo.id === selectedId ? 'ring-2 ring-blue-500' : ''
                }`}
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="font-medium text-gray-800">{repo.name}</p>
                    <div className="flex items-center gap-2 mt-1">
                      <span
                        className={`text-xs px-2 py-1 rounded-full ${
                          STATUS_STYLES[repo.status] || 'bg-gray-100 text-gray-800'
                        }`}
                      >
                        {repo.status}
                      </span>
                      {repo.status === 'ready' && (
                        <span className="text-xs text-gray-500">
                          {repo.file_count} files, {repo.chunk_count} chunks
                          {repo.branch ? `, branch ${repo.branch}` : ''}
                        </span>
                      )}
                    </div>
                    {repo.status === 'failed' && repo.error && (
                      <p className="text-sm text-red-600 mt-2">{repo.error}</p>
                    )}
                  </div>
                  <div className="flex gap-2">
                    {repo.status === 'ready' && (
                      <button
                        onClick={() => {
                          setSelectedId(repo.id)
                          setResult(null)
                          setAskError('')
                        }}
                        className="px-3 py-2 text-sm bg-gray-700 text-white rounded-md hover:bg-gray-800"
                      >
                        Ask questions
                      </button>
                    )}
                    <button
                      onClick={() => deleteRepo(repo)}
                      disabled={BUSY_STATUSES.includes(repo.status)}
                      className="px-3 py-2 text-sm bg-red-500 text-white rounded-md hover:bg-red-600 disabled:bg-gray-400"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Ask a question */}
        {selected && (
          <div className="bg-white border rounded-lg p-5">
            <h2 className="font-medium text-gray-700 mb-3">
              Ask about {selected.name}
            </h2>
            <form onSubmit={askQuestion} className="flex gap-2">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="e.g. Where is the login token created?"
                maxLength={500}
                className="flex-1 px-3 py-2 border border-gray-300 rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <button
                type="submit"
                disabled={asking || !question.trim()}
                className="px-4 py-2 bg-blue-600 text-white text-sm rounded-md hover:bg-blue-700 disabled:bg-gray-400"
              >
                {asking ? 'Thinking...' : 'Ask'}
              </button>
            </form>

            {askError && <p className="text-red-500 text-sm mt-3">{askError}</p>}

            {result && (
              <div className="mt-5">
                <div className="p-4 bg-gray-50 border rounded-md prose prose-sm max-w-none">
                  <ReactMarkdown>{result.answer}</ReactMarkdown>
                </div>

                {result.sources.length > 0 && (
                  <div className="mt-4">
                    <h3 className="font-medium text-gray-700 mb-2">Sources</h3>
                    <ul className="space-y-1 text-sm">
                      {result.sources.map((source) => {
                        const label = `[${source.number}] ${source.file_path} (lines ${source.start_line}-${source.end_line})`
                        const link = sourceLink(selected, source)
                        return (
                          <li key={`${source.number}-${source.file_path}-${source.start_line}`}>
                            {link ? (
                              <a
                                href={link}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-blue-600 hover:underline"
                              >
                                {label}
                              </a>
                            ) : (
                              label
                            )}
                          </li>
                        )
                      })}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

export default RepositoriesPage