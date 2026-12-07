from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every key is optional: with none set the app still starts and shows its home
    screen, and refuses requests with a clear "API keys not set"."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Call results and recordings. Docker mounts a volume here.
    data_dir: Path = Path("data")
    sarvam_api_key: str = ""
    plivo_auth_id: str = ""
    plivo_auth_token: str = ""
    plivo_from_number: str = ""
    public_url: str = ""
    # Finds shops on Google Maps (Apify). Without it, only TEST_SHOPS are known.
    apify_token: str = ""
    # The safety switch. False: shops are still looked up, but only TEST_SHOPS are phoned.
    # True: it phones the numbers it found.
    dial_real_shops: bool = False
    # Lets each visitor switch a new chat to real calls (after a few seconds on the page).
    # Test calls stay the default. Needs APIFY_TOKEN to find shops.
    allow_real_calls: bool = False
    # Consenting test numbers to phone: "+91…:hi:Comfort Stay PG:pg,+91…:kn:Sri Lakshmi PG"
    # (an optional :category limits a number to requests of that kind)
    test_shops: str = ""
    # Shops phoned at once; the master agent reads the answers between rounds
    calls_per_round: int = 3
    # Requests being worked on at once, across all visitors. Each one holds a few
    # phone lines, so this is what keeps the phone bill bounded.
    max_running_turns: int = 2
    # Skip a number asked the same question within this many hours (0 while testing)
    ask_cooldown_hours: float = 24

    def missing_keys(self) -> list[str]:
        """What is still needed to phone anyone. Someone to phone is either test numbers, or
        permission to dial the shops Apify finds."""
        needed = {
            "SARVAM_API_KEY": self.sarvam_api_key,
            "PLIVO_AUTH_ID": self.plivo_auth_id,
            "PLIVO_AUTH_TOKEN": self.plivo_auth_token,
            "PLIVO_FROM_NUMBER": self.plivo_from_number,
            "PUBLIC_URL": self.public_url,
        }
        missing = [name for name, value in needed.items() if not value]
        if self.dial_real_shops and not self.apify_token:
            missing.append("APIFY_TOKEN")
        elif not self.dial_real_shops and not self.test_shops:
            missing.append("TEST_SHOPS")
        return missing

    @property
    def real_calls(self) -> bool:
        """A visitor may switch a chat to real calls: allowed, and shops can be found."""
        return self.allow_real_calls and bool(self.apify_token)

    @property
    def ready(self) -> bool:
        """Everything needed to take a request and phone shops is set."""
        return not self.missing_keys()


settings = Settings()
