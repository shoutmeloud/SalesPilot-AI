from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # LLM
    openai_api_key: str = ""
    model_name: str = "gpt-4o"
    whisper_model: str = "whisper-1"

    # Slack
    slack_webhook_url: str = ""          # Incoming webhook for team alerts
    slack_bot_token: str = ""            # Bot token for DMs to reps
    slack_channel: str = "#sales-coaching"

    # Integrations
    zoom_webhook_secret: str = ""
    fathom_webhook_secret: str = ""
    ghl_api_key: str = ""

    # Storage
    database_url: str = "sqlite:///./salespilot.db"
    upload_dir: str = "./uploads"

    # App
    app_name: str = "SalesPilot AI"
    debug: bool = False
    cors_origins: str = "*"

    # Scoring weights (must sum to 100)
    weight_opening: int = 15
    weight_discovery: int = 25
    weight_pitch: int = 20
    weight_objection_handling: int = 25
    weight_closing: int = 15

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
