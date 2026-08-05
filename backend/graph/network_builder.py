"""
Builds vis.js-compatible network graphs.
Graph edges are DERIVED from official KSP schema (CaseMaster, Accused) —
no case_relationships table. This stays faithful to what KSP actually specified.
"""

from db.connection import execute_query


# CONTRACT
# takes:  case_master_id (int) — CaseMasterID to find co-accused within
# returns: (list[dict]) — rows with AccusedMasterID and AccusedName of other accused in the same case
# raises:  Exception — when DB query fails
async def _fetch_co_accused_links(case_master_id: int) -> list[dict]:
    """Other accused in the SAME case — trivially co-accused."""
    return await execute_query(
        """SELECT a2.AccusedMasterID, a2.AccusedName
           FROM Accused a1
           JOIN Accused a2 ON a1.CaseMasterID = a2.CaseMasterID
             AND a1.AccusedMasterID != a2.AccusedMasterID
           WHERE a1.CaseMasterID = %s""",
        (case_master_id,)
    )


# CONTRACT
# takes:  accused_name (str) — name to search for across all cases
# returns: (list[dict]) — rows with CaseMasterID, CrimeNo, AccusedMasterID for matching accused
# raises:  Exception — when DB query fails
async def _fetch_repeat_appearances(accused_name: str) -> list[dict]:
    """Other cases featuring an accused with the same name."""
    return await execute_query(
        """SELECT cm.CaseMasterID, cm.CrimeNo, a.AccusedMasterID
           FROM Accused a
           JOIN CaseMaster cm ON cm.CaseMasterID = a.CaseMasterID
           WHERE a.AccusedName = %s""",
        (accused_name,)
    )


# CONTRACT
# takes:  crime_minor_head_id (int) — crime type ID, police_station_id (int) — station ID, case_master_id (int) — ID to exclude from results
# returns: (list[dict]) — up to 10 rows with CaseMasterID and CrimeNo of pattern-similar cases
# raises:  Exception — when DB query fails
async def _fetch_similar_pattern_cases(crime_minor_head_id: int, police_station_id: int, case_master_id: int) -> list[dict]:
    """Cases with same crime type at same station — possible pattern link."""
    return await execute_query(
        """SELECT cm.CaseMasterID, cm.CrimeNo
           FROM CaseMaster cm
           WHERE cm.CrimeMinorHeadID = %s
             AND cm.PoliceStationID = %s
             AND cm.CaseMasterID != %s
           LIMIT 10""",
        (crime_minor_head_id, police_station_id, case_master_id)
    )


# CONTRACT
# takes:  victim_name (str) — name to search for across all cases
# returns: (list[dict]) — rows with CaseMasterID, CrimeNo, VictimMasterID for matching victim
# raises:  Exception — when DB query fails
async def _fetch_victim_appearances(victim_name: str) -> list[dict]:
    """Other cases featuring a victim with the same name."""
    if not victim_name:
        return []
    return await execute_query(
        """SELECT cm.CaseMasterID, cm.CrimeNo, v.VictimMasterID
           FROM Victim v
           JOIN CaseMaster cm ON cm.CaseMasterID = v.CaseMasterID
           WHERE v.VictimName = %s""",
        (victim_name,)
    )


# CONTRACT
# takes:  victim_name (str) — name to search for across all accused records
# returns: (list[dict]) — rows with CaseMasterID, CrimeNo, AccusedMasterID where victim is an accused
# raises:  Exception — when DB query fails
async def _fetch_victim_as_accused_appearances(victim_name: str) -> list[dict]:
    """Cases where a victim appears as an ACCUSED in another case."""
    if not victim_name:
        return []
    return await execute_query(
        """SELECT cm.CaseMasterID, cm.CrimeNo, a.AccusedMasterID
           FROM Accused a
           JOIN CaseMaster cm ON cm.CaseMasterID = a.CaseMasterID
           WHERE a.AccusedName = %s""",
        (victim_name,)
    )


# CONTRACT
# takes:  case_master_ids (list[int]) — list of CaseMasterIDs
# returns: (list[dict]) — micro-batched accused rows across all specified cases
# raises:  Exception — when DB query fails
async def _bulk_fetch_accused_for_cases(case_master_ids: list[int]) -> list[dict]:
    """Micro-batched bulk fetch of accused across multiple cases."""
    if not case_master_ids:
        return []
    format_strings = ','.join(['%s'] * len(case_master_ids))
    return await execute_query(
        f"""SELECT AccusedMasterID, AccusedName, CaseMasterID
            FROM Accused
            WHERE CaseMasterID IN ({format_strings})""",
        tuple(case_master_ids)
    )


