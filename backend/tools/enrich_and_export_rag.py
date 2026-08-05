"""
Enriched RAG Export Pipeline

WHAT THIS DOES:
  1. Queries all cases from MySQL (same as export_cases_for_rag.py)
  2. For cases with templated/generic BriefFacts (< 80 chars), calls the LLM
     at temperature=0.5 to write a realistic, varied 3-4 sentence investigative
     narrative based on the structured case fields (accused, victim, sections,
     station, date). This dramatically improves RAG retrieval signal.
  3. Writes individual case .txt files to rag_export/
  4. Runs consolidation into rag_consolidated/ (grouped by crime category)

WHY: Zoho's RAG /answer endpoint finds documents by semantic similarity
between the query and chunk text. If every case has the same templated
"Incident of physical assault reported following a verbal dispute..." text,
every assault query returns all 63 assault cases with equal relevance --
the chunker can't distinguish them. Rich, varied narratives let the retriever
pull the right specific case.

USAGE:
  cd backend
  python enrich_and_export_rag.py [--skip-enrichment] [--dry-run] [--limit N]

  --skip-enrichment  : skip LLM enrichment, export raw BriefFacts as-is
  --dry-run          : show what would be written, don't write files
  --limit N          : only process the first N cases (for testing)
"""

import asyncio
import argparse
import os
import sys
import re

from pathlib import Path

# Ensure backend/ is on the path so db.*, config.*, llm.* resolve correctly
# when this script is run from any working directory.
_tools_dir = os.path.dirname(os.path.abspath(__file__))   # backend/tools/
_backend_dir = os.path.dirname(_tools_dir)                 # backend/
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from db.connection import execute_query, create_pool, close_pool


OUTPUT_DIR = "rag_export"
CONSOLIDATED_DIR = "rag_consolidated"

# BriefFacts shorter or equal to this length are considered templated / not useful
_TEMPLATE_THRESHOLD_CHARS = 80

# Phrases that clearly mark a BriefFacts as auto-generated seed data
_TEMPLATE_PHRASES = [
    "reported following a verbal dispute between neighbors",
    "complaint filed regarding theft of valuable personal assets from residential premises",
    "incident was reported to the police station",
    "case registered under section",
]


def _is_templated(brief_facts: str | None) -> bool:
    """Return True if BriefFacts looks like auto-generated filler text."""
    if not brief_facts or len(brief_facts.strip()) <= _TEMPLATE_THRESHOLD_CHARS:
        return True
    bf_lower = brief_facts.lower()
    return any(phrase in bf_lower for phrase in _TEMPLATE_PHRASES)


async def _enrich_narrative(case: dict) -> str:
    """
    Call MODEL_ANSWER at temperature=0.5 to write a realistic 3-4 sentence
    investigative narrative from structured case fields.
    Never raises -- returns the raw BriefFacts on failure.
    """
    from llm.client import call_llm, LLMError

    accused = case.get("AccusedNames") or "Unknown suspect"
    victim = case.get("VictimNames") or "an unspecified victim"
    station = case.get("StationName") or "the local police station"
    crime_no = case.get("CrimeNo", "")
    date = str(case.get("IncidentFromDate", ""))[:10]
    status = case.get("CaseStatusName") or "Under Investigation"
    sections = case.get("Sections") or "applicable IPC sections"
    brief = case.get("BriefFacts") or ""

    system_prompt = (
        "You are a Karnataka State Police case writer. "
        "Write a concise 3-4 sentence factual investigative narrative for a police case record. "
        "Be specific — mention the accused name, victim name, location context, and what happened. "
        "Write in the style of an official case brief: past tense, third person, no speculation. "
        "Do not add section numbers or legal citations. Output only the narrative prose, no headers."
    )

    user_prompt = (
        f"Crime No: {crime_no}\n"
        f"Date: {date}\n"
        f"Station: {station}\n"
        f"Accused: {accused}\n"
        f"Victim: {victim}\n"
        f"Sections: {sections}\n"
        f"Current Status: {status}\n"
        f"Existing Brief Facts (may be generic): {brief}\n\n"
        f"Write a specific, realistic 3-4 sentence investigative narrative for this case:"
    )

    try:
        result = await call_llm(
            model_key="MODEL_ANSWER",
            prompt=user_prompt,
            system_prompt=system_prompt,
            max_tokens=300,
            temperature=0.5,
        )
        return result.strip()
    except LLMError as e:
        print(f"  [WARN] LLM enrichment failed for {crime_no}: {e}", file=sys.stderr)
        return brief
    except Exception as e:
        print(f"  [WARN] Unexpected enrichment error for {crime_no}: {e}", file=sys.stderr)
        return brief


