"""The public index: every fact a vendor said, with its clip, plus who we asked when.

One SQLite file in WAL mode. A single process (the coordinator) does all the
writing, so there is no database server to run.
"""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .models import Category, Fact

FRESH_FOR: dict[Category, timedelta] = {
    "pg": timedelta(days=7),
    "medicine": timedelta(minutes=60),
    "lab": timedelta(minutes=60),
    "other": timedelta(days=1),
}
ASK_COOLDOWN = timedelta(hours=24)


class Store:
    def __init__(
        self, path: Path | str = ":memory:", ask_cooldown: timedelta = ASK_COOLDOWN
    ) -> None:
        self.ask_cooldown = ask_cooldown
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(
            """
            pragma journal_mode = wal;
            pragma synchronous = normal;
            pragma busy_timeout = 5000;
            create table if not exists facts (
              shop_id text, category text, area text, amount int,
              verified_at text, payload text
            );
            create table if not exists asks (
              phone text, category text, area text, asked_at text
            );
            """
        )

    def reset(self) -> None:
        self.db.executescript("delete from facts; delete from asks;")

    def save_fact(self, fact: Fact) -> None:
        self.db.execute(
            "insert into facts values (?, ?, ?, ?, ?, ?)",
            (
                fact.shop.id,
                fact.category,
                fact.shop.area,
                fact.amount,
                fact.verified_at.isoformat(),
                fact.model_dump_json(),
            ),
        )
        self.db.commit()

    def fresh_facts(
        self, category: Category, area: str, budget: int | None
    ) -> list[Fact]:
        since = (datetime.now(UTC) - FRESH_FOR[category]).isoformat()
        rows = self.db.execute(
            """select payload from facts
               where category = ? and area = ? and verified_at >= ?
               order by verified_at desc""",
            (category, area, since),
        ).fetchall()
        latest: dict[str, Fact] = {}
        for (payload,) in rows:
            fact = Fact.model_validate_json(payload)
            latest.setdefault(fact.shop.id, fact)
        # Budget applies to each shop's latest price, never to an older, cheaper one.
        return [f for f in latest.values() if budget is None or f.amount <= budget]

    def record_ask(self, phone: str, category: Category, area: str) -> None:
        self.db.execute(
            "insert into asks values (?, ?, ?, ?)",
            (phone, category, area, datetime.now(UTC).isoformat()),
        )
        self.db.commit()

    def asked_recently(self, phone: str, category: Category, area: str) -> bool:
        since = (datetime.now(UTC) - self.ask_cooldown).isoformat()
        row = self.db.execute(
            "select 1 from asks where phone = ? and category = ? and area = ? and asked_at >= ?",
            (phone, category, area, since),
        ).fetchone()
        return row is not None
