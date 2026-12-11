"""Typed settings loaded from .env (or real environment variables) via pydantic-settings."""
import logging
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("hub.config")

MIN_RECOMMENDED_KEY_LENGTH = 32
_PLACEHOLDER_PREFIXES = ("replace-with", "ask-the-lead")


class Settings(BaseSettings):
    # .env is found relative to the project root, not the current directory.
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    registrar_api_key: str
    registrar_base_url: str = "http://127.0.0.1:8001/api/v1"
    hmac_signing_key: str
    import_hmac_key: str | None = None  # optional: set to starter key only for local fixture demonstrations
    # Optional. When blank, the slip key is DERIVED from APP_SECRET_KEY (see security/keys.py), so
    # clearance slips are never signed with the key that the office systems share for import files.
    slip_signing_key: str | None = None
    app_secret_key: str
    starter_hmac_key: str
    public_base_url: str = ""      # optional, e.g. https://clearance.dnsc.edu.ph (used inside slip QR codes)

    @model_validator(mode="after")
    def _check_key_hygiene(self):
        """Refuse copied placeholders; only WARN about short or reused keys (never blocks start-up)."""
        named = {"REGISTRAR_API_KEY": self.registrar_api_key, "HMAC_SIGNING_KEY": self.hmac_signing_key,
                 "APP_SECRET_KEY": self.app_secret_key}
        for name, value in named.items():
            if not value or not value.strip():
                raise ValueError(f"{name} is empty")
            if value.strip().lower().startswith(_PLACEHOLDER_PREFIXES):
                raise ValueError(f"{name} still has the placeholder value from .env.example; set a real secret")
        for name in ("HMAC_SIGNING_KEY", "APP_SECRET_KEY"):
            if len(named[name]) < MIN_RECOMMENDED_KEY_LENGTH:
                log.warning("%s is shorter than %d characters; use a longer random value in production.",
                            name, MIN_RECOMMENDED_KEY_LENGTH)
        if self.hmac_signing_key == self.app_secret_key:
            log.warning("HMAC_SIGNING_KEY and APP_SECRET_KEY are identical; use two different secrets.")
        if self.hmac_signing_key == self.starter_hmac_key or self.app_secret_key == self.starter_hmac_key:
            log.warning("A Hub secret equals STARTER_HMAC_KEY, which is public sample-data material.")
        return self


settings = Settings()  # fails at startup with a clear error if a key is missing
