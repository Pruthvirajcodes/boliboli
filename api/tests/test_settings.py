from boliboli.settings import Settings

LIVE = {
    "mode": "live",
    "sarvam_api_key": "k",
    "plivo_auth_id": "id",
    "plivo_auth_token": "t",
    "plivo_from_number": "+9180",
    "public_url": "https://boli.example",
}


def settings(**values: object) -> Settings:
    """Live settings built by hand, so no .env on this machine leaks into the test."""
    return Settings(_env_file=None).model_copy(update={**LIVE, **values})


def test_with_no_keys_everything_is_simulated() -> None:
    bare = Settings(_env_file=None)
    assert bare.mode == "sim" and bare.simulated
    assert not bare.dial_real_shops  # real shops are never dialled by default


def test_live_mode_needs_someone_to_phone() -> None:
    assert settings().missing_live_keys() == ["TEST_SHOPS"]
    assert settings().simulated  # so it falls back to scripted calls
    ready = settings(test_shops="+919800000001:hi:Shop")
    assert ready.missing_live_keys() == [] and not ready.simulated


def test_dialling_real_shops_needs_a_way_to_find_them() -> None:
    assert settings(dial_real_shops=True).missing_live_keys() == ["APIFY_TOKEN"]
    assert settings(dial_real_shops=True, apify_token="a").missing_live_keys() == []
