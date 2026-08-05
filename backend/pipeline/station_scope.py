"""
Enforces station-level row visibility on LLM-generated SQL before execution.
Runs after generate_sql()/validate_sql() succeed, before execute_query().
Accelerated with native C++20 compiled binary shared library (native_station_scope.so).
"""
import os
import re
import sys
import ctypes
from auth.role_guard import get_scoped_unit_ids

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_SO_PATH = os.path.join(_THIS_DIR, "native_station_scope", "native_station_scope.so")

class _ClauseResult(ctypes.Structure):
    _fields_ = [("clause_name", ctypes.c_void_p), ("offset", ctypes.c_int)]

_native_scope_lib = None
if os.path.exists(_SO_PATH):
    try:
        _native_scope_lib = ctypes.CDLL(_SO_PATH)
        _native_scope_lib.find_top_level_clause_c.argtypes = [ctypes.c_char_p]
        _native_scope_lib.find_top_level_clause_c.restype = _ClauseResult
        _native_scope_lib.inject_scope_condition_c.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        _native_scope_lib.inject_scope_condition_c.restype = ctypes.c_void_p
        _native_scope_lib.free_station_scope_string_c.argtypes = [ctypes.c_void_p]
        _native_scope_lib.free_station_scope_string_c.restype = None
    except Exception as e:
        print(f"[FALLBACK] C++ Native Station Scope Engine: Could not load native_station_scope.so ({e}). Falling back to pure Python SQL AST parser.", file=sys.stderr)
        _native_scope_lib = None


SQL_KEYWORDS = (
    r"WHERE|JOIN|LEFT|RIGHT|INNER|OUTER|CROSS|STRAIGHT_JOIN|ON|GROUP|HAVING|"
    r"ORDER|LIMIT|UNION|USING|SET|AS|END"
)

_CASEMASTER_REF_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+`?CaseMaster`?"
    r"(?:\s+(?:AS\s+)?`?(?!(?:" + SQL_KEYWORDS + r")\b)([A-Za-z_][A-Za-z0-9_]*)`?)?",
    re.IGNORECASE
)

_EMPLOYEE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+`?Employee`?"
    r"(?:\s+(?:AS\s+)?`?(?!(?:" + SQL_KEYWORDS + r")\b)([A-Za-z_][A-Za-z0-9_]*)`?)?",
    re.IGNORECASE
)

_WIDE_SCOPE_KEYWORDS = (
    "karnataka", "state", "all stations", "district", "statewide", "all cases"
)
_FIRST_PERSON_KEYWORDS = (
    "my", "i'm", "assigned to me", "i am", "my station", "me"
)


class StationScopeError(Exception):
    """Raised when a query can't be confidently scoped. Caller must fail closed."""


def _casemaster_alias(sql: str) -> str | None:
    """Extract the alias of CaseMaster from the FROM/JOIN clause, or None if not found."""
    m = _CASEMASTER_REF_RE.search(sql)
    if not m:
        return None
    return m.group(1) or "CaseMaster"


def _employee_alias(sql: str) -> str | None:
    """Extract the alias of Employee from the FROM/JOIN clause, or None if not found."""
    m = _EMPLOYEE_REF_RE.search(sql)
    if not m:
        return None
    return m.group(1) or "Employee"


