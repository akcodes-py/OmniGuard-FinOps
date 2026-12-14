from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import List, Tuple

from .corpus import normalize_text
from .schemas import (
    LLMExplanationDraft,
    PolicyChunk,
    VerificationFailure,
)

NUMBER_PATTERN = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?")


def verify_explanation(
    draft: LLMExplanationDraft,
    retrieved_chunks: List[PolicyChunk],
) -> Tuple[bool, List[VerificationFailure]]:
    failures: List[VerificationFailure] = []
    if not draft.claims:
        failures.append(
            VerificationFailure(
                claim_index = 0,
                error_code = "EMPTY_CLAIMS",
                detail = "Explanation contains no citation claims",
            )
        )
        return False, failures

    chunk_by_key = {
        (chunk.doc_id, chunk.chunk_id): chunk for chunk in retrieved_chunks
    }

    for index, claim in enumerate(draft.claims):
        chunk = chunk_by_key.get((claim.doc_id, claim.chunk_id))
        if chunk is None:
            failures.append(
                VerificationFailure(
                    claim_index = index,
                    error_code = "INVALID_CHUNK_ID",
                    detail = (
                        f"Chunk {claim.doc_id}/{claim.chunk_id} was not retrieved "
                        "for this alert context"
                    ),
                )
            )
            continue

        normalized_quote = normalize_text(claim.exact_quote)
        normalized_chunk = normalize_text(chunk.text)
        if not normalized_quote or normalized_quote not in normalized_chunk:
            failures.append(
                VerificationFailure(
                    claim_index = index,
                    error_code = "QUOTE_NOT_FOUND",
                    detail = (
                        f"Exact quote not found in chunk {claim.doc_id}/{claim.chunk_id}"
                    ),
                )
            )
            continue

        if claim.extracted_threshold is not None:
            quote_numbers = _extract_numbers(claim.exact_quote)
            if claim.extracted_threshold not in quote_numbers:
                failures.append(
                    VerificationFailure(
                        claim_index = index,
                        error_code = "THRESHOLD_MISMATCH",
                        detail = (
                            f"Extracted threshold {claim.extracted_threshold} does not "
                            f"match numbers in quote: {_format_numbers(quote_numbers)}"
                        ),
                    )
                )

    return len(failures) == 0, failures


def _extract_numbers(text: str) -> List[Decimal]:
    numbers: List[Decimal] = []
    for raw in NUMBER_PATTERN.findall(text):
        try:
            numbers.append(Decimal(raw.replace(",", "")))
        except InvalidOperation:
            continue
    return numbers


def _format_numbers(numbers: List[Decimal]) -> str:
    ordered = sorted(set(numbers))
    return "[" + ", ".join(str(number) for number in ordered) + "]"
