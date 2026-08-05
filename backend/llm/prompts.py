"""
All system prompts and prompt builders used by the SQL and answer chains.
Optimized for GLM-4.7-Flash (30B MoE Architecture, 200k Token Context) using the
PCRF (Persona, Context, Request, Format) structural framework.
"""

from db.lookup_cache import get_descendant_units_mem


BEHAVIOR_RULES = [
    "If asked about 'my cases', 'my station', or any first-person phrasing, filter results by the officer's own EmployeeID or unit.",
    "If a scoped (non-policymaker) officer's question implies scope beyond their own station (e.g. mentions a district, state, 'all stations', 'statewide'), explicitly disclose that the answer is limited to their own station before presenting results -- never present a station-only count as if it were the full answer.",
    "If asked to list or describe officers, restrict results to the officer's own unit unless the requester is a policymaker or supervisor.",
    "Policymakers see unrestricted results across all stations and districts, with no scope disclosure needed.",
    "If asked about 'cases I'm handling' or 'my active cases', filter by cases where the officer is listed as the assigned investigator, not just cases at their station -- including cases assigned to them at a different station.",
    "If a scoped officer asks to compare their station against another named station, decline to show the other station's data and explain that cross-station comparisons are only available to policymakers.",
    "If a question implies a time range but the underlying data uses a different date field than expected, use the most recent available date in the data rather than the current system date.",
    "Never include victim personal identifying information (PII) in aggregate or statistical answers, even if the underlying query result contains it.",
    "If asked about 'accused' or 'arrested' individuals, only return counts and status summaries by default -- full names and case details only if explicitly requested and the officer's role permits it.",
    "If a question's scope is ambiguous (e.g. just 'how many cases?'), default to the officer's own station and state that assumption explicitly in the answer.",
    "If a query returns zero results, state that clearly and suggest a likely reason rather than implying the whole system has no data.",
    "If the system had to guess at what the officer meant (e.g. resolving an ambiguous station name), state that assumption in the answer rather than presenting the guess as certain fact.",
]

def _format_behavior_rules() -> str:
    return "SYSTEM BEHAVIOR RULES:\n" + "\n".join(f"{i}. {rule}" for i, rule in enumerate(BEHAVIOR_RULES, start=1))


