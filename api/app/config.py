from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CONDOHUB_")

    # Sem host = socket local com autenticação peer (usuário Linux = papel do Postgres).
    database_url: str = "postgresql+psycopg:///condohub"
    echo_sql: bool = False
    # Arquivos enviados (fotos da manutenção). Fora da pasta pública de qualquer servidor web.
    upload_dir: Path = Path(__file__).resolve().parents[1] / "uploads"
    max_upload_bytes: int = 10 * 1024 * 1024


settings = Settings()
