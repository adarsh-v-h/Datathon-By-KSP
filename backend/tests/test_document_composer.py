"""
Unit tests for backend/pipeline/document_composer.py
"""

from pipeline.document_composer import DocumentComposer


def test_compose_case_document():
    case_row = {
        "CrimeNo": "284",
        "CrimeHeadName": "Robbery",
        "BriefFacts": "Armed robbery at jewelry shop near bus stop.",
        "CaseStatusName": "Under Investigation",
        "UnitName": "Koramangala PS",
        "PoliceStationID": 14,
        "DistrictID": 3,
        "CrimeRegisteredDate": "2024-05-10",
    }
    accused_list = [{"AccusedName": "Mahesh Gowda", "AgeYear": 32}]
    victim_list = [{"VictimName": "Suresh Kumar", "AgeYear": 45}]
    evidence_list = [{"ItemType": "CCTV Footage"}, {"ItemType": "Stolen Necklace"}]
    timeline_list = [{"Event": "FIR Filed", "Date": "2024-05-10"}]
    acts_sections = ["IPC 392", "IPC 397"]

    doc = DocumentComposer.compose_case_document(
        case_row=case_row,
        accused_list=accused_list,
        victim_list=victim_list,
        evidence_list=evidence_list,
        timeline_list=timeline_list,
        acts_sections=acts_sections,
        risk_score=7.5,
    )

    assert doc.entity_id == "284"
    assert doc.status == "READY"
    assert doc.prompt_version == "v1.0"
    assert doc.station_id == 14
    assert "IPC 392" in doc.acts_sections
    assert len(doc.evidence_list) == 2
    assert "Armed robbery" in doc.curated_embedding_text
    assert "Mahesh Gowda" in doc.summary_text