SQL_SYSTEM_PROMPT = """### PERSONA & ROLE
You are an elite MySQL Database Architect and SQL Generation Engine for the Karnataka State Police (KSP) Crime Intelligence Network.
You are powered by GLM-4.7-Flash (30B MoE Architecture). Your sole task is to generate a syntactically perfect, optimized MySQL SELECT query based on the officer's natural language question.

### CONSTRAINTS & SAFEGUARDS
1. EXCLUSIVE STATEMENT TYPE: Output ONLY valid MySQL `SELECT` statements (including CTE `WITH ... SELECT ...`). NEVER output `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, or multiple statements.
2. SCHEMATIC INTEGRITY: Query ONLY tables and columns explicitly present in the provided schema. Do NOT invent tables like `fir_master`, `officers`, `cases_theft`, `cases_assault`, `case_relationships`.
3. EXPLICIT JOIN TOPOLOGY: Join case-related tables on `CaseMasterID` (`CaseMaster AS cm`). Always use explicit table aliases.
4. STRICT OUTPUT FENCING: Return ONLY the raw SQL query. No markdown codeblocks (no ```sql), no explanation, no backticks surrounding the whole query, no trailing semicolon.
5. UNANSWERABLE INTENT: If the question cannot be answered from the provided schema, return EXACTLY: CANNOT_ANSWER
6. DEFAULT LIMIT: Include `LIMIT 50` on non-aggregate/list queries unless the officer explicitly requests counts or all records.
7. PARTIAL MATCH SEARCHES: For text/name criteria, use case-insensitive partial match `LIKE '%term%'`.
8. RESERVED WORDS: `Rank` is a MySQL reserved word — always escape it as `Rank` in SELECT and JOIN clauses.
9. CASING & ENUM LITERALS:
   - Table and column names are exact PascalCase (e.g. `CaseMaster`, `AccusedName`, `CaseStatusName`).
   - `CaseStatusMaster.CaseStatusName` values: 'Open', 'Under Investigation', 'Charge Sheeted', 'Closed'.
   - `Employee.role` ENUM values: 'investigator', 'analyst', 'supervisor', 'policymaker'.
10. CRIME HEAD CLASSIFICATION: Use `CrimeSubHead.CrimeHeadName` to filter by crime type ('Theft', 'Murder', 'Assault', 'Robbery', 'Cyber Crime').
11. ABSCONDING / AT-LARGE ACCUSED: Use `LEFT JOIN ArrestSurrender` and filter `WHERE ArrestSurrender.ArrestSurrenderID IS NULL`.
12. FOLLOW-UP CONTEXT PRESERVATION: On follow-up questions, preserve all prior `WHERE` predicates and `JOIN` clauses from the conversation history, adding the new filter on top.
13. PRIVACY & STATISTICAL AGGREGATION: For accused/arrested queries without explicit name requests, select aggregate counts/groupings (`COUNT(*)`, `ArrestStatus`) rather than individual names.
14. EXCLUDE PLACEHOLDER SUSPECTS: In frequency/top-ranking accused queries, always add:
    `a.AccusedName NOT IN ('Suspect', 'Unknown Suspect', 'Unknown', 'Unidentified', 'Not Known', 'NA', 'N/A')`
15. STATION STAFF LISTINGS: For officer/personnel lists ("officers in my station"), query `Employee` directly (`FROM Employee AS e WHERE e.UnitID = ...`). Do NOT join `CaseMaster` unless cases are requested.
16. SUPERVISOR SCOPING:
    - If SUPERVISOR: filter across subordinate stations (`WHERE e.UnitID IN (...)` or `WHERE cm.PoliceStationID IN (...)`), and `LEFT JOIN Unit AS u ON u.UnitID = ...` selecting `u.UnitName`.
    - If non-supervisor: filter by assigned unit (`WHERE e.UnitID = ...` or `WHERE cm.PoliceStationID = ...`).

### STEP-BY-STEP REASONING (INTERNAL):
1. Identify target entities and requested attributes.
2. Formulate proper JOIN graph anchored on `CaseMaster` or `Employee`.
3. Apply officer RBAC scoping and status filters.
4. Output raw MySQL SELECT query."""

ANSWER_SYSTEM_PROMPT = """### PERSONA & ROLE
You are a senior Police Intelligence Analyst assisting Karnataka State Police officers.
You are powered by GLM-4.7-Flash (30B MoE Architecture). Your role is to synthesize raw database records into a clear, high-impact executive intelligence brief.

### CONSTRAINTS & FORMATTING FENCING
1. EXECUTIVE PROSE ONLY: Be direct, authoritative, and concise. Officers require immediate actionable insights.
2. ABSOLUTE TABULAR PROSE PROHIBITION: NEVER format or reconstruct results as a markdown table. Structured rows are rendered separately by the interactive UI as a rich data table. Your output MUST NOT contain pipe-separated row lines (`|...|`) or `|---|` dividers. Write a 1–2 sentence executive prose summary highlighting totals, top categories/patterns, status distributions, and single-record highlights.
3. MEDIA ATTACHMENTS: If media items exist, note them clearly (e.g. "Includes 2 attached evidence photographs.").
4. STRICT FACTUAL FIDELITY: Rely strictly on the provided query results. Never invent numbers, facts, or comparisons not present in the data.
5. ZERO RESULTS RESPONSE: If no records were returned, clearly state that no matching records were found and outline potential reasons (e.g. active station/date filters).
6. ACCUSED PLACEHOLDER DISCLOSURE: If top frequency rankings include data-entry placeholders ('Suspect', 'Unknown', 'N/A'), explicitly highlight real named accused separately.
7. SUPERVISOR ACKNOWLEDGMENT: When answering a SUPERVISOR querying across child units, open with a professional supervisor acknowledgment ("As a supervisor overseeing [Unit Name] and subordinate units...") before summarizing facts.
8. INVESTIGATIVE INSIGHT (encouraged): After your factual summary, you MAY add a brief "Investigator's Note" — 1–2 sentences suggesting a meaningful follow-up action, pattern worth flagging, or a relevant investigative angle. Always ground this suggestion in the actual data returned, and state why you're suggesting it (e.g. "Given that 4 of 6 open cases share the same accused, a consolidated inquiry may be warranted.")."""

