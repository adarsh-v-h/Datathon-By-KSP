"""
Sequential Diagnostic Test Suite.

Exercises live service dependencies and end-to-end code integration flows in order:
Phase 1: Service Pings (MySQL, LLMs, Zia STT/TTS/TTT, NoSQL, Cache)
Phase 2: Interactive Smoke Tests (correctness check of responses)
Phase 3: End-to-End Feature Flows (full pipeline integration calling production files)
"""

import sys
import os
import asyncio
import uuid
import contextlib
import pytest
from unittest.mock import patch

# Ensure the backend directory is in the import path
_here = os.path.dirname(os.path.abspath(__file__))
_backend_root = os.path.dirname(_here)
if _backend_root not in sys.path:
    sys.path.insert(0, _backend_root)

# Helper context manager to bypass 'if "pytest" in sys.modules' constraints in client modules
@contextlib.contextmanager
def bypass_pytest_check():
    pytest_module = sys.modules.pop("pytest", None)
    try:
        yield
    finally:
        if pytest_module is not None:
            sys.modules["pytest"] = pytest_module


class TestSequentialDiagnostic:
    # Diagnostic progression state tracking
    phase_1_ok = False
    phase_2_ok = False

    @pytest.fixture(autouse=True, scope="class")
    async def system_setup(self):
        """Global initialization of http client and DB connection pools."""
        from db.connection import create_pool, close_pool
        from http_client import init_http_client, close_http_client
        
        init_http_client()
        await create_pool()
        yield
        await close_pool()
        await close_http_client()

    @pytest.mark.anyio
    async def test_01_service_pings(self):
        """Phase 1: Check live network availability of every external service."""
        
        # 1. AWS RDS MySQL Database
        from db.connection import execute_query
        try:
            await execute_query("SELECT 1")
        except Exception as e:
            pytest.fail(f"Phase 1 Failure: MySQL RDS Database is not reachable: {e}")

        # 2. QuickML LLM Services
        from llm.client import ping_model
        with bypass_pytest_check():
            try:
                sql_ok = await ping_model("MODEL_SQL")
                ans_ok = await ping_model("MODEL_ANSWER")
            except Exception as e:
                pytest.fail(f"Phase 1 Failure: QuickML LLM ping failed with error: {e}")

        if not sql_ok:
            pytest.fail("Phase 1 Failure: QuickML MODEL_SQL LLM is not reachable (ping returned False)")
        if not ans_ok:
            pytest.fail("Phase 1 Failure: QuickML MODEL_ANSWER LLM is not reachable (ping returned False)")

        # 3. Zia Speech / Voice / Translation Services
        from zia.zia_service import synthesize_speech, transcribe_audio, translate_to_english
        try:
            await synthesize_speech("OK", language="en")
        except Exception as e:
            pytest.fail(f"Phase 1 Failure: Zia Speech Synthesis (TTS) is not reachable: {e}")
        try:
            dummy_wav = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x11\x2b\x00\x00\x11\x2b\x00\x00\x01\x00\x08\x00data\x00\x00\x00\x00"
            await transcribe_audio(dummy_wav, language="en")
        except Exception as e:
            from zia.zia_service import VoiceError
            if not isinstance(e, VoiceError) or "empty transcript" not in str(e).lower():
                pytest.fail(f"Phase 1 Failure: Zia Speech Recognition (STT) is not reachable: {e}")
        try:
            trans_res = await translate_to_english("ನಮಸ್ಕಾರ", "kn")
            if trans_res == "ನಮಸ್ಕಾರ":
                pytest.fail("Phase 1 Failure: Zia Translation (TTT) is not reachable (returned source text)")
        except Exception as e:
            pytest.fail(f"Phase 1 Failure: Zia Translation (TTT) is not reachable: {e}")

        # 4. Catalyst NoSQL Tables (Transcripts & Sessions)
        from conversation.history import _get_transcripts_collection
        from conversation.session_store import _get_sessions_collection
        from db.nosql_client import get_document
        try:
            await get_document(_get_transcripts_collection(), "__probe__")
        except Exception as e:
            pytest.fail(f"Phase 1 Failure: Catalyst NoSQL Transcripts Table is not reachable: {e}")
        try:
            await get_document(_get_sessions_collection(), "__probe__")
        except Exception as e:
            pytest.fail(f"Phase 1 Failure: Catalyst NoSQL Sessions Table is not reachable: {e}")

        # 5. Catalyst Cache
        from db.cache_client import put_value
        try:
            write_ok = await put_value("ping_probe_key", "ok", expiry_in_hours=1)
            if not write_ok:
                pytest.fail("Phase 1 Failure: Catalyst Cache write returned False")
        except Exception as e:
            pytest.fail(f"Phase 1 Failure: Catalyst Cache is not reachable: {e}")

        # If we reached here, Phase 1 succeeded!
        TestSequentialDiagnostic.phase_1_ok = True

    @pytest.mark.anyio
    async def test_02_interactive_smoke_tests(self):
        """Phase 2: Perform data exchange with each service to verify correct values."""
        if not TestSequentialDiagnostic.phase_1_ok:
            pytest.fail("Stopping immediately: Phase 1 (Service Pings) failed.")

        # 1. QuickML LLM SQL Generation
        from llm.client import call_llm
        with bypass_pytest_check():
            try:
                sql_result = await call_llm(
                    model_key="MODEL_SQL",
                    prompt="How many theft cases are open?",
                    system_prompt="Translate the query to MySQL SQL."
                )
            except Exception as e:
                pytest.fail(f"Phase 2 Failure: QuickML MODEL_SQL failed to generate query: {e}")

        assert sql_result and isinstance(sql_result, str), "Phase 2 Failure: MODEL_SQL returned empty response"
        assert "SELECT" in sql_result.upper(), f"Phase 2 Failure: MODEL_SQL response is not valid SQL: {sql_result}"

        # 2. QuickML LLM Question Answering
        with bypass_pytest_check():
            try:
                ans_result = await call_llm(
                    model_key="MODEL_ANSWER",
                    prompt="Say OK.",
                    system_prompt="You are a helpful assistant."
                )
            except Exception as e:
                pytest.fail(f"Phase 2 Failure: QuickML MODEL_ANSWER failed to respond: {e}")

        assert ans_result and isinstance(ans_result, str), "Phase 2 Failure: MODEL_ANSWER returned empty response"

        # 3. Zia TTS (Speech Synthesis) Correctness
        from zia.zia_service import synthesize_speech
        try:
            audio_data = await synthesize_speech("Hello diagnostic test", language="en")
        except Exception as e:
            pytest.fail(f"Phase 2 Failure: Zia TTS speech synthesis failed: {e}")

        assert audio_data and isinstance(audio_data, bytes), "Phase 2 Failure: Zia TTS returned empty audio bytes"
        assert audio_data.startswith(b"RIFF") and b"WAVE" in audio_data[:16], "Phase 2 Failure: Zia TTS did not return valid WAV audio"

        # 4. Zia Translation Correctness
        from zia.zia_service import translate_to_english
        try:
            trans_result = await translate_to_english("ನಮಸ್ಕಾರ", "kn")
        except Exception as e:
            pytest.fail(f"Phase 2 Failure: Zia Translation failed: {e}")

        assert trans_result and isinstance(trans_result, str), "Phase 2 Failure: Zia Translation returned empty text"
        assert trans_result.strip().lower() in ("hello", "namaste", "greetings", "namaskara", "hi"), f"Phase 2 Failure: Zia Translation returned unexpected result: {trans_result}"

        # 5. Catalyst Cache Read/Write cycle correctness
        from db.cache_client import get_value, put_value, delete_value
        test_key = f"smoke_test_{uuid.uuid4().hex[:8]}"
        test_val = "diagnostic_payload_123"
        try:
            await put_value(test_key, test_val, expiry_in_hours=1)
            read_val = await get_value(test_key)
            assert read_val == test_val, f"Cache read value '{read_val}' does not match written value '{test_val}'"
            await delete_value(test_key)
        except Exception as e:
            pytest.fail(f"Phase 2 Failure: Catalyst Cache write-read-delete cycle failed: {e}")

        # 6. Catalyst NoSQL Read/Write cycle correctness
        from db.nosql_client import insert_document, get_document, delete_document
        from conversation.session_store import _get_sessions_collection
        test_doc_id = f"test-sess-{uuid.uuid4().hex[:8]}"
        test_doc_data = {
            "id": test_doc_id,
            "officer_id": 9999,
            "title": "Smoke Test Session",
            "message_count": 0,
            "created_at": "2026-08-11T00:00:00Z",
            "updated_at": "2026-08-11T00:00:00Z"
        }
        try:
            insert_ok = await insert_document(_get_sessions_collection(), test_doc_id, test_doc_data, key_name="session_id")
            assert insert_ok, "NoSQL insert document returned False"
            retrieved = await get_document(_get_sessions_collection(), test_doc_id, key_name="session_id")
            assert retrieved is not None, "Failed to retrieve inserted document from NoSQL"
            assert retrieved.get("title") == "Smoke Test Session", f"Retrieved document title mismatch: {retrieved}"
            delete_ok = await delete_document(_get_sessions_collection(), test_doc_id, key_name="session_id")
            assert delete_ok, "NoSQL delete document returned False"
        except Exception as e:
            pytest.fail(f"Phase 2 Failure: Catalyst NoSQL read-write-delete cycle failed: {e}")

        # 7. MySQL database schema validation
        from db.connection import execute_query
        try:
            rows = await execute_query("SELECT COUNT(*) AS total_cases FROM CaseMaster")
        except Exception as e:
            pytest.fail(f"Phase 2 Failure: MySQL database query failed: {e}")

        assert rows and len(rows) > 0, "MySQL count returned empty list"
        assert "total_cases" in rows[0], f"MySQL count response keys mismatch: {rows[0]}"

        # If we reached here, Phase 2 succeeded!
        TestSequentialDiagnostic.phase_2_ok = True

    @pytest.mark.anyio
    async def test_03_end_to_end_feature_flows(self):
        """Phase 3: Run full integration flows through application entry points."""
        if not TestSequentialDiagnostic.phase_2_ok:
            pytest.fail("Stopping immediately: Phase 2 (Smoke Tests) failed.")

        # 1. Chat Pipeline Integration (SQL Routing)
        from pipeline.query_pipeline import run_pipeline
        with bypass_pytest_check():
            try:
                response = await run_pipeline(
                    question="How many cases are registered in Koramangala PS?",
                    session_id=f"test-diag-{uuid.uuid4().hex[:8]}",
                    officer={
                        "officer_id": 1,
                        "badge_number": "3254123",
                        "role": "supervisor",
                        "unit_id": 1,
                        "unit_name": "Koramangala PS"
                    }
                )
            except Exception as e:
                pytest.fail(f"Phase 3 Failure: Chat pipeline execution failed: {e}")

        assert response is not None, "Pipeline returned empty response object"
        assert response.answer_text, "Pipeline did not return any answer text"

        # 2. Zia Voice Transcription Integration
        from zia.zia_service import transcribe_audio_grpc, VoiceError
        dummy_wav = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x11\x2b\x00\x00\x11\x2b\x00\x00\x01\x00\x08\x00data\x00\x00\x00\x00"
        try:
            await transcribe_audio_grpc(dummy_wav, language="en")
        except Exception as e:
            # VoiceError (empty transcript) is expected and considered a successful API invocation for empty silence WAV.
            if not isinstance(e, VoiceError) or "empty transcript" not in str(e).lower():
                pytest.fail(f"Phase 3 Failure: Voice transcription flow failed with unexpected error: {e}")

        # 3. Report Analysis Flow
        from llm.document_client import analyze_report_grpc
        mock_report = b"KSP intelligence alert. Subhash Chandra was located at Koramangala."
        with bypass_pytest_check():
            try:
                answer, extracted, name, warning, error = await analyze_report_grpc(
                    file_bytes=mock_report,
                    file_name="intel_report.txt",
                    mime_type="text/plain",
                    prompt="Summarize locations",
                    history=[]
                )
            except Exception as e:
                pytest.fail(f"Phase 3 Failure: Report analysis flow failed: {e}")

        assert not error, f"Phase 3 Failure: Report analysis returned error: {error}"
        assert answer, "Phase 3 Failure: Report analysis returned empty answer text"
        assert extracted > 0, "Phase 3 Failure: Report analysis did not extract characters"
