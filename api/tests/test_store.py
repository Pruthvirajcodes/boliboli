import json
from datetime import UTC, datetime, timedelta

from boliboli.models import Brief, CallRecord, CallSummary, Shop
from boliboli.store import Store, item_key


def brief(item: str = "dolo 650 tablet", **extra: object) -> Brief:
    base = {
        "title": item,
        "item": item,
        "call": "pharmacy",
        "area": "Indiranagar",
        "city": "Bengaluru",
        "goal": "price",
    }
    return Brief.model_validate({**base, **extra})


def record(
    i: int, outcome: str = "answered", headline: str = "₹30", source: str = "maps"
) -> CallRecord:
    shop = Shop.model_validate(
        {
            "id": f"s{i}",
            "name": f"Shop {i}",
            "phone": f"+9198000000{i:02}",
            "area": "x",
            "language": "kn",
            "source": source,
        }
    )
    summary = CallSummary.model_validate({"outcome": outcome, "headline": headline})
    return CallRecord(call_id=f"c{i}", shop=shop, turn=1, round=1, summary=summary)


def test_the_same_thing_is_one_key_however_it_is_written() -> None:
    assert item_key("Dolo 650 tablets") == item_key("dolo-650 tablet")
    assert item_key("single room pg") != item_key("dolo 650")


def test_an_answer_is_reused_for_the_same_item_and_city_only() -> None:
    store = Store()
    store.save_result(brief(), record(1))
    assert [c.shop.id for c in store.fresh_results(brief(city="bangalore"))] == ["s1"]
    assert store.fresh_results(brief(item="warfarin 5 mg")) == []  # another request
    assert store.fresh_results(brief(city="Mumbai")) == []
    assert store.fresh_results(brief(area="Whitefield")) == []  # another neighbourhood
    assert len(store.fresh_results(brief(area=""))) == 1  # no area named: the city's


def test_only_a_shops_latest_useful_answer_is_reused() -> None:
    store = Store()
    old = datetime.now(UTC) - timedelta(days=2)
    store.save_result(brief(), record(1, headline="₹32"), at=old)
    store.save_result(brief(), record(1, headline="₹30"))
    store.save_result(brief(), record(2, "no_answer", "No answer"))
    store.save_result(brief(), record(3, "not_available", "Out of stock"))
    got = {c.id: c.summary.headline for c in store.fresh_results(brief())}
    assert got == {"cached-s1": "₹30", "cached-s3": "Out of stock"}


def test_answers_go_stale_after_the_briefs_window_and_never_last_past_7_days() -> None:
    store = Store()
    store.save_result(brief(), record(1), at=datetime.now(UTC) - timedelta(hours=30))
    store.save_result(brief(), record(2), at=datetime.now(UTC) - timedelta(days=8))
    assert store.fresh_results(brief(reuse_hours=24)) == []
    assert [c.shop.id for c in store.fresh_results(brief(reuse_hours=9999))] == ["s1"]
    assert (datetime.now(UTC) - store.fresh_results(brief())[0].verified_at).days == 1


def test_a_number_asked_recently_is_remembered_and_items_are_listed() -> None:
    store = Store(ask_cooldown=timedelta(hours=24))
    store.save_result(brief(), record(1, "refused", "Hung up"))
    assert store.asked_recently("+919800000001", "Dolo 650 tablets")
    assert not store.asked_recently("+919800000001", "warfarin")
    assert not Store(ask_cooldown=timedelta(0)).asked_recently("+919800000001", "x")
    assert store.recent_items() == [item_key("dolo 650 tablet")]
    store.save_result(
        brief(), CallRecord(call_id="c9", shop=record(9).shop, turn=1, round=1)
    )
    assert len(store.recent_items()) == 1  # a call with no summary saves nothing


def test_places_are_cached_per_query_for_a_while() -> None:
    store = Store()
    assert store.cached_places("pharmacy|indiranagar", timedelta(days=1)) is None
    store.save_places("pharmacy|indiranagar", [{"title": "Apollo"}])
    assert store.cached_places("pharmacy|indiranagar", timedelta(days=1)) == [
        {"title": "Apollo"}
    ]
    assert store.cached_places("pharmacy|indiranagar", timedelta(0)) is None
    store.reset()
    assert store.cached_places("pharmacy|indiranagar", timedelta(days=1)) is None


def test_what_a_test_number_said_is_never_saved_or_reused() -> None:
    store = Store()
    store.save_result(brief(), record(1, source="test"))
    assert store.fresh_results(brief()) == []
    assert store.recent_items() == []
    assert not store.asked_recently("+919800000001", "dolo 650 tablet")

    # A row saved before this rule existed is still never shown
    payload = {
        "shop": record(2, source="test").shop.model_dump(),
        "summary": {"outcome": "answered", "headline": "₹1"},
        "recording_url": None,
    }
    store.db.execute(
        "insert into results values (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            item_key("dolo 650 tablet"),
            "Bengaluru",
            "indiranagar",
            "s2",
            "+919800000002",
            "answered",
            datetime.now(UTC).isoformat(),
            json.dumps(payload),
        ),
    )
    assert store.fresh_results(brief()) == []
    store.save_result(brief(), record(3))
    assert [c.shop.id for c in store.fresh_results(brief())] == ["s3"]