# CONTRACT
# takes:  case_master_ids (list[int]) — list of CaseMasterIDs
# returns: (list[dict]) — micro-batched victim rows across all specified cases
# raises:  Exception — when DB query fails
async def _bulk_fetch_victims_for_cases(case_master_ids: list[int]) -> list[dict]:
    """Micro-batched bulk fetch of victims across multiple cases."""
    if not case_master_ids:
        return []
    format_strings = ','.join(['%s'] * len(case_master_ids))
    return await execute_query(
        f"""SELECT VictimMasterID, VictimName, CaseMasterID
            FROM Victim
            WHERE CaseMasterID IN ({format_strings})""",
        tuple(case_master_ids)
    )


# CONTRACT
# takes:  fir_id (int) — CaseMasterID to build the graph around
# returns: (dict) — vis.js-compatible graph with "nodes" and "edges" lists
# raises:  nothing (returns empty graph on missing case)
async def build_graph_for_fir(fir_id: int) -> dict:
    """Build complete non-streaming graph by aggregating all generator phases."""
    nodes = []
    edges = []
    async for chunk in stream_graph_for_fir_generator(fir_id):
        if chunk.get("nodes"):
            nodes.extend(chunk["nodes"])
        if chunk.get("edges"):
            edges.extend(chunk["edges"])
    return {"nodes": nodes, "edges": edges}


# CONTRACT
# takes:  accused_id (int) — AccusedMasterID to build the graph around
# returns: (dict) — vis.js-compatible graph with "nodes" and "edges" lists
# raises:  nothing (returns empty graph on missing accused)
async def build_graph_for_accused(accused_id: int) -> dict:
    """Build complete non-streaming graph by aggregating all generator phases."""
    nodes = []
    edges = []
    async for chunk in stream_graph_for_accused_generator(accused_id):
        if chunk.get("nodes"):
            nodes.extend(chunk["nodes"])
        if chunk.get("edges"):
            edges.extend(chunk["edges"])
    return {"nodes": nodes, "edges": edges}


