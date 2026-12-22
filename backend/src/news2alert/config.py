from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    data_mode: Literal["real", "demo"] = "real"

    database_url: SecretStr = SecretStr("postgresql://news2alert:news2alert@127.0.0.1:5432/news2alert")
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6379/0")
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    hosted: bool = Field(False, description="The small copy for a free host. Its owner is the account of OWNER_EMAIL")
    prices: bool = Field(True, description="false: no prices, signals or sudden moves, only news")

    demo_speed: float = Field(60, gt=0, le=3600, description="Replay minutes per real minute")
    demo_pack: str = "auto"
    recorded_dir: str = "data/recorded"

    yahoo_requests_per_hour: int = Field(1500, ge=60, le=2000)
    yahoo_push: bool = True
    max_quote_age_seconds: int = Field(1500, ge=60)

    extra_feeds: str = Field("", description="Name|https://address, Name|https://address")
    bluesky: bool = True
    models_dir: str = "data/models"
    download_models: bool = True

    sign_in: bool = False
    allowed_emails: str = Field("", description="Who may make an account: a@b.com, c@d.com. Empty: anyone")
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    most_accounts: int = Field(2000, ge=1)
    owner_email: str = Field("", description="On a free host: the account with this email owns the site")
    owner_code: SecretStr = Field(SecretStr(""), description="Lets the owner make the first account from outside")
    site_address: str = Field("http://localhost:3000", description="Where people open the site, without a / at the end")
    behind_proxy: bool = Field(False, description="Caddy is in front and says who is calling")
    tunnel_status: str = Field("", description="Where cloudflared tells the public address")
    visitors_hide: str = Field("", description="News sources only the owner sees: Name, Other name")

    gemini_api_key: SecretStr = Field(SecretStr(""), description="Empty: word lists and rules do the work of Gemini")
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_second_model: str = Field(
        "gemini-3.1-flash-lite", description="For second opinions, and when the first is busy"
    )
    gemini_service: str = "https://generativelanguage.googleapis.com"
    gemini_daily_limit: int = Field(400, ge=0, description="Requests a day, shared by everything")
    gemini_per_minute: int = Field(10, ge=4)

    telegram_bot_token: SecretStr = SecretStr("")
    telegram_api: str = "https://api.telegram.org"

    mail_server: str = "smtp.gmail.com"
    mail_user: str = ""
    mail_password: SecretStr = SecretStr("")
    mail_key: SecretStr = Field(
        SecretStr(""), description="A key of the mail service below, used in place of a password"
    )
    mail_service: str = "https://api.brevo.com/v3/smtp/email"
    mail_to: str = Field("", description="Empty: the same address")

    rate_limit_per_minute: int = Field(600, ge=1)

    @model_validator(mode="after")
    def _a_shared_site_needs_sign_in(self):
        if not self.sign_in and self.site_address.startswith("https://"):
            raise ValueError("a site other people can open needs SIGN_IN=true: without it everyone is the owner")
        return self

    @property
    def namespace(self) -> str:
        """Database schema and Redis prefix. Keeps demo and real data apart."""
        return self.data_mode
