from __future__ import annotations

import json
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .corpus import load_default_chunks
from .delta_engine import RollingWindowDeltaEngine
from .rag_pipeline import LLMCallable, generate_verified_explanation
from .reconciliation import BankReconciliationEngine
from .retriever import SimpleTFIDFRetriever
from .schemas import (
    CitationClaim,
    LLMExplanationDraft,
    PolicyChunk,
    TransactionEvent,
    VerificationFailure,
)
from .seed_data import get_seed_bank_feed, get_seed_events, get_seed_ledger

NUMBER_FINDER = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?")

app = FastAPI(title = "OmniGuard-Finops", version = "2.0.0")

ledger_entries = get_seed_ledger()
reconciliation_engine = BankReconciliationEngine(ledger_entries)
reconciliation_engine.reconcile(get_seed_bank_feed())

delta_engine = RollingWindowDeltaEngine()
for seed_event in get_seed_events():
    delta_engine.ingest_event(seed_event)

policy_chunks = load_default_chunks()
policy_retriever = SimpleTFIDFRetriever(policy_chunks)


class DecisionRequest(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]


class RagVerifyRequest(BaseModel):
    alert_id: str
    alert_context: str
    simulate_mode: Literal["VALID", "RETRY_FIX", "HALLUCINATE_FAIL"] = "VALID"


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/reconciliation")
def get_reconciliation() -> dict:
    matches = reconciliation_engine.matches
    total_expected = sum(
        (entry.expected_amount for entry in ledger_entries), Decimal("0")
    )
    pending = [match for match in matches if match.status == "PENDING_HUMAN_APPROVAL"]
    auto = [match for match in matches if match.status == "AUTO_RECONCILED"]
    approved = [match for match in matches if match.status == "APPROVED"]
    rejected = [match for match in matches if match.status == "REJECTED"]
    return {
        "matches": [match.model_dump(mode = "json") for match in matches],
        "bank_rows": [
            row.model_dump(mode = "json") for row in get_seed_bank_feed()
        ],
        "ledger_summary": {
            "ledger_count": len(ledger_entries),
            "total_expected": str(total_expected),
            "match_count": len(matches),
            "auto_reconciled_count": len(auto),
            "pending_human_count": len(pending),
            "approved_count": len(approved),
            "rejected_count": len(rejected),
        },
        "audit_log": list(reconciliation_engine.audit_log),
    }


@app.post("/api/reconciliation/{bank_tx_id}/decision")
def post_reconciliation_decision(bank_tx_id: str, payload: DecisionRequest) -> dict:
    try:
        updated = reconciliation_engine.resolve_human_decision(
            bank_tx_id, payload.decision
        )
    except KeyError as error:
        raise HTTPException(status_code = 404, detail = str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code = 409, detail = str(error)) from error
    return {"match": updated.model_dump(mode = "json")}


@app.get("/api/delta/state")
def get_delta_state() -> dict:
    events = sorted(
        delta_engine.all_events(), key = lambda event: event.event_timestamp
    )
    return {
        "threshold": str(delta_engine.threshold),
        "window_hours": delta_engine.window_hours,
        "events": [event.model_dump(mode = "json") for event in events],
        "alerts": [alert.model_dump(mode = "json") for alert in delta_engine.alerts],
    }


@app.post("/api/delta/ingest")
def post_delta_ingest(event: TransactionEvent) -> dict:
    result = delta_engine.ingest_event(event)
    alert = result.get("alert")
    return {
        "accepted": result["accepted"],
        "reason": result["reason"],
        "alert": alert.model_dump(mode = "json") if alert is not None else None,
    }


@app.post("/api/rag/verify")
def post_rag_verify(payload: RagVerifyRequest) -> dict:
    llm_callable = _select_llm(payload.simulate_mode)
    verified = generate_verified_explanation(
        payload.alert_id,
        payload.alert_context,
        policy_retriever,
        llm_callable,
        max_attempts = 3,
    )
    return {
        "result": verified.model_dump(mode = "json"),
        "mode": payload.simulate_mode,
        "retrieval": {
            "chunks": [chunk.model_dump() for chunk in policy_chunks],
        },
    }


