/*
NetworkGraph — renders a vis-network graph in a modal overlay.

Props:
  - firId: number | null        (exactly one of firId / accusedId is set)
  - accusedId: number | null
  - onClose: () => void

Fetches GET /api/graph/fir/{id} or /api/graph/accused/{id}, then renders the
returned {nodes, edges} with vis-network. Shows loading / empty / error states.
The network instance is destroyed on unmount to avoid leaking canvas/listeners.
*/
import { useEffect, useRef, useState } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Network, DataSet } from 'vis-network/standalone'
import { getToken } from '../api/auth.js'
import { API_BASE } from '../config.js'

// Node colors by entity group — coral matches the app primary for accused
// (the entity an officer most often centers a search on).
const GROUP_COLORS = {
  fir: '#9e9890',
  accused: '#cc785c',
  victim: '#5b8ab0',
  officer: '#5a9e6f',
}

export default function NetworkGraph({ firId, accusedId, onClose }) {
  const containerRef = useRef(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    let networkInstance = null
    let cancelled = false
    let reader = null

    const nodesDataSet = new DataSet([])
    const edgesDataSet = new DataSet([])

    async function streamGraph() {
      setLoading(true)
      setError(null)
      try {
        const token = getToken()
        const streamPath = firId
          ? `${API_BASE}/api/graph/fir/${firId}/stream?token=${encodeURIComponent(token)}`
          : `${API_BASE}/api/graph/accused/${accusedId}/stream?token=${encodeURIComponent(token)}`

        const res = await fetch(streamPath, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        })

        if (!res.ok) {
          if (!cancelled) {
            setError('Failed to load network graph.')
            setLoading(false)
          }
          return
        }

        // Initialize vis-network with DataSets ONCE
        networkInstance = new Network(
          containerRef.current,
          { nodes: nodesDataSet, edges: edgesDataSet },
          {
            nodes: { shape: 'dot', size: 16, font: { size: 13, color: '#2b2b2b' } },
            edges: {
              font: { size: 10, color: '#6b6b6b', strokeWidth: 2, strokeColor: '#ffffff' },
              color: { color: '#d8d2c8', highlight: '#cc785c' },
              arrows: { to: { enabled: false } },
              smooth: { type: 'continuous' },
            },
            physics: {
              stabilization: { iterations: 150 },
              barnesHut: { gravitationalConstant: -3000, springLength: 120 },
            },
            interaction: { hover: true, tooltipDelay: 120 },
          }
        )

        reader = res.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''
        let hasReceivedNodes = false

        while (!cancelled) {
          const { done, value } = await reader.read()
          if (done) break

          buffer += decoder.decode(value, { stream: true })
          const lines = buffer.split('\n\n')
          buffer = lines.pop() || ''

          for (const chunk of lines) {
            const trimmed = chunk.trim()
            if (!trimmed.startsWith('data:')) continue
            const dataStr = trimmed.slice(5).trim()
            if (dataStr === '[DONE]') break

            try {
              const payload = JSON.parse(dataStr)
              if (payload.nodes && payload.nodes.length > 0) {
                const normNodes = payload.nodes.map((n) => {
                  const type = n.group || n.type
                  const isCoreCase = firId && n.id === `case_${firId}`
                  const isCoreAccused = accusedId && n.id === `accused_${accusedId}`
                  
                  let nodeColor = GROUP_COLORS[type === 'case' ? 'fir' : type] || GROUP_COLORS.fir
                  let nodeSize = 16
                  let fontConfig = { size: 13, color: '#2b2b2b' }
                  let borderConfig = {}

                  if (isCoreCase) {
                    nodeColor = '#000000' // Pitch Black for Core Case
                    nodeSize = 24
                    fontConfig = { size: 15, color: '#000000', bold: '700' }
                    borderConfig = { borderWidth: 3, color: { border: '#1a1a1a', background: '#000000', highlight: { background: '#111111', border: '#000000' } } }
                  } else if (isCoreAccused) {
                    nodeColor = '#cc785c'
                    nodeSize = 22
                    fontConfig = { size: 15, color: '#cc785c', bold: '700' }
                  } else if (type === 'case') {
                    nodeColor = '#595959' // Charcoal for secondary cases
                  }

                  return {
                    ...n,
                    size: nodeSize,
                    font: fontConfig,
                    color: typeof nodeColor === 'string' ? { background: nodeColor, border: nodeColor } : nodeColor,
                    ...borderConfig,
                  }
                })
                nodesDataSet.update(normNodes)
                hasReceivedNodes = true
              }
              if (payload.edges && payload.edges.length > 0) {
                edgesDataSet.update(payload.edges)
              }
              if (hasReceivedNodes) {
                setLoading(false)
              }
            } catch (err) {
              console.warn('Failed to parse graph SSE frame:', err)
            }
          }
        }

        if (!cancelled) {
          if (!hasReceivedNodes && nodesDataSet.length === 0) {
            setError('No network connections found for this record.')
          }
          setLoading(false)
        }
      } catch (e) {
        if (!cancelled) {
          setError('Failed to load network graph.')
          setLoading(false)
        }
      }
    }

    streamGraph()
    return () => {
      cancelled = true
      if (reader) reader.cancel().catch(() => {})
      if (networkInstance) networkInstance.destroy()
    }
  }, [firId, accusedId])

  return (
    <Dialog.Root open onOpenChange={(open) => { if (!open) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="graph-overlay">
          <Dialog.Content className="graph-panel">
            <div className="graph-panel-header">
              <Dialog.Title asChild>
                <span>Network Analysis</span>
              </Dialog.Title>
              <Dialog.Close asChild>
                <button
                  className="graph-close-btn"
                  aria-label="Close network analysis"
                  type="button"
                >
                  ×
                </button>
              </Dialog.Close>
            </div>
            {loading ? <div className="graph-loading">Loading network...</div> : null}
            {error ? <div className="graph-error">{error}</div> : null}
            <div
              ref={containerRef}
              className="graph-canvas"
              style={{ visibility: loading || error ? 'hidden' : 'visible' }}
            />
          </Dialog.Content>
        </Dialog.Overlay>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
