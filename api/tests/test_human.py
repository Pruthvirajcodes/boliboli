from boliboli import human


def test_a_ticket_works_only_after_a_few_seconds_on_the_page() -> None:
    ticket = human.issue(now=1000.0)
    assert not human.old_enough(ticket, now=1002.0)  # straight from a script
    assert human.old_enough(ticket, now=1005.5)
    assert not human.old_enough(ticket, now=1000.0 + human.MAX_AGE + 1)


def test_a_made_up_ticket_is_refused() -> None:
    issued, _, _ = human.issue(now=1000.0).partition(".")
    for fake in ("", "1000000", f"{issued}.", f"{issued}.{'0' * 32}", "x.y"):
        assert not human.old_enough(fake, now=2000.0)
