from boliboli.settings import Settings

KEYS = {
    "sarvam_api_key": "k",
    "plivo_auth_id": "id",
    "plivo_auth_token": "t",
    "plivo_from_number": "+9180",
    "public_url": "https://boli.example",
}


def settings(**values: object) -> Settings:
    """Settings built by hand, so no .env on this machine leaks into the test."""
    return Settings(_env_file=None).model_copy(update={**KEYS, **values})


def test_with_no_keys_the_app_is_not_ready_and_says_what_is_missing() -> None:
    bare = Settings(_env_file=None)
    assert not bare.ready
    assert bare.missing_keys() == [
        "SARVAM_API_KEY",
        "PLIVO_AUTH_ID",
        "PLIVO_AUTH_TOKEN",
        "PLIVO_FROM_NUMBER",
        "PUBLIC_URL",
        "TEST_SHOPS",
    ]
    assert not bare.dial_real_shops  # real shops are never dialled by default


def test_it_needs_someone_to_phone() -> None:
    assert settings().missing_keys() == ["TEST_SHOPS"] and not settings().ready
    ready = settings(test_shops="+919800000001:hi:Shop")
    assert ready.missing_keys() == [] and ready.ready


def test_dialling_real_shops_needs_a_way_to_find_them() -> None:
    assert settings(dial_real_shops=True).missing_keys() == ["APIFY_TOKEN"]
    assert settings(dial_real_shops=True, apify_token="a").ready
