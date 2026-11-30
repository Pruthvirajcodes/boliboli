from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every key is optional. With none set, the app runs in SIM mode."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mode: Literal["sim", "live"] = "sim"
    telephony_provider: Literal["plivo", "vobiz"] = "plivo"
    wispr_api_key: str = ""
    sarvam_api_key: str = ""
    plivo_auth_id: str = ""
    plivo_auth_token: str = ""
    plivo_from_number: str = ""
    vobiz_auth_id: str = ""
    vobiz_auth_token: str = ""
    vobiz_from_number: str = ""
    google_places_api_key: str = ""
    llm_api_key: str = ""
    public_url: str = ""

    def missing_live_keys(self) -> list[str]:
        needed = {
            "SARVAM_API_KEY": self.sarvam_api_key,
            "LLM_API_KEY": self.llm_api_key,
            "PUBLIC_URL": self.public_url,
        }
        if self.telephony_provider == "vobiz":
            needed.update(
                {
                    "VOBIZ_AUTH_ID": self.vobiz_auth_id,
                    "VOBIZ_AUTH_TOKEN": self.vobiz_auth_token,
                    "VOBIZ_FROM_NUMBER": self.vobiz_from_number,
                }
            )
        else:
            needed.update(
                {
                    "PLIVO_AUTH_ID": self.plivo_auth_id,
                    "PLIVO_AUTH_TOKEN": self.plivo_auth_token,
                    "PLIVO_FROM_NUMBER": self.plivo_from_number,
                }
            )
        return [name for name, value in needed.items() if not value]


settings = Settings()
