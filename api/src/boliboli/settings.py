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
    # Consenting test numbers live mode calls: "+91…:hi:Comfort Stay PG:pg,+91…:kn:Sri Lakshmi PG"
    # (an optional :category limits a number to searches of that category)
    test_shops: str = ""
    # Skip a number asked the same question within this many hours (0 while testing)
    ask_cooldown_hours: float = 24

    def missing_live_keys(self) -> list[str]:
        needed = {
            "SARVAM_API_KEY": self.sarvam_api_key,
            "PLIVO_AUTH_ID": self.plivo_auth_id,
            "PLIVO_AUTH_TOKEN": self.plivo_auth_token,
            "PLIVO_FROM_NUMBER": self.plivo_from_number,
            "PUBLIC_URL": self.public_url,
            "TEST_SHOPS": self.test_shops,
        }
        return [name for name, value in needed.items() if not value]


settings = Settings()
