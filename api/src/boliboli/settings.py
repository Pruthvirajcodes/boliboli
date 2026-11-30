from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every key is optional. With none set, the app runs in SIM mode."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mode: Literal["sim", "live"] = "sim"
    wispr_api_key: str = ""
    sarvam_api_key: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    google_places_api_key: str = ""
    llm_api_key: str = ""
    public_url: str = ""

    def missing_live_keys(self) -> list[str]:
        needed = {
            "SARVAM_API_KEY": self.sarvam_api_key,
            "TWILIO_ACCOUNT_SID": self.twilio_account_sid,
            "TWILIO_AUTH_TOKEN": self.twilio_auth_token,
            "TWILIO_FROM_NUMBER": self.twilio_from_number,
            "LLM_API_KEY": self.llm_api_key,
            "PUBLIC_URL": self.public_url,
        }
        return [name for name, value in needed.items() if not value]


settings = Settings()
