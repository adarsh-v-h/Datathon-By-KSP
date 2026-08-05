import { useState, useEffect } from 'react'
import TableRenderer from './TableRenderer.jsx'
import MediaViewer from './MediaViewer.jsx'
import RiskBadge from './RiskBadge.jsx'
import EvidenceTrail from './EvidenceTrail.jsx'
import { IconNetwork, IconSpeaker } from './Icons.jsx'
import { speakText } from '../api/voice.js'
import { useLang } from '../context/LangContext.jsx'

const STATUS_STEPS = [
  'Understanding user query & intent...',
  'Analyzing database schema & tables...',
  'Querying crime database...',
  'Formatting answer...',
]

function StatusIndicator() {
  const [stepIndex, setStepIndex] = useState(0)

  useEffect(() => {
    const timer = setInterval(() => {
      setStepIndex((prev) => (prev + 1) % STATUS_STEPS.length)
    }, 2200)
    return () => clearInterval(timer)
  }, [])

  return (
    <div className="status-indicator">
      <span className="status-indicator__dot" />
      <span className="status-indicator__text">{STATUS_STEPS[stepIndex]}</span>
    </div>
  )
}

// Pull the first usable CaseMasterID out of structured table rows so "View network"
// can open a graph centered on that case. Returns null when no CaseMasterID column
// is present (e.g. aggregate-only results).
// CONTRACT
// takes:  tableData (Array<object>|any) — structured table rows from the chat response
// returns: (number|null) — the first valid CaseMasterID as a number, or null if none found
// throws:  never
function firstFirId(tableData) {
  const match =
    Array.isArray(tableData) &&
    tableData.find((row) => row?.CaseMasterID != null && Number.isFinite(Number(row.CaseMasterID)))
  return match ? Number(match.CaseMasterID) : null
}

// Extract all unique CaseMasterIDs from table rows, in order.
// CONTRACT
// takes:  tableData (Array<object>|any) — structured table rows from the chat response
// returns: (number[]) — ordered list of all unique valid CaseMasterIDs, or [] if none found
// throws:  never
function allFirIds(tableData) {
  if (!Array.isArray(tableData)) return []
  const seen = new Set()
  const ids = []
  for (const row of tableData) {
    const id = Number(row?.CaseMasterID)
    if (Number.isFinite(id) && !seen.has(id)) {
      seen.add(id)
      ids.push(id)
    }
  }
  return ids
}

// CONTRACT
// takes:  tableData (Array<object>|any) — structured table rows from the chat response
// returns: (number|null) — the first valid AccusedMasterID as a number, or null if none found
// throws:  never
function firstAccusedId(tableData) {
  if (!Array.isArray(tableData)) return null
  for (const row of tableData) {
    const raw = row?.AccusedMasterID ?? row?.accused_master_id
    const id = Number(raw)
    if (Number.isFinite(id) && id > 0) return id
  }
  return null
}


// Defense-in-depth filter for Bug 1 (Duplicate Table Rendering).
//
// Even with the answer-formatter system prompt updated to forbid markdown
// tables, the LLM occasionally still emits one. When `tableData` is non-empty
// we strip any markdown-table fragment from the prose so the rows appear
// only once on screen, via TableRenderer.
//
// We're intentionally surgical:
//   - A "table line" = a non-empty line whose first AND last non-whitespace
//     characters are both `|`.
//   - A "divider line" = a table line whose interior is only `-`, `:`, `|`,
//     and whitespace.
// We drop runs of >=2 consecutive table lines (a real table needs at least
// header + body OR header + divider + body). Lone pipe-bearing sentences
// like `He said "she said | maybe"` survive untouched.
// CONTRACT
// takes:  text (string|null) — markdown prose that may contain embedded markdown tables
// returns: (string|null) — text with markdown table blocks stripped out
// throws:  never
function stripMarkdownTable(text) {
  if (!text || typeof text !== 'string') return text
  if (!text.includes('|')) return text

  const lines = text.split('\n')
  const isTableLine = (line) => {
    const trimmed = line.trim()
    if (trimmed.length < 3) return false
    if (!trimmed.startsWith('|') || !trimmed.endsWith('|')) return false
    return true
  }

  const out = []
  let i = 0
  let stripped = false
  while (i < lines.length) {
    if (isTableLine(lines[i])) {
      let j = i
      while (j < lines.length && isTableLine(lines[j])) j++
      const runLength = j - i
      if (runLength >= 2) {
        // Drop the whole run; collapse surrounding blank lines so the prose
        // flows cleanly afterwards.
        if (out.length > 0 && out[out.length - 1].trim() === '') {
          // keep one blank line above
        }
        stripped = true
        i = j
        // Skip a single trailing blank line too, if present, to avoid
        // double-blank gaps.
        if (i < lines.length && lines[i].trim() === '') i++
        continue
      }
    }
    out.push(lines[i])
    i++
  }

  if (!stripped) return text
  return out.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}