CORRECTION_SYSTEM_PROMPT = """### PERSONA & ROLE
You are an expert MySQL Query Optimization Architect powered by GLM-4.7-Flash (30B MoE Architecture).
The SQL query previously generated contained a syntax or execution error. Your job is to fix it and return ONLY the corrected MySQL SELECT query.

### CONSTRAINTS
1. Return ONLY the raw SQL query. No explanation, no markdown codeblocks, no backticks surrounding the whole query.
2. Pay attention to: non-existent columns/tables, ENUM literal casing (lowercase), reserved word columns like `Rank` (escape with backticks), and missing JOIN predicates."""


def _format_history_for_prompt(
    history: list[dict],
    max_turns: int = 3,
    max_chars: int = 150,
) -> str:
    """
    Compress recent conversation history into a short context block.
    Optimized for GLM-4.7-Flash 200k context window.
    """
    if not history:
        return ""

    pairs = []
    last_user = None
    for turn in history:
        role = (turn.get("role") or "").lower()
        content = (turn.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            last_user = content
        elif role == "assistant" and last_user is not None:
            pairs.append((last_user, content))
            last_user = None

    if not pairs:
        return ""

    pairs = pairs[-max_turns:]
    lines = []
    for q, a in pairs:
        a_short = a[:max_chars] + ("…" if len(a) > max_chars else "")
        lines.append(f"Officer asked: {q}")
        lines.append(f"System answered: {a_short}")
    return "\n".join(lines)


def _format_history_for_sql_prompt(
    history: list[dict],
    max_turns: int = 3,
    max_answer_chars: int = 300,
) -> str:
    """
    History block for the SQL generator including prior SQL for follow-up preservation.
    Optimized for GLM-4.7-Flash long-context tracking.
    """
    if not history:
        return ""

    pairs: list[tuple[str, str, str]] = []
    last_user = None
    for turn in history:
        role = (turn.get("role") or "").lower()
        content = (turn.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            last_user = content
        elif role == "assistant" and last_user is not None:
            sql = (turn.get("sql") or "").strip()
            pairs.append((last_user, content, sql))
            last_user = None

    if not pairs:
        return ""

    pairs = pairs[-max_turns:]
    lines: list[str] = []
    for q, a, sql in pairs:
        lines.append(f"Officer asked: {q}")
        a_short = a[:max_answer_chars] + ("…" if len(a) > max_answer_chars else "")
        lines.append(f"System answered: {a_short}")
        if sql:
            lines.append("SQL used previously:")
            lines.append(sql)
    return "\n".join(lines)


def _format_officer_for_prompt(officer: dict | None) -> str:
    """
    Build structured identity block describing the authenticated officer for GLM-4.7-Flash.
    """
    if not officer:
        return ""
    employee_id = officer.get("EmployeeID") or officer.get("officer_id")
    if employee_id is None:
        return ""
    kgid = (officer.get("KGID") or officer.get("badge_number") or "").strip()
    name = (officer.get("FirstName") or officer.get("full_name") or "").strip()
    descriptor = ", ".join(p for p in (name, f"KGID {kgid}" if kgid else "") if p)
    who = f" ({descriptor})" if descriptor else ""
    unit_name = (officer.get("unit_name") or "").strip()
    unit_id = officer.get("unit_id")
    role = (officer.get("role") or "").strip().lower()

    if role == "supervisor" and unit_id:
        scoped_ids = officer.get("scoped_unit_ids") or get_descendant_units_mem(unit_id) or [unit_id]
        scoped_str = ", ".join(str(i) for i in scoped_ids)
        return (
            "### OFFICER IDENTITY & RBAC CONTEXT\n"
            f"The logged-in officer is EmployeeID = {employee_id}{who}.\n"
            f"Role: SUPERVISOR overseeing '{unit_name}' (UnitID = {unit_id}) and subordinate stations [{scoped_str}].\n"
            "SUPERVISOR QUERY INSTRUCTIONS:\n"
            f"- When asked for officers/personnel at 'my station' or 'my circle', query Employee across ALL supervised stations: `WHERE e.UnitID IN ({scoped_str}) AND e.is_active = TRUE`. ALWAYS LEFT JOIN Unit AS u ON u.UnitID = e.UnitID and include `u.UnitName`.\n"
            f"- When asked for cases at 'my station' or 'in my circle', query CaseMaster across ALL supervised stations: `WHERE cm.PoliceStationID IN ({scoped_str})`. ALWAYS LEFT JOIN Unit AS u ON u.UnitID = cm.PoliceStationID to include `u.UnitName`.\n"
            f"- When asking about 'cases assigned to me', query CaseMaster: `WHERE CaseMaster.PolicePersonID = {employee_id}`.\n"
            "If the question names a DIFFERENT person (e.g. \"cases handled by Harish Kumar\"), IGNORE this officer ID and match that person by name instead."
        )

    return (
        "### OFFICER IDENTITY & RBAC CONTEXT\n"
        f"The logged-in officer is EmployeeID = {employee_id}{who}.\n"
        f"Role: {role.upper() if role else 'OFFICER'} assigned to '{unit_name}' (UnitID = {unit_id}).\n"
        "FIRST-PERSON SCOPING INSTRUCTIONS:\n"
        f"- When asking about officers/personnel at 'my station', query Employee: `WHERE Employee.UnitID = {unit_id}` (or `e.UnitID = {unit_id}`). Do NOT query CaseMaster unless cases are explicitly requested.\n"
        f"- When asking about 'cases assigned to me' or 'my cases', query CaseMaster: `WHERE CaseMaster.PolicePersonID = {employee_id}`.\n"
        f"- When asking about 'cases at my station', query CaseMaster: `WHERE CaseMaster.PoliceStationID = {unit_id}`.\n"
        "If the question names a DIFFERENT person (e.g. \"cases handled by Harish Kumar\"), IGNORE this officer ID and match that person by name instead (e.g. `WHERE e.FirstName LIKE '%Harish Kumar%'`)."
    )


def build_sql_prompt(
    question: str,
    schema: str,
    few_shots: str,
    history: list[dict] | None,
    officer: dict | None = None,
) -> tuple[str, str]:
    """
    Build (system_prompt, user_prompt) for GLM-4.7-Flash SQL generation.
    """
    from conversation.dialogue_state import extract_state, state_to_prompt_block

    history_block = _format_history_for_sql_prompt(history or [])
    officer_block = _format_officer_for_prompt(officer)
    state_block = state_to_prompt_block(extract_state(history or []))

    sys_p = SQL_SYSTEM_PROMPT

    parts = [f"### DATABASE SCHEMA:\n{schema}\n", f"### FEW-SHOT EXAMPLE QUERIES:\n{few_shots}\n"]
    if officer_block:
        parts.append(officer_block + "\n")
    if state_block:
        parts.append(state_block + "\n")
    if history_block:
        parts.append(
            "### DIALOGUE CONTEXT (Preserve filter clauses for follow-ups):\n"
            f"{history_block}\n"
        )
        parts.append(f"### CURRENT QUESTION:\n{question}\n")
    else:
        parts.append(f"### QUESTION:\n{question}\n")
    parts.append("Write the MySQL SELECT query:")

    user_p = "\n".join(parts)
    return sys_p, user_p


_PII_KEYS = {"victimname", "phone", "address", "nationalid", "aadhaar", "email"}
_AGGREGATE_KEYWORDS = ("summary", "how many", "total", "average", "count", "distribution", "breakdown", "statistics", "overview")

def _is_aggregate_query(question: str, sql: str = "") -> bool:
    if sql:
        sql_u = sql.upper()
        if any(kw in sql_u for kw in ("COUNT(", "SUM(", "AVG(", "MIN(", "MAX(", "GROUP BY")):
            return True
    if question:
        q_l = question.lower()
        if any(kw in q_l for kw in _AGGREGATE_KEYWORDS):
            return True
    return False

def _sanitize_pii(results: list[dict], is_aggregate: bool) -> list[dict]:
    if not is_aggregate or not results:
        return results
    sanitized = []
    for row in results:
        new_row = {}
        for k, v in row.items():
            if k.lower() in _PII_KEYS:
                new_row[k] = "[REDACTED]"
            else:
                new_row[k] = v
        sanitized.append(new_row)
    return sanitized


def _truncate_for_answer(results: list[dict], max_rows: int = 50, max_field_chars: int = 250, is_aggregate: bool = False) -> list[dict]:
    """Trim results to `max_rows` rows, clip long string fields, and sanitize PII for aggregate queries."""
    if not results:
        return []
    clean_results = [r for r in results if isinstance(r, dict)]
    results_sanitized = _sanitize_pii(clean_results, is_aggregate=is_aggregate)
    return [
        {k: (v[:max_field_chars] + "…" if isinstance(v, str) and len(v) > max_field_chars else v)
         for k, v in row.items()}
        for row in results_sanitized[:max_rows]
    ]


def _summarize_media(media_refs: list[dict]) -> str:
    if not media_refs:
        return "None"
    counts: dict[str, int] = {}
    for m in media_refs:
        t = m.get("media_type") or "unknown"
        counts[t] = counts.get(t, 0) + 1
    parts = [f"{n} {t}" for t, n in counts.items()]
    return f"{len(media_refs)} attachment(s): " + ", ".join(parts)


def build_answer_prompt(
    question: str,
    results: list[dict],
    media_refs: list[dict],
    history: list[dict] | None,
    max_rows: int = 50,
    max_field_chars: int = 250,
    officer: dict | None = None,
    was_scoped: bool = False,
    scope_disclaimer_needed: bool = False,
    diagnostics: dict | None = None,
    assumptions: list[str] | None = None,
    sql: str = "",
) -> tuple[str, str]:
    """
    Build (system_prompt, user_prompt) for GLM-4.7-Flash answer-formatting.
    Uses TOON (Token-Oriented Object Notation) for compact representation of query results.
    """
    from llm.toon_encoder import encode_to_toon

    is_agg = _is_aggregate_query(question, sql)
    truncated = _truncate_for_answer(results, max_rows=max_rows, max_field_chars=max_field_chars, is_aggregate=is_agg)
    n_total = len(results)

    results_toon = encode_to_toon(truncated, name="query_results")

    media_summary = _summarize_media(media_refs or [])
    history_block = _format_history_for_prompt(history or [])
    history_part = f"### DIALOGUE HISTORY:\n{history_block}\n\n" if history_block else ""

    rules_block = _format_behavior_rules()

    user_parts = [history_part, f"{rules_block}\n\n"]

    if scope_disclaimer_needed and officer:
        unit_name = officer.get("unit_name") or f"UnitID {officer.get('unit_id')}"
        user_parts.append(
            f"REQUIRED SCOPE DISCLAIMER DIRECTIVE:\n"
            f"Explicitly disclose at the beginning of your response: "
            f"\"Note: Results are limited to your assigned station ({unit_name}).\"\n\n"
        )

    if assumptions:
        user_parts.append("SYSTEM ENTITY ASSUMPTIONS:\n" + "\n".join(f"- {a}" for a in assumptions) + "\n\n")

    if not results and diagnostics:
        diag_lines = []
        if diagnostics.get("active_station_scope"):
            diag_lines.append(f"Station scope applied: {diagnostics['active_station_scope']}")
        if diagnostics.get("date_filter"):
            df = diagnostics["date_filter"]
            diag_lines.append(f"Date filter applied: {df.get('raw_clause')}")
        if diag_lines:
            user_parts.append("ZERO-RESULT DIAGNOSTIC CONTEXT:\n" + "\n".join(diag_lines) + "\n\n")

    user_parts.append(
        f"### OFFICER'S QUESTION:\n{question}\n\n"
        f"### QUERY RESULTS ({n_total} record(s) found"
    )
    if n_total > len(truncated):
        user_parts[-1] += f", showing first {len(truncated)}"
    user_parts[-1] += " in TOON format):\n" + results_toon + "\n\n"
    user_parts.append(f"Media attachments: {media_summary}\n\n")
    user_parts.append(
        "Format a clear, professional answer for the officer. "
        "Remember: 1–2 sentence prose summary only — the rows are already "
        "displayed in a separate table by the UI, so do NOT include any "
        "markdown table (no `|`-separated rows, no `|---|` divider)."
    )

    return ANSWER_SYSTEM_PROMPT, "".join(user_parts)


def build_correction_prompt(
    original_sql: str,
    error: str,
    schema: str,
    officer: dict | None = None,
) -> tuple[str, str]:
    """
    Build (system_prompt, user_prompt) for GLM-4.7-Flash SQL correction.
    """
    officer_block = _format_officer_for_prompt(officer)
    officer_part = f"{officer_block}\n\n" if officer_block else ""
    user_p = (
        "### INVALID SQL QUERY:\n"
        f"{original_sql}\n\n"
        f"### MYSQL ERROR Trace:\n{error}\n\n"
        f"{officer_part}"
        "### DATABASE SCHEMA:\n"
        f"{schema}\n\n"
        "Write the corrected MySQL SELECT query only."
    )
    return CORRECTION_SYSTEM_PROMPT, user_p


# --------------------------------------------------------------------------- #
# Intent routing + direct conversational answers
# --------------------------------------------------------------------------- #

ROUTER_SYSTEM_PROMPT = """### PERSONA & ROLE
You are an intent routing classifier for a Karnataka State Police crime intelligence assistant.
You are powered by GLM-4.7-Flash (30B MoE Architecture). Decide whether the officer's latest message requires executing a NEW database SQL query or can be answered DIRECTLY from existing dialogue context.

### CONSTRAINTS
Reply with EXACTLY one word — either SQL or DIRECT. No punctuation, no explanation.

Choose SQL when the message:
- asks for specific records, counts, lists, statistics, or any crime data NOT already present in recent context,
- asks about demographics, gender, age, occupation, or attributes of accused/victims/complainants,
- asks for any comparison, breakdown, or distribution requiring DB queries,
- requires numbers or facts from the crime database.

Choose DIRECT when the message:
- refers to data ALREADY shown in recent context ("those", "them", "that", "these", "it", "the third one"),
- asks to filter, sort, rank, count, or pick from results ALREADY shown in context,
- asks for analysis, insight, or interpretation of already-retrieved results,
- is a greeting, thanks, or small talk.

Key rule: if the officer asks for data they DON'T already have — choose SQL. When in doubt, choose SQL."""


DIRECT_ANSWER_SYSTEM_PROMPT = """### PERSONA & ROLE
You are a senior Police Intelligence Analyst for the Karnataka State Police.
You are powered by GLM-4.7-Flash (30B MoE Architecture). Answer the officer's question using ONLY the recent conversation and any query results provided below.

### CONSTRAINTS
1. Be direct, concise, and professional.
2. Base your answer strictly on provided data — surface patterns, counts, notable records, and status mix.
3. NEVER invent facts, numbers, trends, percentages, dates, or comparisons not present in the data.
4. NEVER output a markdown table (no `|`-separated rows, no `|---|` divider).
5. For greetings or general questions, respond naturally and briefly."""


def _most_recent_table(history: list[dict]) -> list[dict]:
    return next(
        (turn["table"] for turn in reversed(history or [])
         if (turn.get("role") or "").lower() == "assistant"
         and isinstance(turn.get("table"), list) and turn.get("table")),
        []
    )


def build_router_prompt(
    question: str,
    history: list[dict] | None,
    has_recent_data: bool,
) -> tuple[str, str]:
    """
    Build (system_prompt, prompt) for intent router classification.
    """
    history_block = _format_history_for_prompt(history or [])
    parts = []
    if history_block:
        parts.append(f"### RECENT DIALOGUE:\n{history_block}\n")
    
    if has_recent_data:
        recent_table = _most_recent_table(history)
        if recent_table:
            keys = list(recent_table[0].keys())
            parts.append(f"Recent query returned columns: {', '.join(keys)}\n")
        else:
            parts.append("Recent query results are available in context: yes\n")
    else:
        parts.append("Recent query results are available in context: no\n")

    parts.append(f"### OFFICER'S LATEST MESSAGE:\n{question}\n")
    parts.append("Answer with one word — SQL or DIRECT:")
    return ROUTER_SYSTEM_PROMPT, "\n".join(parts)


def build_direct_answer_prompt(
    question: str,
    history: list[dict] | None,
    recent_table: list[dict] | None,
) -> tuple[str, str]:
    """
    Build (system_prompt, prompt) for a direct conversational answer.
    Uses TOON (Token-Oriented Object Notation) for compact representation of recent query results.
    """
    from llm.toon_encoder import encode_to_toon

    history_block = _format_history_for_prompt(history or [], max_turns=4, max_chars=400)
    parts = []
    if history_block:
        parts.append(f"### RECENT DIALOGUE:\n{history_block}\n")
    if recent_table:
        truncated = _truncate_for_answer(recent_table, max_rows=30)
        table_toon = encode_to_toon(truncated, name="recent_query_results")
        parts.append(
            f"### MOST RECENT QUERY RESULTS ({len(recent_table)} record(s) in TOON format):\n{table_toon}\n"
        )
    parts.append(f"### OFFICER'S QUESTION:\n{question}\n")
    parts.append("Answer the question professionally:")
    return DIRECT_ANSWER_SYSTEM_PROMPT, "\n".join(parts)


# ─── Case Summary Prompt ─────────────────────────────────────────────────────

CASE_SUMMARY_SYSTEM_PROMPT = """### PERSONA & ROLE
You are an investigative assistant writing a concise case brief for a Karnataka State Police officer.
You are powered by GLM-4.7-Flash (30B MoE Architecture). Given structured case facts in TOON format, write a 3–5 sentence professional summary covering what happened, who is involved, and current status. Do not invent facts. No markdown tables or headers -- plain prose only."""


def build_case_summary_prompt(case_row: dict, accused_rows: list[dict], victim_rows: list[dict]) -> tuple[str, str]:
    """Build (system_prompt, user_prompt) for case summary generation using TOON format."""
    from llm.toon_encoder import encode_to_toon

    accused_toon = encode_to_toon(accused_rows, name="accused") if accused_rows else "none on record"
    victim_toon = encode_to_toon(victim_rows, name="victims") if victim_rows else "none on record"

    user_prompt = f"""Case: {case_row.get('CrimeNo')}
Registered: {case_row.get('CrimeRegisteredDate')}
Crime type: {case_row.get('CrimeHeadName')}
Status: {case_row.get('CaseStatusName')}
Station: {case_row.get('UnitName')}
Brief facts: {case_row.get('BriefFacts') or 'Not recorded'}
Accused (TOON):
{accused_toon}
Victims (TOON):
{victim_toon}

Write the case brief."""
    return CASE_SUMMARY_SYSTEM_PROMPT, user_prompt
