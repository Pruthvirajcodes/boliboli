from datetime import UTC, datetime

from boliboli.coordinator import Coordinator, Search, index_first
from boliboli.models import Fact, IndexHit, Intent, Shop
from boliboli.store import Store

INTENT = Intent(text="pg", category="pg", area="Koramangala", budget=14000)


def shop(i: int) -> Shop:
    return Shop(
        id=f"s{i}", name=f"Shop {i}", phone=f"+91{i}", area="Koramangala", language="hi"
    )


def test_anchor_comes_from_another_cheaper_call() -> None:
    search = Search(INTENT)
    search.report_quote("a", 14000)
    search.report_quote("b", 13000)
    assert search.best is not None and search.best.call_id == "b"
    assert search.anchor_for("a", 14000) == search.best
    assert search.anchor_for("b", 13000) is None  # never anchor a call on its own price
    assert search.anchor_for("c", 12000) is None  # already cheaper


def test_a_repeat_request_joins_the_running_search() -> None:
    coordinator = Coordinator()
    first = coordinator.create(INTENT)
    assert coordinator.in_flight(INTENT.model_copy(update={"text": "again"})) is first
    assert (
        coordinator.in_flight(INTENT.model_copy(update={"area": "HSR Layout"})) is None
    )
    first.finished = True
    assert coordinator.in_flight(INTENT) is None


def test_index_first_answers_then_skips_indexed_and_recently_asked() -> None:
    store = Store()
    store.save_fact(
        Fact(
            shop=shop(1),
            category="pg",
            amount=13000,
            clip_url="/c",
            said="",
            said_en="",
            verified_at=datetime.now(UTC),
        )
    )
    store.record_ask("+912", "pg", "Koramangala")
    search = Search(INTENT)
    to_call = index_first(search, store, [shop(1), shop(2), shop(3)])
    assert [s.id for s in to_call] == ["s3"]
    assert [type(e) for e in search.events] == [IndexHit]
    rehearsal = index_first(
        Search(INTENT), store, [shop(1), shop(3)], recall_indexed=True
    )
    assert [s.id for s in rehearsal] == ["s1", "s3"]
