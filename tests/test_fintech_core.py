from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from fintech_core.api import _build_simulation_llm, app
from fintech_core.corpus import load_default_chunks
from fintech_core.delta_engine import RollingWindowDeltaEngine
from fintech_core.rag_pipeline import generate_verified_explanation
from fintech_core.reconciliation import BankReconciliationEngine
from fintech_core.retriever import SimpleTFIDFRetriever
from fintech_core.seed_data import (
    get_seed_bank_feed,
    get_seed_events,
    get_seed_ledger,
)


def _build_engine():
    engine = BankReconciliationEngine(get_seed_ledger())
    engine.reconcile(get_seed_bank_feed())
    return engine


def test_reconciliation_exact_and_tds_partial():
    engine = _build_engine()
    matches = {match.bank_tx_id: match for match in engine.matches}

    exact = matches["BNK-NEFT-9001"]
    assert exact.match_type == "EXACT_DETERMINISTIC"
    assert exact.status == "AUTO_RECONCILED"
    assert exact.variance_amount == Decimal("0")
    assert exact.confidence == 1.0

    tds = matches["BNK-NEFT-9002"]
    assert tds.match_type == "PARTIAL_OR_FUZZY_LLM"
    assert tds.status == "PENDING_HUMAN_APPROVAL"
    assert tds.variance_amount == Decimal("10000.00")
    assert tds.matched_ledger_ids == ["LED-1002"]

    garbled = matches["BNK-IMPS-9003"]
    assert garbled.match_type == "UNMATCHED"
    assert garbled.status == "PENDING_HUMAN_APPROVAL"


def test_reconciliation_human_approval_updates_status():
    engine = _build_engine()
    updated = engine.resolve_human_decision("BNK-NEFT-9002", "APPROVED")
    assert updated.status == "APPROVED"
    assert engine.matches[1].status == "APPROVED"
    assert len(engine.audit_log) == 1
    assert engine.audit_log[0]["new_status"] == "APPROVED"


def test_delta_idempotency_blocks_duplicate():
    engine = RollingWindowDeltaEngine()
    events = get_seed_events()
    first = engine.ingest_event(events[0])
    assert first["accepted"] is True
    duplicate = engine.ingest_event(events[0])
    assert duplicate["accepted"] is False
    assert duplicate["reason"] == "DUPLICATE_IDEMPOTENCY_KEY"
    assert duplicate["alert"] is None
    assert len(engine.all_events()) == 1


def test_delta_late_arrival_emits_immutable_alert():
    engine = RollingWindowDeltaEngine()
    results = [engine.ingest_event(event) for event in get_seed_events()]
    alert = results[-1]["alert"]
    assert alert is not None
    assert alert.previous_window_total == Decimal("160000.00")
    assert alert.new_window_total == Decimal("210000.00")
    assert alert.threshold == Decimal("200000")
    assert alert.is_late_arrival is True
    assert alert.triggering_event_key == "EVT-904-003"
    assert len(engine.alerts) == 1
    with pytest.raises(ValidationError):
        alert.new_window_total = Decimal("1")


def test_rag_valid_citation_passes_first_attempt():
    retriever = SimpleTFIDFRetriever(load_default_chunks())
    llm_fn = _build_simulation_llm("VALID")
    result = generate_verified_explanation(
        "ALERT-1",
        "cash transaction reporting threshold 1000000",
        retriever,
        llm_fn,
    )
    assert result.status == "VERIFIED"
    assert result.attempts == 1
    assert len(result.verified_claims) == 1
    assert result.failures == []


def test_rag_quote_mismatch_retries_and_passes():
    retriever = SimpleTFIDFRetriever(load_default_chunks())
    llm_fn = _build_simulation_llm("RETRY_FIX")
    result = generate_verified_explanation(
        "ALERT-2",
        "cash transaction reporting threshold 1000000",
        retriever,
        llm_fn,
    )
    assert result.status == "VERIFIED"
    assert result.attempts == 2


def test_rag_threshold_mismatch_fails_closed():
    retriever = SimpleTFIDFRetriever(load_default_chunks())
    llm_fn = _build_simulation_llm("HALLUCINATE_FAIL")
    result = generate_verified_explanation(
        "ALERT-3",
        "cash transaction reporting threshold 1000000",
        retriever,
        llm_fn,
    )
    assert result.status == "ESCALATED_TO_HUMAN"
    assert result.attempts == 3
    assert result.summary is None
    assert len(result.failures) > 0
    error_codes = {failure.error_code for failure in result.failures}
    assert "THRESHOLD_MISMATCH" in error_codes


def test_fastapi_health_and_ui_served():
    client = TestClient(app)
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    index = client.get("/")
    assert index.status_code == 200
    assert "Deterministic Ops Console" in index.text
