from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class FintechBaseModel(BaseModel):
    model_config = ConfigDict(extra = "forbid", str_strip_whitespace = True)


class LedgerEntry(FintechBaseModel):
    ledger_id: str
    account_id: str
    expected_amount: Decimal
    reference_code: str
    created_at: datetime


class BankFeedRow(FintechBaseModel):
    bank_tx_id: str
    narration: str
    amount: Decimal
    rail: Literal["NEFT", "RTGS", "UPI", "IMPS"]
    settled_at: datetime


class ReconciliationMatch(FintechBaseModel):
    bank_tx_id: str
    matched_ledger_ids: List[str]
    match_type: Literal["EXACT_DETERMINISTIC", "PARTIAL_OR_FUZZY_LLM", "UNMATCHED"]
    variance_amount: Decimal
    confidence: float
    status: Literal["AUTO_RECONCILED", "PENDING_HUMAN_APPROVAL", "APPROVED", "REJECTED"]
    reason: str


class TransactionEvent(FintechBaseModel):
    idempotency_key: str
    account_id: str
    amount: Decimal
    event_timestamp: datetime
    received_timestamp: datetime


class DeltaAlert(FintechBaseModel):
    model_config = ConfigDict(extra = "forbid", frozen = True)

    delta_id: str
    account_id: str
    previous_window_total: Decimal
    new_window_total: Decimal
    threshold: Decimal
    triggering_event_key: str
    is_late_arrival: bool
    created_at: datetime


class PolicyChunk(FintechBaseModel):
    doc_id: str
    chunk_id: str
    title: str
    text: str


class CitationClaim(FintechBaseModel):
    claim_text: str
    doc_id: str
    chunk_id: str
    exact_quote: str
    extracted_threshold: Optional[Decimal] = None


class LLMExplanationDraft(FintechBaseModel):
    alert_id: str
    summary: str
    claims: List[CitationClaim] = Field(min_length = 1)


class VerificationFailure(FintechBaseModel):
    claim_index: int
    error_code: Literal["INVALID_CHUNK_ID", "QUOTE_NOT_FOUND", "THRESHOLD_MISMATCH", "EMPTY_CLAIMS"]
    detail: str


class VerifiedExplanation(FintechBaseModel):
    alert_id: str
    status: Literal["VERIFIED", "ESCALATED_TO_HUMAN"]
    attempts: int
    summary: Optional[str] = None
    verified_claims: List[CitationClaim] = Field(default_factory = list)
    failures: List[VerificationFailure] = Field(default_factory = list)
