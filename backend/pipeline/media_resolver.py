"""
Media resolver â€” for any result rows that carry a case_master_id, look up attached
evidence_media records and emit placeholder signed URLs.

Step 5 will swap the placeholder URL for a real Catalyst Stratus signed URL.
"""

import hashlib
import os

from config.settings import get

from db.connection import execute_query


# CONTRACT
# takes:  results (list[dict]) — query result rows potentially containing CaseMasterID keys
# returns: (list[int]) — deduplicated list of valid integer CaseMasterIDs in order of first appearance
# raises:  nothing
def collect_case_master_ids(results: list[dict]) -> list[int]:
    """Pull unique, valid integer CaseMasterIDs from query results."""
    seen: set[int] = set()
    out: list[int] = []
    for row in results:
        if not isinstance(row, dict):
            continue
        value = row.get("CaseMasterID") or row.get("case_master_id")
        if value is None:
            continue
        try:
            case_id = int(value)
        except (ValueError, TypeError):
            continue
        if case_id not in seen:
            seen.add(case_id)
            out.append(case_id)
    return out


# CONTRACT
# takes:  value (str) — input string to derive a numeric seed from
# returns: (int) — deterministic integer derived from SHA-256 hash of the input
# raises:  nothing
def _stable_seed_value(value: str) -> int:
    """Return a deterministic numeric seed from a string."""
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return int(digest[:16], 16)


# CONTRACT
# takes:  media_type (str | None) — type of media (image/video/audio), stratus_file_id (str | None) — Stratus file identifier
# returns: (str | None) — a public placeholder URL for the media, or None if no file ID
# raises:  nothing
def _dummy_media_url(media_type: str | None, stratus_file_id: str | None) -> str | None:
    """Map seeded Stratus placeholder IDs to a public dummy media URL."""
    if not stratus_file_id:
        return None

    seed = str(stratus_file_id).replace(" ", "_")
    stable_value = _stable_seed_value(seed)

    if media_type == "image":
        return f"https://picsum.photos/seed/{seed}/680/450"

    video_samples = [
        "https://samplelib.com/lib/preview/mp4/sample-5s.mp4",
        "https://samplelib.com/lib/preview/mp4/sample-10s.mp4",
    ]
    audio_samples = [
        "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3",
        "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-2.mp3",
    ]

    if media_type == "video":
        return video_samples[stable_value % len(video_samples)]
    if media_type == "audio":
        return audio_samples[stable_value % len(audio_samples)]

    return None


def get_stratus_bucket_base() -> str:
    """Get Stratus Object Storage bucket base URL from environment settings."""
    try:
        url = get("STRATUS_BUCKET_URL")
    except Exception:
        url = os.getenv("STRATUS_BUCKET_URL", "https://object-bucket-development.zohostratus.in")
    return (url or "https://object-bucket-development.zohostratus.in").rstrip("/")


def build_stratus_urls(stratus_file_id: str | None, file_name: str | None, media_type: str | None) -> tuple[str, str]:
    """Construct secure backend proxy preview URL and download URL for evidence media."""
    if not stratus_file_id:
        file_id = "default_evidence"
    else:
        file_id = str(stratus_file_id).strip()

    name = file_name or f"{file_id}.bin"
    # Internal secure proxy URL — raw Stratus bucket URLs are NEVER exposed to the frontend client
    secure_preview_url = f"/api/media/preview/{file_id}?filename={name}"
    
    # Fallback to sample media preview for offline testing if sample file_id
    dummy = _dummy_media_url(media_type, stratus_file_id)
    preview_url = dummy if dummy else secure_preview_url

    download_url = f"/api/media/download/{file_id}?filename={name}"
    return preview_url, download_url


# CONTRACT
# takes:  results (list[dict]) — query result rows containing CaseMasterID keys
# returns: (list[dict]) — media attachment dicts with media_type, url, download_url, file_name, description, case_master_id
# raises:  nothing (DB errors propagate but callers catch)
async def resolve_media(results: list[dict]) -> list[dict]:
    """
    Find attached evidence for every CaseMasterID present in `results`. Returns a list of:
        {
          "media_id": int,
          "media_type": str,
          "url": str,
          "download_url": str,
          "file_name": str,
          "description": str,
          "case_master_id": int,
        }

    Returns [] when nothing applies (empty results, no CaseMasterID column,
    no matching media rows).
    Runs exactly one DB query.
    """
    if not results:
        return []

    case_master_ids = collect_case_master_ids(results)
    if not case_master_ids:
        return []

    placeholders = ",".join(["%s"] * len(case_master_ids))
    sql = (
        "SELECT media_id, case_master_id, media_type, file_name, "
        "stratus_folder_id, stratus_file_id, description "
        "FROM evidence_media "
        f"WHERE case_master_id IN ({placeholders})"
    )
    rows = await execute_query(sql, tuple(case_master_ids))

    out: list[dict] = []
    for r in rows:
        stratus_file_id = r.get("stratus_file_id")
        file_name = r.get("file_name") or f"evidence_{r.get('media_id')}"
        media_type = r.get("media_type") or "document"
        
        preview_url, download_url = build_stratus_urls(stratus_file_id, file_name, media_type)

        out.append(
            {
                "media_id": r.get("media_id"),
                "media_type": media_type,
                "url": preview_url,
                "download_url": download_url,
                "file_name": file_name,
                "description": r.get("description") or file_name or "",
                "case_master_id": r.get("case_master_id"),
            }
        )
    return out