def _select_llm(mode: str) -> LLMCallable:
    if os.environ.get("GROQ_API_KEY"):
        return _build_groq_llm()
    return _build_simulation_llm(mode)


def _build_simulation_llm(mode: str) -> LLMCallable:
    def simulate(
        alert_id: str,
        alert_context: str,
        chunks: list[PolicyChunk],
        attempt: int,
        prior_failures: list[VerificationFailure],
    ) -> LLMExplanationDraft:
        chunk = _pick_numbered_chunk(chunks)
        quote = _pick_numbered_sentence(chunk.text)
        numbers = _extract_decimal_tokens(quote)
        threshold = numbers[0] if numbers else Decimal("0")
        if mode == "RETRY_FIX" and attempt == 1:
            quote = quote.replace("must", "should", 1)
            if quote == _pick_numbered_sentence(chunk.text):
                quote = f"{quote} in general terms"
        if mode == "HALLUCINATE_FAIL":
            threshold = Decimal("9999999")
        claim = CitationClaim(
            claim_text = f"Policy basis for review of {alert_id}",
            doc_id = chunk.doc_id,
            chunk_id = chunk.chunk_id,
            exact_quote = quote,
            extracted_threshold = threshold,
        )
        summary = (
            f"Alert {alert_id} requires human review. Context: {alert_context[:140]}"
        )
        return LLMExplanationDraft(
            alert_id = alert_id,
            summary = summary,
            claims = [claim],
        )

    return simulate


def _build_groq_llm() -> LLMCallable:
    def call_groq(
        alert_id: str,
        alert_context: str,
        chunks: list[PolicyChunk],
        attempt: int,
        prior_failures: list[VerificationFailure],
    ) -> LLMExplanationDraft:
        api_key = os.environ["GROQ_API_KEY"]
        chunk_text = "\n\n".join(
            f"doc_id={chunk.doc_id} chunk_id={chunk.chunk_id}\ntext={chunk.text}"
            for chunk in chunks
        )
        failure_text = json.dumps(
            [failure.model_dump() for failure in prior_failures]
        )
        system_prompt = (
            "You are a compliance explanation generator. Use only the provided chunks. "
            "Return strict JSON with keys alert_id, summary, claims. Each claim must have "
            "claim_text, doc_id, chunk_id, exact_quote, extracted_threshold. exact_quote "
            "must be copied exactly from the chunk text and must contain the threshold number."
        )
        user_prompt = (
            f"alert_id={alert_id}\ncontext={alert_context}\nchunks:\n{chunk_text}\n"
            f"prior_failures={failure_text}"
        )
        response = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json = {
                "model": os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant"),
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout = 45.0,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return LLMExplanationDraft.model_validate(json.loads(content))

    return call_groq


def _pick_numbered_chunk(chunks: list[PolicyChunk]) -> PolicyChunk:
    if not chunks:
        raise ValueError("No policy chunks retrieved")
    for chunk in chunks:
        if NUMBER_FINDER.search(chunk.text):
            return chunk
    return chunks[0]


def _pick_numbered_sentence(text: str) -> str:
    sentences = [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+", text)
        if part.strip()
    ]
    for sentence in sentences:
        if NUMBER_FINDER.search(sentence):
            return sentence
    return sentences[0] if sentences else text.strip()


def _extract_decimal_tokens(text: str) -> list[Decimal]:
    values: list[Decimal] = []
    for raw in NUMBER_FINDER.findall(text):
        try:
            values.append(Decimal(raw.replace(",", "")))
        except InvalidOperation:
            continue
    return values


UI_DIRECTORY = Path(__file__).resolve().parents[1] / "fintech_ui"
app.mount(
    "/",
    StaticFiles(directory = str(UI_DIRECTORY), html = True),
    name = "fintech_ui",
)
