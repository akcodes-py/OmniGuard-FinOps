from __future__ import annotations

import re
from typing import Dict, List

from .schemas import PolicyChunk

POLICY_DOCUMENTS: Dict[str, Dict[str, str]] = {
    "DOC_RBI_CTR_01": {
        "title": "RBI Cash Transaction Reporting",
        "text": (
            "Cash transactions of INR 1,000,000 or more in a single day must be reported "
            "to the regulator within 24 hours of settlement. The reporting officer must "
            "retain a signed acknowledgement for every cash transaction report submitted."
        ),
    },
    "DOC_FIU_STRUCT_02": {
        "title": "FIU Structuring Detection",
        "text": (
            "Structuring exists when deposits below INR 50,000 are repeated to avoid the "
            "reporting threshold. A rolling 72 hour window is used to aggregate related "
            "deposits per account before an alert is raised."
        ),
    },
    "DOC_B2B_KYB_03": {
        "title": "B2B Vendor Know Your Business",
        "text": (
            "Vendor payments above INR 200,000 require a completed know your business review. "
            "Name matching must reach 85 percent similarity before a vendor ledger account "
            "is activated for disbursements."
        ),
    },
    "DOC_AUDIT_RETENTION_04": {
        "title": "Audit Log Retention",
        "text": (
            "Every reconciliation decision must be written to the audit log within 5 minutes "
            "and retained for 5 years. Escalations to a human reviewer carry a 24 hour "
            "resolution service level."
        ),
    },
}


def normalize_text(text: str) -> str:
    lowered = text.lower()
    replaced = re.sub(r"[^a-z0-9]+", " ", lowered)
    return re.sub(r"\s+", " ", replaced).strip()


def chunk_document(
    doc_id: str,
    title: str,
    text: str,
    max_chars: int = 400,
) -> List[PolicyChunk]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if not paragraphs:
        paragraphs = [text.strip()]
    chunks: List[PolicyChunk] = []
    buffer = ""
    for paragraph in paragraphs:
        candidate = f"{buffer} {paragraph}".strip() if buffer else paragraph
        if len(candidate) > max_chars and buffer:
            chunks.append(buffer)
            buffer = paragraph
        else:
            buffer = candidate
    if buffer:
        chunks.append(buffer)
    return [
        PolicyChunk(
            doc_id = doc_id,
            chunk_id = f"{doc_id}-C{index:02d}",
            title = title,
            text = chunk_text,
        )
        for index, chunk_text in enumerate(chunks, start = 1)
    ]


def load_default_chunks() -> List[PolicyChunk]:
    chunks: List[PolicyChunk] = []
    for doc_id, document in POLICY_DOCUMENTS.items():
        chunks.extend(
            chunk_document(doc_id, document["title"], document["text"])
        )
    return chunks
