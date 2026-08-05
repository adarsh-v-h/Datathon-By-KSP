"""
Chat session export — PDF (primary) and HTML (fallback) formats.
Uses fpdf2 for PDF generation — pure Python, no system dependencies.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse, Response

from auth.simple_auth import get_current_officer
from auth.role_guard import log_action
from db.chat_store import get_messages_for_session, verify_session_owner
from db.connection import execute_query
from conversation.history import get_history
from datetime import datetime
from zoneinfo import ZoneInfo
import io
import html as html_lib

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable

router = APIRouter()

# ─── Shared helpers ──────────────────────────────────────────────────────────

# CONTRACT
# takes:  value (Any) — value to HTML-escape for safe rendering
# returns: (str) — HTML-escaped string representation
# raises:  nothing
def _escape(value) -> str:
    if value is None:
        return ""
    return html_lib.escape(str(value), quote=True)


# CONTRACT
# takes:  text (str) — raw text that may contain characters font can't encode
# returns: (str) — text safe for rendering (latin-1 compatible)
# raises:  nothing
def _safe_text(text: str) -> str:
    """Replace characters that default fonts can't render."""
    if not text:
        return ""
    return text.encode("latin-1", errors="replace").decode("latin-1")



# CONTRACT
# takes:  messages (list) — message dicts from DB, history (list) — conversation history with table snapshots
# returns: (list) — messages with table_data hydrated from history where missing
# raises:  nothing
def _merge_history_tables(messages: list, history: list) -> list:
    table_turns = [
        t for t in history
        if isinstance(t, dict)
        and t.get("role") == "assistant"
        and isinstance(t.get("table"), list)
        and t.get("table")
    ]
    if not table_turns:
        return messages

    tables_by_content = {}
    for turn in table_turns:
        content = turn.get("content")
        if isinstance(content, str):
            tables_by_content.setdefault(content, []).append(turn["table"])

    assistant_tables = [turn["table"] for turn in table_turns]
    merged = []
    table_index = 0
    for msg in messages:
        next_msg = dict(msg)
        if next_msg.get("role") == "assistant":
            content_matches = tables_by_content.get(next_msg.get("content", ""))
            if not next_msg.get("table_data") and content_matches:
                next_msg["table_data"] = content_matches.pop(0)
                next_msg["has_table"] = True
            elif (
                not next_msg.get("table_data")
                and next_msg.get("has_table")
                and table_index < len(assistant_tables)
            ):
                next_msg["table_data"] = assistant_tables[table_index]
                next_msg["has_table"] = True
            if next_msg.get("table_data"):
                table_index += 1
        merged.append(next_msg)
    return merged


# CONTRACT
# takes:  officer_name (str) — officer's display name, badge_number (str) — KGID,
#          title (str) — session title, messages (list) — message dicts with content and optional table_data
# returns: (bytes) — complete PDF document as bytes
# raises:  nothing
def _build_pdf(officer_name: str, badge_number: str, title: str, messages: list) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36,
    )
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        "KSPTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        textColor=colors.HexColor("#cc785c"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "KSPMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        textColor=colors.HexColor("#666666"),
        spaceAfter=2,
    )
    cell_style = ParagraphStyle(
        "KSPCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        textColor=colors.HexColor("#1e1e1e"),
    )
    cell_header_style = ParagraphStyle(
        "KSPCellHeader",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        textColor=colors.white,
    )
    user_style = ParagraphStyle(
        "KSPUserMsg",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        textColor=colors.HexColor("#1e1e1e"),
        backColor=colors.HexColor("#f0ebe3"),
        borderPadding=6,
        spaceAfter=8,
    )
    assistant_style = ParagraphStyle(
        "KSPAssistantMsg",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        textColor=colors.HexColor("#1e1e1e"),
        spaceAfter=6,
    )
    label_style = ParagraphStyle(
        "KSPLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        textColor=colors.HexColor("#646464"),
        spaceAfter=2,
    )

    story = []
    story.append(Paragraph("KSP Crime Intelligence", title_style))
    export_date = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %B %Y, %I:%M %p")
    story.append(Paragraph(f"Officer: {_escape(officer_name)} ({_escape(badge_number)}) | Session: {_escape(title)}", meta_style))
    story.append(Paragraph(f"Exported: {export_date}", meta_style))
    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#cc785c"), spaceBefore=2, spaceAfter=10))

    for msg in messages:
        if msg["role"] == "user":
            story.append(Paragraph("OFFICER:", label_style))
            story.append(Paragraph(_escape(msg.get("content", "")), user_style))
        else:
            story.append(Paragraph("ASSISTANT:", label_style))
            story.append(Paragraph(_escape(msg.get("content", "")), assistant_style))

            table_data = msg.get("table_data")
            if table_data and isinstance(table_data, list) and len(table_data) > 0:
                cols = list(table_data[0].keys())[:6]
                table_rows = [[Paragraph(f"<b>{_escape(str(c))[:20]}</b>", cell_header_style) for c in cols]]
                for row in table_data[:50]:
                    table_rows.append([Paragraph(_escape(str(row.get(c, "")))[:30], cell_style) for c in cols])
                
                t = Table(table_rows, colWidths=[85] * len(cols))
                t.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#cc785c")),
                    ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                    ('BOTTOMPADDING', (0,0), (-1,0), 4),
                    ('BACKGROUND', (0,1), (-1,-1), colors.HexColor("#faf9f5")),
                    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#e0d9d0")),
                ]))
                story.append(t)
                story.append(Spacer(1, 6))

    doc.build(story)
    return buffer.getvalue()



