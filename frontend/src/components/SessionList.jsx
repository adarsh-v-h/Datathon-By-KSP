import { memo } from 'react'
import SessionItem from './SessionItem.jsx'

function SessionList({ sessions = [], activeSessionId, onSelect, isLoading = false, error = null, onRetry }) {
  if (error) {
    return (
      <div className="session-list session-list__error" role="alert">
        <span className="session-list__error-text">{error}</span>
        {onRetry ? (
          <button type="button" className="session-list__retry" onClick={onRetry}>Retry</button>
        ) : null}
      </div>
    )
  }

  if (isLoading) {
    const skeletons = [
      { id: 's1', titleWidth: '75%', metaWidth: '40%' },
      { id: 's2', titleWidth: '60%', metaWidth: '30%' },
      { id: 's3', titleWidth: '85%', metaWidth: '50%' },
      { id: 's4', titleWidth: '45%', metaWidth: '35%' },
    ]
    return (
      <div
        className="session-list"
        role="status"
        aria-busy="true"
        aria-label="Loading conversations"
      >
        {skeletons.map((skel, index) => (
          <div
            key={skel.id}
            className="session-item session-item--skeleton"
            style={{
              animationDelay: `${index * 150}ms`,
            }}
          >
            <div
              className="session-item__skeleton-title"
              style={{
                width: skel.titleWidth,
                animationDelay: `${index * 150}ms`,
              }}
            />
            <div className="session-item__meta">
              <span
                className="session-item__skeleton-meta"
                style={{
                  width: skel.metaWidth,
                  animationDelay: `${index * 150}ms`,
                }}
              />
            </div>
          </div>
        ))}
      </div>
    )
  }

  if (!sessions || sessions.length === 0) {
    return (
      <div className="session-list session-list__empty">
        No conversations yet. Start a new chat!
      </div>
    )
  }

  return (
    <div className="session-list" role="list">
      {sessions.map((session) => (
        <SessionItem
          key={session.session_id}
          session={session}
          isActive={session.session_id === activeSessionId}
          onClick={onSelect}
        />
      ))}
    </div>
  )
}

export default memo(SessionList)
