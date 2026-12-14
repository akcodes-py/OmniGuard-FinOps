from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Dict, List, Literal, Optional

from .schemas import BankFeedRow, LedgerEntry, ReconciliationMatch


def _normalize_code(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value).upper()


class BankReconciliationEngine:
    def __init__(self, ledger_entries: List[LedgerEntry]):
        self.ledger_entries = list(ledger_entries)
        self.matches: List[ReconciliationMatch] = []
        self.audit_log: List[Dict] = []

    def reconcile(
        self,
        bank_rows: List[BankFeedRow],
        fuzzy_llm_fn: Optional[Callable[[BankFeedRow, List[LedgerEntry]], Dict]] = None,
    ) -> List[ReconciliationMatch]:
        self.matches = []
        matched_rows: Dict[str, ReconciliationMatch] = {}
        used_ledger_ids: set[str] = set()
        pending_rows: List[BankFeedRow] = []

        for bank_row in bank_rows:
            exact_entry = self._find_exact_entry(bank_row, used_ledger_ids)
            if exact_entry is not None:
                used_ledger_ids.add(exact_entry.ledger_id)
                match = ReconciliationMatch(
                    bank_tx_id = bank_row.bank_tx_id,
                    matched_ledger_ids = [exact_entry.ledger_id],
                    match_type = "EXACT_DETERMINISTIC",
                    variance_amount = Decimal("0"),
                    confidence = 1.0,
                    status = "AUTO_RECONCILED",
                    reason = (
                        f"Reference {exact_entry.reference_code} found in narration and amount "
                        f"{bank_row.amount} equals expected amount {exact_entry.expected_amount}"
                    ),
                )
                matched_rows[bank_row.bank_tx_id] = match
            else:
                pending_rows.append(bank_row)

        for bank_row in pending_rows:
            available_entries = [
                entry for entry in self.ledger_entries if entry.ledger_id not in used_ledger_ids
            ]
            match = self._build_partial_match(bank_row, available_entries, fuzzy_llm_fn)
            if match.match_type == "PARTIAL_OR_FUZZY_LLM":
                used_ledger_ids.update(match.matched_ledger_ids)
            matched_rows[bank_row.bank_tx_id] = match

        self.matches = [matched_rows[row.bank_tx_id] for row in bank_rows]
        return list(self.matches)

    def resolve_human_decision(
        self, bank_tx_id: str, decision: Literal["APPROVED", "REJECTED"]
    ) -> ReconciliationMatch:
        if decision not in ("APPROVED", "REJECTED"):
            raise ValueError(f"Unsupported decision: {decision}")
        target_index = None
        for index, match in enumerate(self.matches):
            if match.bank_tx_id == bank_tx_id:
                target_index = index
                break
        if target_index is None:
            raise KeyError(f"Unknown bank_tx_id: {bank_tx_id}")
        previous = self.matches[target_index]
        if previous.status != "PENDING_HUMAN_APPROVAL":
            raise ValueError(
                f"Match {bank_tx_id} is not awaiting human approval: {previous.status}"
            )
        updated = previous.model_copy(update = {"status": decision})
        self.matches[target_index] = updated
        self.audit_log.append(
            {
                "bank_tx_id": bank_tx_id,
                "previous_status": previous.status,
                "new_status": decision,
                "decision": decision,
                "decided_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        return updated

    def _find_exact_entry(
        self, bank_row: BankFeedRow, used_ledger_ids: set[str]
    ) -> Optional[LedgerEntry]:
        narration = _normalize_code(bank_row.narration)
        for entry in self.ledger_entries:
            if entry.ledger_id in used_ledger_ids:
                continue
            reference = _normalize_code(entry.reference_code)
            if not reference:
                continue
            if reference in narration and bank_row.amount == entry.expected_amount:
                return entry
        return None

    def _build_partial_match(
        self,
        bank_row: BankFeedRow,
        available_entries: List[LedgerEntry],
        fuzzy_llm_fn: Optional[Callable[[BankFeedRow, List[LedgerEntry]], Dict]],
    ) -> ReconciliationMatch:
        if fuzzy_llm_fn is not None:
            proposal = fuzzy_llm_fn(bank_row, list(available_entries))
            return self._match_from_proposal(bank_row, available_entries, proposal)

        by_id = {entry.ledger_id: entry for entry in available_entries}
        narration = _normalize_code(bank_row.narration)
        reference_hits = [
            entry
            for entry in available_entries
            if _normalize_code(entry.reference_code) in narration
            and _normalize_code(entry.reference_code) != ""
        ]
        account_hits = [
            entry
            for entry in available_entries
            if _normalize_code(entry.account_id) in narration
            and _normalize_code(entry.account_id) != ""
        ]
        candidates = reference_hits or account_hits
        if not candidates:
            return self._unmatched(bank_row)

        best = min(
            candidates,
            key = lambda entry: abs(entry.expected_amount - bank_row.amount),
        )
        expected = best.expected_amount
        received = bank_row.amount
        variance = expected - received
        tolerance = expected * Decimal("0.20")
        if variance < Decimal("0") or variance > tolerance:
            return self._unmatched(bank_row)
        if best.ledger_id not in by_id:
            return self._unmatched(bank_row)
        if reference_hits:
            confidence = 0.85
            reason = (
                f"Normalized reference {best.reference_code} found in narration with "
                f"partial payment variance {variance} (short-pay or split transfer)"
            )
        else:
            confidence = 0.6
            reason = (
                f"Narration references account {best.account_id} with partial payment "
                f"variance {variance} (short-pay or split transfer)"
            )
        return ReconciliationMatch(
            bank_tx_id = bank_row.bank_tx_id,
            matched_ledger_ids = [best.ledger_id],
            match_type = "PARTIAL_OR_FUZZY_LLM",
            variance_amount = variance,
            confidence = confidence,
            status = "PENDING_HUMAN_APPROVAL",
            reason = reason,
        )

    def _match_from_proposal(
        self,
        bank_row: BankFeedRow,
        available_entries: List[LedgerEntry],
        proposal: Dict,
    ) -> ReconciliationMatch:
        by_id = {entry.ledger_id: entry for entry in available_entries}
        raw_ids = proposal.get("matched_ledger_ids") or []
        matched_ids = [entry_id for entry_id in raw_ids if entry_id in by_id]
        if not matched_ids:
            return self._unmatched(bank_row)
        expected = sum(
            (by_id[entry_id].expected_amount for entry_id in matched_ids),
            Decimal("0"),
        )
        variance = expected - bank_row.amount
        reason = str(proposal.get("reason") or "Fuzzy proposal accepted")
        return ReconciliationMatch(
            bank_tx_id = bank_row.bank_tx_id,
            matched_ledger_ids = matched_ids,
            match_type = "PARTIAL_OR_FUZZY_LLM",
            variance_amount = variance,
            confidence = 0.7,
            status = "PENDING_HUMAN_APPROVAL",
            reason = reason,
        )

    def _unmatched(self, bank_row: BankFeedRow) -> ReconciliationMatch:
        return ReconciliationMatch(
            bank_tx_id = bank_row.bank_tx_id,
            matched_ledger_ids = [],
            match_type = "UNMATCHED",
            variance_amount = bank_row.amount,
            confidence = 0.0,
            status = "PENDING_HUMAN_APPROVAL",
            reason = "No ledger entry matched narration, account, reference or amount tolerance",
        )
