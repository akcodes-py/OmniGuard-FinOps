from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List

from .schemas import BankFeedRow, LedgerEntry, TransactionEvent

BASE_TIME = datetime(2026, 1, 5, 9, 0, tzinfo = timezone.utc)


def get_seed_ledger() -> List[LedgerEntry]:
    return [
        LedgerEntry(
            ledger_id = "LED-1001",
            account_id = "ACC-501",
            expected_amount = Decimal("125000.00"),
            reference_code = "INV-1001",
            created_at = BASE_TIME - timedelta(days = 2),
        ),
        LedgerEntry(
            ledger_id = "LED-1002",
            account_id = "ACC-502",
            expected_amount = Decimal("100000.00"),
            reference_code = "INV-1002",
            created_at = BASE_TIME - timedelta(days = 1),
        ),
    ]


def get_seed_bank_feed() -> List[BankFeedRow]:
    return [
        BankFeedRow(
            bank_tx_id = "BNK-NEFT-9001",
            narration = "NEFT/ACME/INV-1001 SETTLEMENT",
            amount = Decimal("125000.00"),
            rail = "NEFT",
            settled_at = BASE_TIME,
        ),
        BankFeedRow(
            bank_tx_id = "BNK-NEFT-9002",
            narration = "NEFT/ACME/INV1002 LESS TDS",
            amount = Decimal("90000.00"),
            rail = "NEFT",
            settled_at = BASE_TIME + timedelta(hours = 2),
        ),
        BankFeedRow(
            bank_tx_id = "BNK-IMPS-9003",
            narration = "IMPS/UNKNOWN/44500",
            amount = Decimal("44500.00"),
            rail = "IMPS",
            settled_at = BASE_TIME + timedelta(hours = 4),
        ),
    ]


def get_seed_events() -> List[TransactionEvent]:
    return [
        TransactionEvent(
            idempotency_key = "EVT-904-001",
            account_id = "ACC-904",
            amount = Decimal("80000.00"),
            event_timestamp = BASE_TIME,
            received_timestamp = BASE_TIME + timedelta(minutes = 5),
        ),
        TransactionEvent(
            idempotency_key = "EVT-904-002",
            account_id = "ACC-904",
            amount = Decimal("80000.00"),
            event_timestamp = BASE_TIME + timedelta(hours = 8),
            received_timestamp = BASE_TIME + timedelta(hours = 8, minutes = 5),
        ),
        TransactionEvent(
            idempotency_key = "EVT-904-003",
            account_id = "ACC-904",
            amount = Decimal("50000.00"),
            event_timestamp = BASE_TIME + timedelta(hours = 20),
            received_timestamp = BASE_TIME + timedelta(hours = 28),
        ),
    ]
