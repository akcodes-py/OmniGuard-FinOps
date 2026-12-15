from __future__ import annotations

from collections.abc import Callable

from .retriever import SimpleTFIDFRetriever
from .schemas import (
    LLMExplanationDraft,
    PolicyChunk,
    VerificationFailure,
    VerifiedExplanation,
)
from .verifier import verify_explanation

LLMCallable = Callable[
    [str, str, list[PolicyChunk], int, list[VerificationFailure]],
    LLMExplanationDraft,
]


def generate_verified_explanation(
    alert_id: str,
    alert_context: str,
    retriever: SimpleTFIDFRetriever,
    llm_fn: LLMCallable,
    max_attempts: int = 3,
) -> VerifiedExplanation:
    prior_failures: list[VerificationFailure] = []
    last_failures: list[VerificationFailure] = []

    for attempt in range(1, max_attempts + 1):
        retrieved_chunks = retriever.retrieve(alert_context, top_k = 3)
        try:
            draft = llm_fn(
                alert_id,
                alert_context,
                retrieved_chunks,
                attempt,
                prior_failures,
            )
        except Exception as error:
            last_failures = [
                VerificationFailure(
                    claim_index = 0,
                    error_code = "EMPTY_CLAIMS",
                    detail = f"LLM call failed: {error}",
                )
            ]
            prior_failures = last_failures
            continue

        if not isinstance(draft, LLMExplanationDraft):
            draft = LLMExplanationDraft.model_validate(draft)

        is_valid, failures = verify_explanation(draft, retrieved_chunks)
        if is_valid:
            return VerifiedExplanation(
                alert_id = alert_id,
                status = "VERIFIED",
                attempts = attempt,
                summary = draft.summary,
                verified_claims = draft.claims,
                failures = [],
            )
        last_failures = failures
        prior_failures = failures

    return VerifiedExplanation(
        alert_id = alert_id,
        status = "ESCALATED_TO_HUMAN",
        attempts = max_attempts,
        summary = None,
        verified_claims = [],
        failures = last_failures,
    )
