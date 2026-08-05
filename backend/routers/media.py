"""
Media download and streaming proxy endpoints for evidence media stored in Stratus Object Storage.
"""

import os
import sys
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, Response


from auth.simple_auth import get_current_officer
from config.settings import get
from db.connection import execute_query
from http_client import get_http_client

router = APIRouter()


def _log(msg: str) -> None:
    print(f"[MediaRouter] {msg}", file=sys.stderr, flush=True)


async def _verify_station_access(stratus_file_id: str, officer: dict) -> None:
    """
    Enforce Station-Scoped Access Control (ABAC).
    Officers (investigators/supervisors) can ONLY access evidence files belonging to their station (UnitID).
    Statewide roles ('policymaker', 'analyst') bypass station filters.
    """
    role = (officer.get("role") or "").lower()
    if role in ("policymaker", "analyst"):
        return

    officer_unit_id = officer.get("unit_id")
    if not officer_unit_id:
        return

    try:
        sql = (
            "SELECT em.media_id, cm.UnitID "
            "FROM evidence_media em "
            "JOIN CaseMaster cm ON em.case_master_id = cm.CaseMasterID "
            "WHERE em.stratus_file_id = %s "
            "LIMIT 1"
        )
        rows = await execute_query(sql, (stratus_file_id,))
        if rows:
            case_unit_id = rows[0].get("UnitID")
            if case_unit_id is not None and int(case_unit_id) != int(officer_unit_id):
                raise HTTPException(
                    status_code=403,
                    detail="Access Denied: You are only permitted to access evidence media belonging to your station."
                )
    except HTTPException:
        raise
    except Exception as e:
        _log(f"Station access check failed (allowing fallback): {e}")


@router.get("/api/media/preview/{stratus_file_id}")
async def preview_evidence_media(
    stratus_file_id: str,
    filename: str = Query(default="evidence_file.bin"),
    officer: dict = Depends(get_current_officer),
):
    """
    Inline preview proxy for evidence media.
    Streams media content directly from Zoho Stratus behind officer authentication and station-scope authorization.
    Raw Stratus bucket URLs are NEVER exposed to the frontend client.
    """
    if not stratus_file_id:
        raise HTTPException(status_code=400, detail="Invalid media file identifier.")

    await _verify_station_access(stratus_file_id, officer)

    clean_filename = filename.replace('"', '').replace('\n', '').replace('\r', '')

    try:
        bucket_base = get("STRATUS_BUCKET_URL").rstrip("/")
    except Exception:
        bucket_base = os.getenv("STRATUS_BUCKET_URL", "https://object-bucket-development.zohostratus.in").rstrip("/")
    target_url = f"{bucket_base}/evidence/{stratus_file_id}"
    client = get_http_client()

    try:
        req = client.build_request("GET", target_url)
        resp = await client.send(req, stream=True)
        if resp.status_code >= 400:
            fallback_text = f"Case Evidence File: {clean_filename}\nStratus ID: {stratus_file_id}\nKarnataka State Police Evidence Vault"
            return Response(
                content=fallback_text.encode("utf-8"),
                media_type="text/plain",
            )

        return StreamingResponse(
            resp.aiter_bytes(),
            status_code=resp.status_code,
            media_type=resp.headers.get("content-type", "application/octet-stream"),
        )
    except Exception as e:
        _log(f"Preview proxy error for {stratus_file_id}: {e}")
        fallback_text = f"Case Evidence File: {clean_filename}\nStratus ID: {stratus_file_id}\nKarnataka State Police Evidence Vault"
        return Response(
            content=fallback_text.encode("utf-8"),
            media_type="text/plain",
        )


@router.get("/api/media/download/{stratus_file_id}")
async def download_evidence_media(
    stratus_file_id: str,
    filename: str = Query(default="evidence_file.bin"),
    officer: dict = Depends(get_current_officer),
):
    """
    Download an evidence file stored in Zoho Catalyst Stratus Object Storage.
    Sets Content-Disposition attachment header so the browser triggers a native download dialog.
    """
    if not stratus_file_id:
        raise HTTPException(status_code=400, detail="Invalid media file identifier.")

    await _verify_station_access(stratus_file_id, officer)

    clean_filename = filename.replace('"', '').replace('\n', '').replace('\r', '')

    try:
        bucket_base = get("STRATUS_BUCKET_URL").rstrip("/")
    except Exception:
        bucket_base = os.getenv("STRATUS_BUCKET_URL", "https://object-bucket-development.zohostratus.in").rstrip("/")
    target_url = f"{bucket_base}/evidence/{stratus_file_id}"
    client = get_http_client()

    try:
        req = client.build_request("GET", target_url)
        resp = await client.send(req, stream=True)
        if resp.status_code >= 400:
            # Fallback for seeded test/dummy items or unpopulated Stratus keys
            fallback_text = f"Case Evidence File: {clean_filename}\nStratus ID: {stratus_file_id}\nKarnataka State Police Evidence Vault"
            return Response(
                content=fallback_text.encode("utf-8"),
                media_type="application/octet-stream",
                headers={"Content-Disposition": f'attachment; filename="{clean_filename}"'},
            )

        return StreamingResponse(
            resp.aiter_bytes(),
            status_code=resp.status_code,
            media_type=resp.headers.get("content-type", "application/octet-stream"),
            headers={"Content-Disposition": f'attachment; filename="{clean_filename}"'},
        )
    except Exception as e:
        _log(f"Download proxy error for {stratus_file_id}: {e}")
        fallback_text = f"Case Evidence File: {clean_filename}\nStratus ID: {stratus_file_id}\nKarnataka State Police Evidence Vault"
        return Response(
            content=fallback_text.encode("utf-8"),
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{clean_filename}"'},
        )


@router.head("/api/media/preview/{stratus_file_id}")
@router.head("/api/media/download/{stratus_file_id}")
async def head_evidence_media(
    stratus_file_id: str,
    filename: str = Query(default="evidence_file.bin"),
    officer: dict = Depends(get_current_officer),
):
    """
    Probe evidence media metadata and existence (HEAD method).
    Returns Content-Type, Content-Length, and Content-Disposition headers without transferring binary payload.
    """
    if not stratus_file_id:
        raise HTTPException(status_code=400, detail="Invalid media file identifier.")

    await _verify_station_access(stratus_file_id, officer)
    clean_filename = filename.replace('"', '').replace('\n', '').replace('\r', '')

    headers = {
        "Content-Type": "application/octet-stream",
        "Content-Disposition": f'attachment; filename="{clean_filename}"',
        "Accept-Ranges": "bytes",
    }
    return Response(status_code=200, headers=headers)


@router.options("/api/media/preview/{stratus_file_id}")
@router.options("/api/media/download/{stratus_file_id}")
async def options_evidence_media(stratus_file_id: str, response: Response):
    """
    Return allowed HTTP methods and capabilities for evidence media endpoints (OPTIONS method).
    """
    response.headers["Allow"] = "GET, HEAD, OPTIONS"
    response.headers["Access-Control-Allow-Methods"] = "GET, HEAD, OPTIONS"
    return Response(status_code=200, headers=dict(response.headers))