# CONTRACT
# takes:  fir_id (int) — CaseMasterID to build the graph around
# returns: (AsyncGenerator) — yields graph chunk dicts {"phase", "nodes", "edges"}
# raises:  nothing
async def stream_graph_for_fir_generator(fir_id: int):
    """
    Yields vis.js graph chunks incrementally in 3 phases:
    Phase 1 (Core): Central Case + Direct Accused + Direct Victims (<10ms)
    Phase 2 (Level 1 Expansions): Historical cases of Accused/Victims + Pattern-Similar Cases
    Phase 3 (Level 2 Deep Links): Secondary Co-Accused & Secondary Victims via Micro-batching
    """
    existing_node_ids = set()

    # --- Phase 1: Core Case Node + Direct Accused + Direct Victims ---
    cases = await execute_query(
        """SELECT cm.CaseMasterID, cm.CrimeNo, csh.CrimeHeadName, cm.CrimeMinorHeadID, cm.PoliceStationID
           FROM CaseMaster cm
           LEFT JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
           WHERE cm.CaseMasterID = %s""",
        (fir_id,)
    )
    if not cases:
        yield {"phase": "core", "nodes": [], "edges": []}
        return

    case = cases[0]
    core_case_id = f"case_{fir_id}"
    existing_node_ids.add(core_case_id)

    p1_nodes = [{
        "id": core_case_id,
        "label": case["CrimeNo"] or f"Case {fir_id}",
        "type": "case",
        "title": case.get("CrimeHeadName") or "Unknown crime type"
    }]
    p1_edges = []

    # Direct Accused
    accused_rows = await execute_query(
        "SELECT AccusedMasterID, AccusedName FROM Accused WHERE CaseMasterID = %s",
        (fir_id,)
    )
    for acc in accused_rows:
        node_id = f"accused_{acc['AccusedMasterID']}"
        existing_node_ids.add(node_id)
        p1_nodes.append({
            "id": node_id,
            "label": acc["AccusedName"] or f"Accused {acc['AccusedMasterID']}",
            "type": "accused"
        })
        p1_edges.append({
            "from": core_case_id,
            "to": node_id,
            "label": "accused_in"
        })

    # Direct Victims
    victim_rows = await execute_query(
        "SELECT VictimMasterID, VictimName FROM Victim WHERE CaseMasterID = %s",
        (fir_id,)
    )
    for vic in victim_rows:
        node_id = f"victim_{vic['VictimMasterID']}"
        existing_node_ids.add(node_id)
        p1_nodes.append({
            "id": node_id,
            "label": vic["VictimName"] or f"Victim {vic['VictimMasterID']}",
            "type": "victim"
        })
        p1_edges.append({
            "from": core_case_id,
            "to": node_id,
            "label": "victim_in"
        })

    yield {"phase": "core", "nodes": p1_nodes, "edges": p1_edges}

    # --- Phase 2: Level 1 Expansions (Historical Cases & Pattern Cases) ---
    p2_nodes = []
    p2_edges = []
    level_1_case_ids = set()

    # 1. Accused Historical Cases
    for acc in accused_rows:
        if not acc.get("AccusedName"):
            continue
        center_acc_id = f"accused_{acc['AccusedMasterID']}"
        acc_appearances = await _fetch_repeat_appearances(acc["AccusedName"])
        for ap in acc_appearances:
            if ap["CaseMasterID"] == fir_id:
                continue
            case_node_id = f"case_{ap['CaseMasterID']}"
            level_1_case_ids.add(ap["CaseMasterID"])

            if case_node_id not in existing_node_ids:
                existing_node_ids.add(case_node_id)
                p2_nodes.append({
                    "id": case_node_id,
                    "label": ap["CrimeNo"] or f"Case {ap['CaseMasterID']}",
                    "type": "case"
                })
            p2_edges.append({
                "from": center_acc_id,
                "to": case_node_id,
                "label": "repeat_offender"
            })

    # 2. Victim Historical Cases & Cross-Role Linkages
    for vic in victim_rows:
        if not vic.get("VictimName"):
            continue
        center_vic_id = f"victim_{vic['VictimMasterID']}"
        vic_appearances = await _fetch_victim_appearances(vic["VictimName"])
        for vp in vic_appearances:
            if vp["CaseMasterID"] == fir_id:
                continue
            case_node_id = f"case_{vp['CaseMasterID']}"
            level_1_case_ids.add(vp["CaseMasterID"])

            if case_node_id not in existing_node_ids:
                existing_node_ids.add(case_node_id)
                p2_nodes.append({
                    "id": case_node_id,
                    "label": vp["CrimeNo"] or f"Case {vp['CaseMasterID']}",
                    "type": "case"
                })
            p2_edges.append({
                "from": center_vic_id,
                "to": case_node_id,
                "label": "victim_in_other"
            })

        # Victim as Accused in another case
        vic_acc_appearances = await _fetch_victim_as_accused_appearances(vic["VictimName"])
        for va in vic_acc_appearances:
            if va["CaseMasterID"] == fir_id:
                continue
            case_node_id = f"case_{va['CaseMasterID']}"
            level_1_case_ids.add(va["CaseMasterID"])

            if case_node_id not in existing_node_ids:
                existing_node_ids.add(case_node_id)
                p2_nodes.append({
                    "id": case_node_id,
                    "label": va["CrimeNo"] or f"Case {va['CaseMasterID']}",
                    "type": "case"
                })
            p2_edges.append({
                "from": center_vic_id,
                "to": case_node_id,
                "label": "victim_is_accused"
            })

    # 3. Similar Pattern Cases
    if case.get("CrimeMinorHeadID") and case.get("PoliceStationID"):
        pattern_cases = await _fetch_similar_pattern_cases(
            case["CrimeMinorHeadID"], case["PoliceStationID"], fir_id
        )
        for pc in pattern_cases:
            p_node_id = f"case_{pc['CaseMasterID']}"
            level_1_case_ids.add(pc["CaseMasterID"])

            if p_node_id not in existing_node_ids:
                existing_node_ids.add(p_node_id)
                p2_nodes.append({
                    "id": p_node_id,
                    "label": pc["CrimeNo"] or f"Case {pc['CaseMasterID']}",
                    "type": "case",
                    "title": "Similar pattern"
                })
            p2_edges.append({
                "from": core_case_id,
                "to": p_node_id,
                "label": "similar_pattern"
            })

    if p2_nodes or p2_edges:
        yield {"phase": "level_1_expansions", "nodes": p2_nodes, "edges": p2_edges}

    # --- Phase 3: Level 2 Deep Links (Micro-batched Secondary Entities) ---
    if not level_1_case_ids:
        return

    p3_nodes = []
    p3_edges = []
    target_case_ids = list(level_1_case_ids)

    # Micro-batched Accused query across all Level-1 Cases
    secondary_accused = await _bulk_fetch_accused_for_cases(target_case_ids)
    for sec_acc in secondary_accused:
        acc_node_id = f"accused_{sec_acc['AccusedMasterID']}"
        parent_case_id = f"case_{sec_acc['CaseMasterID']}"

        if acc_node_id not in existing_node_ids:
            existing_node_ids.add(acc_node_id)
            p3_nodes.append({
                "id": acc_node_id,
                "label": sec_acc["AccusedName"] or f"Accused {sec_acc['AccusedMasterID']}",
                "type": "accused"
            })
        p3_edges.append({
            "from": parent_case_id,
            "to": acc_node_id,
            "label": "co_accused"
        })

    # Micro-batched Victim query across all Level-1 Cases
    secondary_victims = await _bulk_fetch_victims_for_cases(target_case_ids)
    for sec_vic in secondary_victims:
        vic_node_id = f"victim_{sec_vic['VictimMasterID']}"
        parent_case_id = f"case_{sec_vic['CaseMasterID']}"

        if vic_node_id not in existing_node_ids:
            existing_node_ids.add(vic_node_id)
            p3_nodes.append({
                "id": vic_node_id,
                "label": sec_vic["VictimName"] or f"Victim {sec_vic['VictimMasterID']}",
                "type": "victim"
            })
        p3_edges.append({
            "from": parent_case_id,
            "to": vic_node_id,
            "label": "victim_in"
        })

    if p3_nodes or p3_edges:
        yield {"phase": "level_2_deep_links", "nodes": p3_nodes, "edges": p3_edges}


