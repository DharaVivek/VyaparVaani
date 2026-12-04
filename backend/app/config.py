from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_api_version: str = "v1alpha"
    use_vertex_ai: bool = False
    google_cloud_project: str = ""
    google_cloud_location: str = "us-central1"
    gemini_live_model: str = "gemini-2.5-flash-native-audio-preview-12-2025"
    gemini_voice_name: str = "Aoede"

    database_url: str = f"sqlite:///{ROOT_DIR / 'backend' / 'vyaparvaani.db'}"

    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""

    acoustic_confidence_threshold: float = 0.78
    duplicate_window_minutes: int = 120
    undo_window_seconds: int = 60
    port: int = 8080

    @property
    def live_mode_configured(self) -> bool:
        if self.use_vertex_ai:
            return bool(self.google_cloud_project.strip())
        return bool(self.gemini_api_key.strip())

    @property
    def sqlite_path(self) -> str:
        url = self.database_url
        if url.startswith("sqlite:///"):
            raw = url.replace("sqlite:///", "", 1)
            p = Path(raw)
            if not p.is_absolute():
                p = ROOT_DIR / "backend" / p
            return str(p)
        return str(ROOT_DIR / "backend" / "vyaparvaani.db")


settings = Settings()