# ─── HTML Builder (kept as fallback) ─────────────────────────────────────────

# CONTRACT
# takes:  officer_name (str) — officer's display name, badge_number (str) — KGID,
#          title (str) — session title, messages (list) — message dicts
# returns: (str) — complete HTML document string for export
# raises:  nothing
def _build_html(officer_name: str, badge_number: str, title: str, messages: list) -> str:
    messages_html = ""
    for msg in messages:
        if msg["role"] == "user":
            messages_html += (
                '\n<div class="message user">'
                f'\n  <div class="bubble">{_escape(msg["content"])}</div>'
                '\n</div>'
            )
        else:
            content = _escape(msg.get("content") or "").replace("\n", "<br>")
            messages_html += (
                '\n<div class="message assistant">'
                '\n  <div class="label">ASSISTANT</div>'
                f'\n  <div class="content">{content}</div>'
            )
            if msg.get("table_data"):
                rows = msg["table_data"]
                if rows:
                    cols = list(rows[0].keys())
                    thead = "".join(f"<th>{_escape(c)}</th>" for c in cols)
                    tbody = ""
                    for row in rows[:50]:
                        cells = "".join(
                            f"<td>{_escape(row.get(c, ''))}</td>" for c in cols
                        )
                        tbody += f"<tr>{cells}</tr>"
                    count = len(rows)
                    footer = (
                        f"Showing first 50 of {count} records."
                        if count > 50
                        else f"{count} record{'s' if count != 1 else ''}."
                    )
                    messages_html += (
                        '\n<div class="table-wrap">'
                        "\n<table>"
                        f"<thead><tr>{thead}</tr></thead>"
                        f"<tbody>{tbody}</tbody>"
                        "</table>"
                        f'\n<div class="table-footer">{footer}</div>'
                        "\n</div>"
                    )
            messages_html += "\n</div>"

    export_date = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %B %Y, %I:%M %p")
    return (
        "<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"UTF-8\">\n"
        "<title>KSP Export</title>\n<style>\n"
        "body{font-family:Arial,sans-serif;padding:40px;color:#1a1a1a;font-size:13px;max-width:1100px;margin:0 auto}\n"
        ".header{border-bottom:2px solid #cc785c;padding-bottom:16px;margin-bottom:24px}\n"
        ".header h1{font-size:18px;margin:0;color:#cc785c}\n"
        ".header p{font-size:11px;color:#666;margin:4px 0 0}\n"
        ".message{margin-bottom:18px}\n"
        ".message.user{text-align:right}\n"
        ".message.user .bubble{display:inline-block;background:#f0ebe3;padding:10px 14px;border-radius:12px;max-width:80%;font-size:13px}\n"
        ".message.assistant .label{font-size:10px;color:#999;margin-bottom:4px;letter-spacing:.05em}\n"
        ".message.assistant .content{font-size:13px;line-height:1.6}\n"
        ".table-wrap{margin-top:10px;overflow-x:auto}\n"
        "table{width:100%;border-collapse:collapse;font-size:11px}\n"
        "th{background:#cc785c;color:#fff;padding:5px 8px;text-align:left}\n"
        "td{border:1px solid #e0d9d0;padding:5px 8px}\n"
        "tr:nth-child(even) td{background:#faf9f5}\n"
        ".table-footer{font-size:10px;color:#666;margin-top:6px}\n"
        ".footer{margin-top:40px;font-size:10px;color:#999;border-top:1px solid #e0d9d0;padding-top:12px}\n"
        "</style>\n</head>\n<body>\n"
        '<div class="header">\n'
        "<h1>KSP Crime Intelligence - Conversation Export</h1>\n"
        f"<p>Officer: {_escape(officer_name)} ({_escape(badge_number)}) &nbsp;|&nbsp; "
        f"Session: {_escape(title)} &nbsp;|&nbsp; Exported: {export_date}</p>\n"
        "</div>\n"
        + messages_html
        + '\n<div class="footer">\nKarnataka State Police &nbsp;|&nbsp; Confidential &nbsp;|&nbsp; Not for public distribution\n</div>\n</body>\n</html>'
    )


