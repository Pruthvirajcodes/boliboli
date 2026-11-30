from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every key is optional. With none set, the app runs in SIM mode."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mode: Literal["sim", "live"] = "sim"
    # The index and live clips. Docker mounts a volume here.
    data_dir: Path = Path("data")
    sarvam_api_key: str = ""
    plivo_auth_id: str = ""
    plivo_auth_token: str = ""
    plivo_from_number: str = ""
    public_url: str = ""
    # Finds shops on Google Maps (Apify). Without it, live mode only knows TEST_SHOPS.
    apify_token: str = ""
    # The safety switch. False: live mode still looks shops up, but phones only TEST_SHOPS.
    # True: it phones the numbers it found.
    dial_real_shops: bool = False
    # Consenting test numbers live mode calls: "+91…:hi:Comfort Stay PG:pg,+91…:kn:Sri Lakshmi PG"
    # (an optional :category limits a number to requests of that kind)
    test_shops: str = ""
    # Shops phoned at once; the master agent reads the answers between rounds
    calls_per_round: int = 3
    # Skip a number asked the same question within this many hours (0 while testing)
    ask_cooldown_hours: float = 24

    def missing_live_keys(self) -> list[str]:
        """What live mode still needs. Someone to phone is either test numbers, or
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
    def simulated(self) -> bool:
        """Calls are scripted: SIM mode, or live mode without everything it needs."""
        return self.mode == "sim" or bool(self.missing_live_keys())


settings = Settings()