def _find_top_level_clause(sql: str) -> tuple[str | None, int]:
    """
    Find top-level WHERE or boundary clause (GROUP BY, HAVING, ORDER BY, LIMIT, UNION).
    Uses C++ binary if available, with pure Python AST fallback.
    """
    if _native_scope_lib:
        res = _native_scope_lib.find_top_level_clause_c(sql.encode("utf-8"))
        if res.clause_name:
            clause = ctypes.string_at(res.clause_name).decode("utf-8")
            if clause:
                return clause, res.offset
        return None, -1

    in_single = False
    in_double = False
    in_backtick = False
    paren_depth = 0

    n = len(sql)
    clauses = ["WHERE", "GROUP BY", "HAVING", "ORDER BY", "LIMIT", "UNION"]

    i = 0
    while i < n:
        char = sql[i]

        if char == "'" and not in_double and not in_backtick:
            in_single = not in_single
            i += 1
            continue
        elif char == '"' and not in_single and not in_backtick:
            in_double = not in_double
            i += 1
            continue
        elif char == "`" and not in_single and not in_double:
            in_backtick = not in_backtick
            i += 1
            continue

        if in_single or in_double or in_backtick:
            i += 1
            continue

        if char == "(":
            paren_depth += 1
            i += 1
            continue
        elif char == ")":
            if paren_depth > 0:
                paren_depth -= 1
            i += 1
            continue

        if paren_depth == 0:
            prev_is_word = (i > 0 and (sql[i - 1].isalnum() or sql[i - 1] == "_"))
            if not prev_is_word:
                for clause in clauses:
                    kw_len = len(clause)
                    if sql[i : i + kw_len].upper() == clause:
                        next_char = sql[i + kw_len] if (i + kw_len < n) else " "
                        if not (next_char.isalnum() or next_char == "_"):
                            return clause, i
        i += 1
    return None, -1


def _compute_scope_disclaimer_needed(question: str, was_scoped: bool) -> bool:
    if not was_scoped or not question:
        return False

    q_lower = question.lower()
    has_wide_scope = any(kw in q_lower for kw in _WIDE_SCOPE_KEYWORDS)
    has_first_person = any(kw in q_lower for kw in _FIRST_PERSON_KEYWORDS)

    return has_wide_scope and not has_first_person


async def enforce_station_scope(sql: str, officer: dict, question: str = "") -> tuple[str, bool, bool]:
    """
    Returns (possibly-rewritten sql, was_scoped, scope_disclaimer_needed).
    Uses C++ binary shared library (`native_station_scope.so`) for native performance.
    """
    scoped_ids = await get_scoped_unit_ids(officer)
    if scoped_ids is None:
        return sql, False, False

    if not scoped_ids:
        scoped_ids = [-1]

    placeholders = ",".join(str(int(i)) for i in scoped_ids)
    employee_id = officer.get("EmployeeID") or officer.get("officer_id")

    cm_alias = _casemaster_alias(sql)
    emp_alias = _employee_alias(sql)

    if cm_alias:
        has_person_id_filter = bool(employee_id and re.search(r"\bPolicePersonID\s*=", sql, re.IGNORECASE))
        if has_person_id_filter:
            condition = f"({cm_alias}.PoliceStationID IN ({placeholders}) OR {cm_alias}.PolicePersonID = {int(employee_id)})"
        else:
            condition = f"{cm_alias}.PoliceStationID IN ({placeholders})"
    elif emp_alias:
        condition = f"{emp_alias}.UnitID IN ({placeholders})"
    else:
        raise StationScopeError(
            "Could not locate CaseMaster or Employee in generated SQL to apply station scope"
        )

    if placeholders in sql and (f"{emp_alias}.UnitID" in sql or f"{cm_alias}.PoliceStationID" in sql):
        return sql, True, False

    if _native_scope_lib:
        ptr = _native_scope_lib.inject_scope_condition_c(sql.encode("utf-8"), condition.encode("utf-8"))
        if ptr:
            rewritten = ctypes.string_at(ptr).decode("utf-8")
            _native_scope_lib.free_station_scope_string_c(ptr)
            disclaimer_needed = _compute_scope_disclaimer_needed(question, was_scoped=True)
            return rewritten, True, disclaimer_needed

    clause_name, idx = _find_top_level_clause(sql)

    if clause_name == "WHERE":
        insert_at = idx + len("WHERE")
        rewritten = sql[:insert_at] + f" {condition} AND" + sql[insert_at:]
    elif clause_name in ("GROUP BY", "HAVING", "ORDER BY", "LIMIT", "UNION"):
        rewritten = sql[:idx].rstrip() + f" WHERE {condition} " + sql[idx:]
    else:
        rewritten = sql.rstrip() + f" WHERE {condition}"

    disclaimer_needed = _compute_scope_disclaimer_needed(question, was_scoped=True)
    return rewritten, True, disclaimer_needed