def _format_case_file(case: dict, enriched_facts: str) -> str:
    return (
        f"CASE REPORT\n"
        f"Station: {case.get('StationName') or 'Unknown'}\n"
        f"Crime No: {case.get('CrimeNo')}\n"
        f"Date of Incident: {case.get('IncidentFromDate')}\n"
        f"Status: {case.get('CaseStatusName') or 'Unknown'}\n"
        f"\n"
        f"ACCUSED: {case.get('AccusedNames') or 'Not on record'}\n"
        f"VICTIM: {case.get('VictimNames') or 'Not on record'}\n"
        f"SECTIONS: {case.get('Sections') or 'Not on record'}\n"
        f"\n"
        f"BRIEF FACTS:\n"
        f"{enriched_facts}\n"
    )


async def main(skip_enrichment: bool, dry_run: bool, limit: int | None):
    await create_pool()
    try:
        script_dir = Path(__file__).resolve().parent
        output_path = script_dir / OUTPUT_DIR
        output_path.mkdir(exist_ok=True)

        cases = await execute_query("""
            SELECT
                cm.CaseMasterID,
                cm.CrimeNo,
                cm.IncidentFromDate,
                cm.BriefFacts,
                csm.CaseStatusName,
                u.UnitName AS StationName,
                GROUP_CONCAT(DISTINCT a.AccusedName SEPARATOR ', ') AS AccusedNames,
                GROUP_CONCAT(DISTINCT v.VictimName SEPARATOR ', ') AS VictimNames,
                GROUP_CONCAT(DISTINCT s.SectionDescription SEPARATOR '; ') AS Sections
            FROM CaseMaster cm
            LEFT JOIN CaseStatusMaster csm ON cm.CaseStatusID = csm.CaseStatusID
            LEFT JOIN Unit u ON cm.PoliceStationID = u.UnitID
            LEFT JOIN Accused a ON a.CaseMasterID = cm.CaseMasterID
            LEFT JOIN Victim v ON v.CaseMasterID = cm.CaseMasterID
            LEFT JOIN ActSectionAssociation asa ON asa.CaseMasterID = cm.CaseMasterID
            LEFT JOIN Section s ON s.SectionCode = asa.SectionID AND s.ActCode = asa.ActID
            GROUP BY cm.CaseMasterID
        """)

        if limit:
            cases = cases[:limit]

        print(f"Found {len(cases)} cases. Processing...\n")

        needs_enrichment = [c for c in cases if _is_templated(c.get("BriefFacts"))]
        good_narratives = [c for c in cases if not _is_templated(c.get("BriefFacts"))]

        print(f"  {len(good_narratives)} cases have good narratives (will use as-is)")
        print(f"  {len(needs_enrichment)} cases have templated/missing BriefFacts (will enrich)\n")

        written = 0
        enriched_count = 0

        for case in cases:
            crime_no = case.get("CrimeNo", "unknown")
            safe_name = re.sub(r"[/\\]", "_", crime_no)
            filepath = output_path / f"case_{safe_name}.txt"

            brief = case.get("BriefFacts") or ""

            if not skip_enrichment and _is_templated(brief):
                print(f"  Enriching {crime_no}...")
                enriched_facts = await _enrich_narrative(case)
                enriched_count += 1
            else:
                enriched_facts = brief or "No brief facts on record."

            content = _format_case_file(case, enriched_facts)

            if dry_run:
                print(f"  [DRY RUN] Would write: {filepath.name}")
                print(f"    Facts preview: {enriched_facts[:100]}...")
            else:
                filepath.write_text(content, encoding="utf-8")
                written += 1

        if dry_run:
            print(f"\n[DRY RUN] Would write {len(cases)} case files to {output_path}/")
            print(f"[DRY RUN] Would enrich {len(needs_enrichment)} cases via LLM")
            return

        print(f"\nDone. {written} files written to {output_path}/")
        if not skip_enrichment:
            print(f"  {enriched_count} cases had their narratives enriched by LLM")

        # Run consolidation
        print("\nTriggering consolidation into crime-category documents...")
        from tools.consolidate_cases import consolidate
        consolidated_path = script_dir / CONSOLIDATED_DIR
        manifest = consolidate(output_path, consolidated_path, max_size_kb=100)

        print(f"\n✅ Pipeline complete.")
        print(f"   Consolidated files in: {consolidated_path}/")
        print(f"   Upload all .txt files from that folder to your Zoho Catalyst KB.")
        print(f"   Then run:  python kb_sync.py  to update KB_DOCUMENT_IDS in .env")

    finally:
        await close_pool()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Export enriched case narratives and consolidate for Zoho Catalyst KB."
    )
    parser.add_argument(
        "--skip-enrichment", action="store_true",
        help="Skip LLM narrative enrichment — export raw BriefFacts as-is",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would be written without actually writing files",
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="Only process first N cases (useful for testing enrichment quality)",
    )
    args = parser.parse_args()
    asyncio.run(main(
        skip_enrichment=args.skip_enrichment,
        dry_run=args.dry_run,
        limit=args.limit,
    ))
