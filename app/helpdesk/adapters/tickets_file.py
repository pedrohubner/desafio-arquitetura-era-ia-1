"""Lê os tickets de um arquivo JSONL (um ticket por linha)."""

import json
from datetime import date, datetime

from ..ports import TicketSource
from ..schemas import Ticket


class JsonlTicketSource(TicketSource):
    def __init__(self, path: str):
        self._path = path

    def in_period(self, start: date, end: date) -> list[Ticket]:
        selected = []
        with open(self._path, encoding="utf-8") as file:
            for line in file:
                raw = json.loads(line)
                day = datetime.fromisoformat(raw["created_at"]).date()
                if start <= day <= end:
                    selected.append(Ticket(id=raw["id"], text=raw["text"]))
        return selected
