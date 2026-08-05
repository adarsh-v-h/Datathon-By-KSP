import { useState } from 'react'

const MEDIA_TYPE_ICONS = {
  image: '🖼️',
  audio: '🎵',
  video: '🎬',
  document: '📄',
  other: '📎',
}

// CONTRACT
// takes:  url (string) — media file URL, mediaType (string|undefined) — optional MIME-based type hint
// returns: (string) — one of 'unavailable', 'image', 'audio', 'video', or 'document'
// throws:  never
function getMediaType(url, mediaType) {
  if (url?.startsWith('/api/media/unavailable')) return 'unavailable'
  if (mediaType === 'image' || /\.(jpg|jpeg|png|gif|webp|svg)$/i.test(url)) return 'image'
  if (mediaType === 'audio' || /\.(mp3|wav|ogg|m4a)$/i.test(url)) return 'audio'
  if (mediaType === 'video' || /\.(mp4|webm|mov)$/i.test(url)) return 'video'
  return 'document'
}

function MediaCard({ attachment }) {
  const [lightboxUrl, setLightboxUrl] = useState(null)
  const [docModalText, setDocModalText] = useState(null)

  const type = getMediaType(attachment.url, attachment.media_type)
  const downloadUrl = attachment.download_url || attachment.url
  const fileName = attachment.file_name || attachment.description || 'evidence_file'

  if (type === 'unavailable') {
    const displayFileName = attachment.file_name || attachment.url?.split('file=')[1] || 'Unknown file'
    return (
      <div className="media-placeholder-card">
        <span className="media-placeholder-icon">{MEDIA_TYPE_ICONS[attachment.media_type] || '📎'}</span>
        <div className="media-placeholder-info">
          <span className="media-placeholder-name">{displayFileName}</span>
          <span className="media-placeholder-text">Preview unavailable</span>
        </div>
      </div>
    )
  }

  if (type === 'image') {
    return (
      <>
        <div className="media-image-card">
          <img
            src={attachment.url}
            alt={attachment.description || 'Evidence image'}
            className="media-thumb"
            onClick={() => setLightboxUrl(attachment.url)}
          />
          <div className="media-card-actions">
            <button
              className="media-action-btn"
              title="Expand image preview"
              onClick={() => setLightboxUrl(attachment.url)}
            >
              🔍 View
            </button>
            <a
              href={downloadUrl}
              download={fileName}
              className="media-action-btn media-download-btn"
              title="Download evidence image"
            >
              ⬇️ Download
            </a>
          </div>
        </div>
        {lightboxUrl && (
          <div className="lightbox-overlay" onClick={() => setLightboxUrl(null)}>
            <div className="lightbox-content" onClick={(e) => e.stopPropagation()}>
              <button className="lightbox-close" onClick={() => setLightboxUrl(null)}>✕</button>
              <img src={lightboxUrl} alt="Full size evidence" className="lightbox-image" />
              <div className="lightbox-footer">
                <span className="lightbox-title">{attachment.description || fileName}</span>
                <a href={downloadUrl} download={fileName} className="lightbox-download-link">
                  ⬇️ Download Original Image
                </a>
              </div>
            </div>
          </div>
        )}
      </>
    )
  }

  if (type === 'audio') {
    return (
      <div className="media-audio-card">
        <div className="media-audio-header">
          <span className="media-audio-icon">🎵</span>
          <span className="media-audio-label">{attachment.description || fileName}</span>
        </div>
        <div className="media-audio-content">
          <audio controls src={attachment.url} className="media-audio-player">
            Your browser does not support audio playback.
          </audio>
          <a
            href={downloadUrl}
            download={fileName}
            className="media-action-btn media-download-btn"
            title="Download evidence audio clip"
          >
            ⬇️ Download Audio
          </a>
        </div>
      </div>
    )
  }

  if (type === 'video') {
    return (
      <div className="media-video-card">
        <video controls src={attachment.url} className="media-video-player">
          Your browser does not support video playback.
        </video>
        <div className="media-video-footer">
          <span className="media-video-label">{attachment.description || fileName}</span>
          <a
            href={downloadUrl}
            download={fileName}
            className="media-action-btn media-download-btn"
            title="Download video footage"
          >
            ⬇️ Download Video
          </a>
        </div>
      </div>
    )
  }

  return (
    <>
      <div className="media-doc-card">
        <div className="media-doc-header">
          <span className="media-doc-icon">📄</span>
          <div className="media-doc-info">
            <span className="media-doc-name">{fileName}</span>
            <span className="media-doc-desc">{attachment.description || 'Case Document'}</span>
          </div>
        </div>
        <div className="media-card-actions">
          <button
            className="media-action-btn"
            title="Preview document"
            onClick={async () => {
              try {
                const res = await fetch(attachment.url)
                const text = await res.text()
                setDocModalText(text)
              } catch {
                setDocModalText(`Document File: ${fileName}\nSource: Stratus Object Storage\nURL: ${attachment.url}`)
              }
            }}
          >
            👁️ Preview
          </button>
          <a
            href={downloadUrl}
            download={fileName}
            className="media-action-btn media-download-btn"
            title="Download evidence document"
          >
            ⬇️ Download Document
          </a>
        </div>
      </div>
      {docModalText !== null && (
        <div className="lightbox-overlay" onClick={() => setDocModalText(null)}>
          <div className="lightbox-content doc-modal-content" onClick={(e) => e.stopPropagation()}>
            <button className="lightbox-close" onClick={() => setDocModalText(null)}>✕</button>
            <div className="doc-modal-header">
              <h3>📄 {fileName}</h3>
            </div>
            <pre className="doc-modal-text">{docModalText}</pre>
            <div className="lightbox-footer">
              <a href={downloadUrl} download={fileName} className="lightbox-download-link">
                ⬇️ Download Document File
              </a>
            </div>
          </div>
        </div>
      )}
    </>
  )
}

export default function MediaViewer({ attachments }) {
  if (!Array.isArray(attachments) || attachments.length === 0) return null

  return (
    <div className="media-viewer">
      <div className="media-viewer__title">Evidence attachments</div>
      <div className="media-viewer__grid">
        {attachments.map((attachment, index) => (
          <MediaCard key={index} attachment={attachment} />
        ))}
      </div>
    </div>
  )
}