# CONTRACT
# takes:  accused_id (int) — AccusedMasterID to build the graph around
# returns: (AsyncGenerator) — yields graph chunk dicts {"phase", "nodes", "edges"}
# raises:  nothing
async def stream_graph_for_accused_generator(accused_id: int):
    """
    Yields vis.js graph chunks incrementally in 3 phases:
    Phase 1 (Core): Center Accused Node + Directly Linked Cases + Direct Victims in those cases
    Phase 2 (Level 1 Expansions): Co-Accused & Repeat Cases
    Phase 3 (Level 2 Deep Links): Secondary Victims & Accused via Micro-batching
    """
    existing_node_ids = set()

    accused_rows = await execute_query(
        "SELECT AccusedMasterID, AccusedName, CaseMasterID FROM Accused WHERE AccusedMasterID = %s",
        (accused_id,)
    )
    if not accused_rows:
        yield {"phase": "core", "nodes": [], "edges": []}
        return

    acc = accused_rows[0]
    center_id = f"accused_{accused_id}"
    existing_node_ids.add(center_id)

    p1_nodes = [{
        "id": center_id,
        "label": acc["AccusedName"] or f"Accused {accused_id}",
        "type": "accused"
    }]
    p1_edges = []

    level_1_case_ids = set()
    appearances = await _fetch_repeat_appearances(acc["AccusedName"])
    for ap in appearances:
        case_node_id = f"case_{ap['CaseMasterID']}"
        level_1_case_ids.add(ap["CaseMasterID"])

        if case_node_id not in existing_node_ids:
            existing_node_ids.add(case_node_id)
            p1_nodes.append({
                "id": case_node_id,
                "label": ap["CrimeNo"] or f"Case {ap['CaseMasterID']}",
                "type": "case"
            })
        p1_edges.append({
            "from": center_id,
            "to": case_node_id,
            "label": "repeat_offender" if ap["CaseMasterID"] != acc["CaseMasterID"] else "accused_in"
        })

    yield {"phase": "core", "nodes": p1_nodes, "edges": p1_edges}

    # Phase 2: Micro-batched co-accused in those cases
    if not level_1_case_ids:
        return

    p2_nodes = []
    p2_edges = []
    target_cases = list(level_1_case_ids)

    co_accused_rows = await _bulk_fetch_accused_for_cases(target_cases)
    for co in co_accused_rows:
        if co["AccusedMasterID"] == accused_id:
            continue
        co_node_id = f"accused_{co['AccusedMasterID']}"
        parent_case_id = f"case_{co['CaseMasterID']}"

        if co_node_id not in existing_node_ids:
            existing_node_ids.add(co_node_id)
            p2_nodes.append({
                "id": co_node_id,
                "label": co["AccusedName"] or f"Accused {co['AccusedMasterID']}",
                "type": "accused"
            })
        p2_edges.append({
            "from": parent_case_id,
            "to": co_node_id,
            "label": "co_accused"
        })

    if p2_nodes or p2_edges:
        yield {"phase": "level_1_expansions", "nodes": p2_nodes, "edges": p2_edges}

    # Phase 3: Micro-batched victims in those cases
    p3_nodes = []
    p3_edges = []
    victim_rows = await _bulk_fetch_victims_for_cases(target_cases)
    for vic in victim_rows:
        vic_node_id = f"victim_{vic['VictimMasterID']}"
        parent_case_id = f"case_{vic['CaseMasterID']}"

        if vic_node_id not in existing_node_ids:
            existing_node_ids.add(vic_node_id)
            p3_nodes.append({
                "id": vic_node_id,
                "label": vic["VictimName"] or f"Victim {vic['VictimMasterID']}",
                "type": "victim"
            })
        p3_edges.append({
            "from": parent_case_id,
            "to": vic_node_id,
            "label": "victim_in"
        })

    if p3_nodes or p3_edges:
        yield {"phase": "level_2_deep_links", "nodes": p3_nodes, "edges": p3_edges}