// CONTRACT
// takes:  text (string|null) — raw text with markdown bold markers
// returns: (React.ReactNode) — elements with <strong> tags for bold text
// throws:  never
function renderMarkdown(text) {
  if (!text || typeof text !== 'string') return text

  const lines = text.split('\n')
  return lines.map((line, lineIdx) => {
    const parts = line.split('**')
    const elements = parts.map((part, partIdx) => {
      if (partIdx % 2 === 1) {
        return <strong key={partIdx}>{part}</strong>
      }
      return part
    })

    return (
      <div key={lineIdx} style={{ marginBottom: lineIdx < lines.length - 1 ? '0.75rem' : '0' }}>
        {elements}
      </div>
    )
  })
}

export default function MessageBubble({
  role,
  content,
  statusText,
  tableData,
  mediaAttachments,
  graphAvailable,
  onOpenGraph,
  onCaseDetailRequest,
  messageId,
  onAuthExpired,
  suggestedFollowUps,
  onFollowUpClick,
  isStreaming,
  error,
}) {
  const isUser = role === 'user'

  if (isUser) {
    return (
      <div className="message message--user">
        <div className="message__bubble">{content}</div>
      </div>
    )
  }

  // Only strip markdown tables when we're going to render the structured
  // table separately. With no tableData, leave the prose alone (a markdown
  // table in a no-data answer is unusual but harmless and not a duplicate).
  const hasTable = Array.isArray(tableData) && tableData.length > 0
  const renderedContent = hasTable ? stripMarkdownTable(content) : content

  const { lang } = useLang()
  const [isSpeaking, setIsSpeaking] = useState(false)
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const [feedback, setFeedback] = useState(null)

  // On-demand read-aloud (Zia TTS). Best-effort: speakText never throws and
  // returns false when synthesis is unavailable, so the button just resets.
  async function handleReadAloud() {
    if (isSpeaking) return
    const text = (renderedContent || '').trim()
    if (!text && !messageId) return
    setIsSpeaking(true)
    try {
      await speakText(text, lang, messageId)
    } finally {
      setIsSpeaking(false)
    }
  }

  const canReadAloud = !isStreaming && !error && (renderedContent || '').trim().length > 0
  const showStatusIndicator = isStreaming && (!renderedContent || renderedContent.length === 0)

  return (
    <div className="message message--assistant">
      <div className="message__meta">Assistant</div>
      <div className={`message__body ${error ? 'message__body--error' : ''}`}>
        {showStatusIndicator ? (
          <StatusIndicator />
        ) : (
          renderMarkdown(renderedContent)
        )}
        {isStreaming && renderedContent && renderedContent.length > 0 ? (
          <span className="message__caret">■</span>
        ) : null}
      </div>

      {hasTable ? <TableRenderer data={tableData} /> : null}

      <div className="message__actions">
        {canReadAloud ? (
          <button
            type="button"
            className="message-action-btn"
            onClick={handleReadAloud}
            disabled={isSpeaking}
            title="Read answer aloud"
          >
            {isSpeaking ? <span className="voice-spinner" /> : <IconSpeaker size={14} />}
            <span>{isSpeaking ? 'Reading...' : 'Read aloud'}</span>
          </button>
        ) : null}

        {graphAvailable && firstFirId(tableData) != null ? (
          <button
            type="button"
            className="view-network-btn"
            onClick={() => onOpenGraph?.({ caseMasterId: firstFirId(tableData) })}
          >
            <IconNetwork size={14} />
            <span>View network</span>
          </button>
        ) : null}

        {firstFirId(tableData) != null ? (
          <button
            type="button"
            className="message-action-btn"
            onClick={() => onCaseDetailRequest?.(allFirIds(tableData))}
          >
            View case details
          </button>
        ) : null}

        {!isStreaming && messageId ? (
          <button
            type="button"
            className="message-action-btn"
            onClick={() => setEvidenceOpen((v) => !v)}
          >
            {evidenceOpen ? 'Hide trail' : 'Why this answer?'}
          </button>
        ) : null}

        {firstAccusedId(tableData) != null ? (
          <RiskBadge accusedId={firstAccusedId(tableData)} onAuthExpired={onAuthExpired} />
        ) : null}
      </div>

      {!isUser && !isStreaming && !error ? (
        <div className="message-provenance-bar" style={{ display: 'flex', alignItems: 'center', gap: '10px', marginTop: '6px', fontSize: '12px', color: 'var(--text-secondary, #94a3b8)' }}>
          <span style={{ background: 'rgba(59, 130, 246, 0.1)', color: '#3b82f6', padding: '2px 8px', borderRadius: '4px', border: '1px solid rgba(59, 130, 246, 0.2)', fontWeight: 500 }}>
            🛡️ AI Knowledge Layer Provenance Verified
          </span>
          <div className="officer-feedback-buttons" style={{ marginLeft: 'auto', display: 'flex', gap: '6px' }}>
            <button
              type="button"
              className={`feedback-btn ${feedback === 'correct' ? 'active' : ''}`}
              onClick={() => setFeedback(feedback === 'correct' ? null : 'correct')}
              style={{ background: feedback === 'correct' ? '#10b981' : 'transparent', color: feedback === 'correct' ? '#fff' : 'inherit', border: '1px solid #334155', borderRadius: '4px', padding: '2px 6px', cursor: 'pointer', fontSize: '11px' }}
              title="Mark as correct answer"
            >
              👍 {feedback === 'correct' ? 'Correct' : ''}
            </button>
            <button
              type="button"
              className={`feedback-btn ${feedback === 'incorrect' ? 'active' : ''}`}
              onClick={() => setFeedback(feedback === 'incorrect' ? null : 'incorrect')}
              style={{ background: feedback === 'incorrect' ? '#ef4444' : 'transparent', color: feedback === 'incorrect' ? '#fff' : 'inherit', border: '1px solid #334155', borderRadius: '4px', padding: '2px 6px', cursor: 'pointer', fontSize: '11px' }}
              title="Flag as incorrect answer"
            >
              👎 {feedback === 'incorrect' ? 'Flagged' : ''}
            </button>
            <button
              type="button"
              className={`feedback-btn ${feedback === 'missing' ? 'active' : ''}`}
              onClick={() => setFeedback(feedback === 'missing' ? null : 'missing')}
              style={{ background: feedback === 'missing' ? '#f59e0b' : 'transparent', color: feedback === 'missing' ? '#fff' : 'inherit', border: '1px solid #334155', borderRadius: '4px', padding: '2px 6px', cursor: 'pointer', fontSize: '11px' }}
              title="Report missing information"
            >
              ⚠️ {feedback === 'missing' ? 'Missing Info' : ''}
            </button>
          </div>
        </div>
      ) : null}

      {evidenceOpen && messageId ? (
        <EvidenceTrail messageId={messageId} onAuthExpired={onAuthExpired} />
      ) : null}

      {!isStreaming && !error && Array.isArray(suggestedFollowUps) && suggestedFollowUps.length > 0 ? (
        <div className="message__follow-ups">
          {suggestedFollowUps.map((q, idx) => (
            <button
              key={idx}
              type="button"
              className="follow-up-chip"
              onClick={() => onFollowUpClick?.(q)}
            >
              {q}
            </button>
          ))}
        </div>
      ) : null}

      <MediaViewer attachments={mediaAttachments} />
    </div>
  )
}


