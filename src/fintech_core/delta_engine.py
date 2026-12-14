from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List

from .schemas import DeltaAlert, TransactionEvent


class RollingWindowDeltaEngine:
    def __init__(
        self,
        threshold: Decimal = Decimal("200000"),
        window_hours: int = 72,
    ):
        self.threshold = Decimal(threshold)
        self.window_hours = window_hours
        self._seen_keys: set[str] = set()
        self._events_by_account: Dict[str, List[TransactionEvent]] = {}
        self._alerts: List[DeltaAlert] = []

    @property
    def alerts(self) -> List[DeltaAlert]:
        return list(self._alerts)

    def events_for_account(self, account_id: str) -> List[TransactionEvent]:
        return list(self._events_by_account.get(account_id, []))

    def all_events(self) -> List[TransactionEvent]:
        events: List[TransactionEvent] = []
        for account_events in self._events_by_account.values():
            events.extend(account_events)
        return events

    def ingest_event(self, event: TransactionEvent) -> Dict:
        if event.idempotency_key in self._seen_keys:
            return {
                "accepted": False,
                "reason": "DUPLICATE_IDEMPOTENCY_KEY",
                "alert": None,
            }

        self._seen_keys.add(event.idempotency_key)
        window_start = event.event_timestamp - timedelta(hours = self.window_hours)
        previous_window_total = self._window_total(
            event.account_id, window_start, event.event_timestamp
        )

        self._events_by_account.setdefault(event.account_id, []).append(event)
        new_window_total = self._window_total(
            event.account_id, window_start, event.event_timestamp
        )

        is_late_arrival = (
            event.received_timestamp - event.event_timestamp
        ) > timedelta(hours = 1)

        if (
            previous_window_total <= self.threshold
            and new_window_total > self.threshold
        ):
            alert = DeltaAlert(
                delta_id = str(uuid.uuid4()),
                account_id = event.account_id,
                previous_window_total = previous_window_total,
                new_window_total = new_window_total,
                threshold = self.threshold,
                triggering_event_key = event.idempotency_key,
                is_late_arrival = is_late_arrival,
                created_at = datetime.now(timezone.utc),
            )
            self._alerts.append(alert)
            return {
                "accepted": True,
                "reason": "DELTA_ALERT_EMITTED",
                "alert": alert,
            }

        return {
            "accepted": True,
            "reason": "RECORDED_BELOW_THRESHOLD",
            "alert": None,
        }

    def _window_total(
        self, account_id: str, window_start: datetime, window_end: datetime
    ) -> Decimal:
        total = Decimal("0")
        for event in self._events_by_account.get(account_id, []):
            if window_start <= event.event_timestamp <= window_end:
                total += event.amount
        return total