# ─── Route ───────────────────────────────────────────────────────────────────

@router.post("/api/chat/sessions/{session_id}/export")
async def export_session_pdf(
    session_id: str,
    request: Request,
    format: str = Query("pdf", pattern="^(pdf|html)$"),
    officer: dict = Depends(get_current_officer),
):
    """
    Export a chat session. Default format is PDF.
    Pass ?format=html for the legacy HTML export.
    """
    owned = await verify_session_owner(session_id, officer["officer_id"])
    if not owned:
        raise HTTPException(status_code=404, detail="Session not found.")

    # Audit trail: exporting case data off-platform is a sensitive action.
    await log_action(
        officer["officer_id"], "export_session",
        resource_type="chat_session", resource_id=session_id,
        details=f"format={format}", request=request,
    )

    messages = await get_messages_for_session(session_id)
    if not messages:
        raise HTTPException(status_code=400, detail="No messages to export.")

    history = await get_history(session_id)
    messages = _merge_history_tables(messages, history)

    rows = await execute_query(
        "SELECT title FROM chat_sessions WHERE session_id = %s", (session_id,)
    )
    title = rows[0]["title"] if rows else "Chat Export"

    officer_rows = await execute_query(
        "SELECT FirstName, KGID FROM Employee WHERE EmployeeID = %s",
        (officer["officer_id"],),
    )
    officer_name = officer_rows[0]["FirstName"] if officer_rows else "Officer"
    badge_number = officer_rows[0]["KGID"] if officer_rows else ""

    if format == "html":
        output = _build_html(officer_name, badge_number, title, messages)
        filename = f"KSP-{session_id[:8]}.html"
        return StreamingResponse(
            io.BytesIO(output.encode("utf-8")),
            media_type="text/html",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # PDF (default) — attempt serverless function delegation first
    try:
        import sys
        from config.settings import get
        pdf_func_url = get("CATALYST_PDF_FUNCTION_URL", None)
        if pdf_func_url:
            from http_client import get_http_client
            client = get_http_client()
            payload = {
                "officer_name": officer_name,
                "badge_number": badge_number,
                "title": title,
                "messages": messages,
            }
            resp = await client.post(pdf_func_url, json=payload, timeout=15.0)
            if resp.status_code == 200 and resp.content:
                filename = f"KSP-{session_id[:8]}.pdf"
                return StreamingResponse(
                    io.BytesIO(resp.content),
                    media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'},
                )
    except Exception as e:
        print(f"[FALLBACK] PDF Exporter Function: Serverless PDF function unreachable/failed ({e}). Falling back to in-process PDF builder.", file=sys.stderr)


    pdf_bytes = _build_pdf(officer_name, badge_number, title, messages)
    filename = f"KSP-{session_id[:8]}.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.head("/api/chat/sessions/{session_id}/export")
async def head_export_session_pdf(
    session_id: str,
    format: str = Query("pdf", pattern="^(pdf|html)$"),
    officer: dict = Depends(get_current_officer),
):
    """
    Probe PDF/HTML export metadata (HEAD method).
    Enforces ownership and message validation, returning headers without rendering full PDF.
    """
    owned = await verify_session_owner(session_id, officer["officer_id"])
    if not owned:
        raise HTTPException(status_code=404, detail="Session not found.")

    messages = await get_messages_for_session(session_id)
    if not messages:
        raise HTTPException(status_code=400, detail="No messages to export.")

    media_type = "application/pdf" if format == "pdf" else "text/html"
    ext = "pdf" if format == "pdf" else "html"
    filename = f"KSP-{session_id[:8]}.{ext}"

    headers = {
        "Content-Type": media_type,
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Total-Messages": str(len(messages)),
    }
    return Response(status_code=200, headers=headers)


@router.options("/api/chat/sessions/{session_id}/export")
async def options_export_session_pdf(session_id: str, response: Response):
    """
    Return allowed HTTP methods and capabilities for chat session export (OPTIONS method).
    """
    response.headers["Allow"] = "POST, HEAD, OPTIONS"
    response.headers["Access-Control-Allow-Methods"] = "POST, HEAD, OPTIONS"
    return Response(status_code=200, headers=dict(response.headers))


