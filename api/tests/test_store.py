from datetime import UTC, datetime, timedelta

from boliboli.models import Category, Fact, Shop
from boliboli.store import Store

SHOP = Shop(
    id="s1", name="Comfort Stay PG", phone="+911", area="Koramangala", language="hi"
)


def fact(amount: int, age: timedelta, category: Category = "pg") -> Fact:
    return Fact(
        shop=SHOP,
        category=category,
        amount=amount,
        clip_url="/clips/x.m4a",
        said="",
        said_en="",
        verified_at=datetime.now(UTC) - age,
    )


def test_fresh_window_depends_on_category() -> None:
    store = Store()
    store.save_fact(fact(13000, timedelta(days=2)))
    store.save_fact(fact(40, timedelta(hours=2), category="medicine"))
    assert [f.amount for f in store.fresh_facts("pg", "Koramangala", None)] == [13000]
    assert store.fresh_facts("medicine", "Koramangala", None) == []  # 60-minute window


def test_latest_price_per_shop_wins_and_budget_applies_to_it() -> None:
    store = Store()
    store.save_fact(fact(12000, timedelta(days=3)))
    store.save_fact(fact(15000, timedelta(days=1)))  # the shop raised its price
    assert [f.amount for f in store.fresh_facts("pg", "Koramangala", None)] == [15000]
    assert store.fresh_facts("pg", "Koramangala", 14000) == []  # never the stale 12,000


def test_ask_cooldown() -> None:
    store = Store()
    store.record_ask("+911", "pg", "Koramangala")
    assert store.asked_recently("+911", "pg", "Koramangala")
    assert not store.asked_recently("+911", "medicine", "Koramangala")
    assert not Store(ask_cooldown=timedelta(0)).asked_recently(
        "+911", "pg", "Koramangala"
    )


def test_reset_clears_everything() -> None:
    store = Store()
    store.save_fact(fact(13000, timedelta(days=1)))
    store.record_ask("+911", "pg", "Koramangala")
    store.reset()
    assert store.fresh_facts("pg", "Koramangala", None) == []
    assert not store.asked_recently("+911", "pg", "Koramangala")
