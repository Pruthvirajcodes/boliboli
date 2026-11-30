"""What earlier calls found out, kept so the next person doesn't need a call.

One SQLite file in WAL mode. A single process does all the writing, so there is no
database server to run. Two things live here: the result of every call (reused for up
to 7 days for the same thing in the same city), and the shops Google Maps returned
for a query (reused for a day, to save lookups).
"""

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .models import Brief, CachedResult, CallRecord, CallSummary, Shop
from .places import canonical_city

MAX_REUSE_HOURS = 168  # an answer is never reused after 7 days
ASK_COOLDOWN = timedelta(hours=24)
# Outcomes worth showing again; a missed call says nothing about the shop
REUSABLE = ("answered", "not_available")


def item_key(item: str) -> str:
    """ "Dolo 650 tablets" and "dolo-650 tablet" are the same thing."""
    words = re.sub(r"[^\w\s]", " ", item.lower()).split()
    return " ".join(
        sorted({w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words})
    )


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
            create table if not exists results (
              item text, city text, area text, shop_id text, phone text,
              outcome text, verified_at text, payload text
            );
            create table if not exists places (
              key text primary key, fetched_at text, payload text
            );
            """
        )

    def reset(self) -> None:
        self.db.executescript("delete from results; delete from places;")

    # ---- call results

    def save_result(
        self, brief: Brief, record: CallRecord, at: datetime | None = None
    ) -> None:
        if record.summary is None:
            return
        if record.shop.source == "test":
            # A test number is someone standing in for a shop: what they said is a
            # rehearsal, never a real shop's answer to keep or show to anyone else.
            return
        payload = {
            "shop": record.shop.model_dump(),
            "summary": record.summary.model_dump(),
            "recording_url": record.recording_url,
        }
        self.db.execute(
            "insert into results values (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                item_key(brief.item),
                canonical_city(brief.city),
                brief.area.strip().lower(),
                record.shop.id,
                record.shop.phone,
                record.summary.outcome,
                (at or datetime.now(UTC)).isoformat(),
                json.dumps(payload),
            ),
        )
        self.db.commit()

    def fresh_results(self, brief: Brief) -> list[CachedResult]:
        """Earlier answers for the same thing in the same city, newest per shop."""
        hours = max(0, min(brief.reuse_hours, MAX_REUSE_HOURS))
        since = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
        rows = self.db.execute(
            """select shop_id, area, outcome, verified_at, payload from results
               where item = ? and city = ? and verified_at >= ?
               order by verified_at desc""",
            (item_key(brief.item), canonical_city(brief.city), since),
        ).fetchall()
        area = brief.area.strip().lower()
        seen: set[str] = set()
        out: list[CachedResult] = []
        for shop_id, row_area, outcome, verified_at, payload in rows:
            if area and row_area and area != row_area:
                continue  # the same thing, but in another neighbourhood
            if shop_id in seen:
                continue
            seen.add(shop_id)  # only a shop's latest call counts
            if outcome not in REUSABLE:
                continue
            data = json.loads(payload)
            if data["shop"].get("source") != "maps":
                continue  # rows from before test calls stopped being saved
            out.append(
                CachedResult(
                    turn=0,
                    id=f"cached-{shop_id}",
                    shop=Shop.model_validate(data["shop"]),
                    summary=CallSummary.model_validate(data["summary"]),
                    verified_at=datetime.fromisoformat(verified_at),
                    recording_url=data.get("recording_url"),
                )
            )
        return out

    def asked_recently(self, phone: str, item: str) -> bool:
        """This number was phoned about this thing within the cooldown."""
        since = (datetime.now(UTC) - self.ask_cooldown).isoformat()
        row = self.db.execute(
            "select 1 from results where phone = ? and item = ? and verified_at >= ?",
            (phone, item_key(item), since),
        ).fetchone()
        return row is not None

    def recent_items(self, limit: int = 20) -> list[str]:
        """Things asked about lately, so the same request gets the same name."""
        rows = self.db.execute(
            "select item, max(verified_at) m from results group by item order by m desc limit ?",
            (limit,),
        ).fetchall()
        return [item for item, _ in rows]

    # ---- shops found on the map

    def cached_places(
        self, key: str, max_age: timedelta
    ) -> list[dict[str, Any]] | None:
        row = self.db.execute(
            "select fetched_at, payload from places where key = ?", (key,)
        ).fetchone()
        if row is None or datetime.fromisoformat(row[0]) < datetime.now(UTC) - max_age:
            return None
        return json.loads(row[1])

    def save_places(self, key: str, places: list[dict[str, Any]]) -> None:
        self.db.execute(
            "insert or replace into places values (?, ?, ?)",
            (key, datetime.now(UTC).isoformat(), json.dumps(places)),
        )
        self.db.commit()
