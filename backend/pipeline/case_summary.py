"""
LLM-generated case brief -- a short investigative summary of a single case,
built from structured CaseMaster/Accused/Victim facts. Uses MODEL_ANSWER via
the same call_llm() interface every other LLM call in the codebase already
uses -- no new model, no new plumbing.
"""
from db.connection import execute_query
from llm.client import call_llm, call_batch_llm, LLMError
from llm.prompts import build_case_summary_prompt


# CONTRACT
# takes:  case_master_id (int) — CaseMasterID of the case to summarize
# returns: (dict) — {"summary": str, "error": None} on success, or {"summary": None, "error": str} on failure
# raises:  nothing (never raises, errors surfaced in return dict)
async def generate_case_summary(case_master_id: int) -> dict:
    """
    Returns {"summary": str, "error": None} on success, or
    {"summary": None, "error": str} on any failure.
    """
    case_rows = await execute_query(
        """SELECT cm.CrimeNo, cm.CrimeRegisteredDate, cm.BriefFacts,
                  csh.CrimeHeadName, csm.CaseStatusName, u.UnitName
           FROM CaseMaster cm
           JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
           JOIN CaseStatusMaster csm ON csm.CaseStatusID = cm.CaseStatusID
           JOIN Unit u ON u.UnitID = cm.PoliceStationID
           WHERE cm.CaseMasterID = %s""",
        (case_master_id,)
    )
    if not case_rows:
        return {"summary": None, "error": "Case not found"}
    case_row = case_rows[0]

    accused_rows = await execute_query(
        "SELECT AccusedName, AgeYear FROM Accused WHERE CaseMasterID = %s",
        (case_master_id,)
    )
    victim_rows = await execute_query(
        "SELECT VictimName, AgeYear FROM Victim WHERE CaseMasterID = %s",
        (case_master_id,)
    )

    system_prompt, user_prompt = build_case_summary_prompt(case_row, accused_rows, victim_rows)

    try:
        summary = await call_llm("MODEL_ANSWER", user_prompt, system_prompt, max_tokens=4000)
        return {"summary": summary.strip(), "error": None}
    except LLMError:
        return {"summary": None, "error": "Summary generation is temporarily unavailable"}


# CONTRACT
# takes:  case_master_ids (list[int]) — list of CaseMasterIDs to summarize in batch
# returns: (dict[int, dict]) — map of case_id -> {"summary": str, "error": None}
# raises:  nothing
async def generate_batch_case_summaries(case_master_ids: list[int]) -> dict[int, dict]:
    """
    Generate summaries for multiple cases in parallel using gRPC CallBatchLLM.
    """
    if not case_master_ids:
        return {}

    items = []
    valid_ids = []
    for cid in case_master_ids:
        res = await generate_case_summary_prompt_data(cid)
        if res:
            sys_p, user_p = res
            items.append({"model_key": "MODEL_ANSWER", "prompt": user_p, "system_prompt": sys_p, "max_tokens": 4000})
            valid_ids.append(cid)

    if not items:
        return {cid: {"summary": None, "error": "Case not found"} for cid in case_master_ids}

    try:
        texts = await call_batch_llm(items)
        out = {}
        for cid, text in zip(valid_ids, texts):
            if text:
                out[cid] = {"summary": text.strip(), "error": None}
            else:
                out[cid] = {"summary": None, "error": "Summary generation failed"}
        return out
    except LLMError:
        return {cid: {"summary": None, "error": "Summary generation is temporarily unavailable"} for cid in case_master_ids}


async def generate_case_summary_prompt_data(case_master_id: int):
    case_rows = await execute_query(
        """SELECT cm.CrimeNo, cm.CrimeRegisteredDate, cm.BriefFacts,
                  csh.CrimeHeadName, csm.CaseStatusName, u.UnitName
           FROM CaseMaster cm
           JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
           JOIN CaseStatusMaster csm ON csm.CaseStatusID = cm.CaseStatusID
           JOIN Unit u ON u.UnitID = cm.PoliceStationID
           WHERE cm.CaseMasterID = %s""",
        (case_master_id,)
    )
    if not case_rows:
        return None
    case_row = case_rows[0]
    accused_rows = await execute_query("SELECT AccusedName, AgeYear FROM Accused WHERE CaseMasterID = %s", (case_master_id,))
    victim_rows = await execute_query("SELECT VictimName, AgeYear FROM Victim WHERE CaseMasterID = %s", (case_master_id,))
    return build_case_summary_prompt(case_row, accused_rows, victim_rows)
