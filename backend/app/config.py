from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

BACKEND_DIR = Path(__file__).resolve().parents[1]

class Settings(BaseSettings):
    # Resolve the backend's environment file from this source tree, not from
    # the shell's current directory. This prevents `python backend/run_dev.py`
    # from silently starting against a second, empty local database.
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / '.env', extra='ignore')
    app_name: str = 'Computer Point Intelligence API'
    app_env: str = 'development'
    database_url: str = 'sqlite:///./computer_point.db'
    jwt_secret: str = 'local-development-secret-change-before-deploy'
    jwt_algorithm: str = 'HS256'
    access_token_minutes: int = Field(default=30, alias='ACCESS_TOKEN_MINUTES')
    local_dev_auth: bool = False
    require_supabase_storage: bool = False
    cors_origins: str = 'http://localhost:5173,http://127.0.0.1:5173'
    supabase_url: str = ''
    supabase_secret_key: str = ''
    supabase_service_role_key: str = ''
    supabase_jwt_secret: str = ''
    max_upload_bytes: int = 10 * 1024 * 1024
    @property
    def supabase_storage_key(self) -> str:
        return self.supabase_secret_key or self.supabase_service_role_key

    @property
    def resolved_database_url(self) -> str:
        """Anchor relative SQLite databases to the backend folder."""
        if not self.database_url.startswith('sqlite:///'):
            return self.database_url
        database = self.database_url.removeprefix('sqlite:///')
        if not database or database == ':memory:':
            return self.database_url
        path = Path(database)
        if path.is_absolute():
            return self.database_url
        return f"sqlite:///{(BACKEND_DIR / path).resolve().as_posix()}"
    @property
    def development_auth_enabled(self) -> bool:
        return self.app_env.lower() == 'development' and self.local_dev_auth
    @property
    def origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(',') if origin.strip()]

    def validate_startup(self) -> None:
        if self.local_dev_auth and self.app_env.lower() != 'development':
            raise ValueError('LOCAL_DEV_AUTH is only permitted when APP_ENV=development.')
        if self.app_env.lower() != 'production':
            return
        problems = []
        if self.jwt_algorithm != 'HS256':
            problems.append('JWT_ALGORITHM must be HS256.')
        if self.database_url.startswith('sqlite'):
            problems.append('DATABASE_URL must point to the managed PostgreSQL database.')
        if len(self.jwt_secret) < 32 or self.jwt_secret == 'local-development-secret-change-before-deploy':
            problems.append('JWT_SECRET must be a unique secret of at least 32 characters.')
        if not self.origins or any(not origin.startswith('https://') or origin.startswith(('http://localhost', 'http://127.0.0.1')) for origin in self.origins):
            problems.append('CORS_ORIGINS must contain HTTPS deployed frontend origins and no localhost origins.')
        if self.require_supabase_storage and (not self.supabase_url or not self.supabase_storage_key):
            problems.append('SUPABASE_URL and SUPABASE_SECRET_KEY are required for production storage.')
        if self.supabase_url and not self.supabase_url.startswith('https://'):
            problems.append('SUPABASE_URL must use HTTPS.')
        if problems:
            raise ValueError('Invalid production configuration: ' + ' '.join(problems))

@lru_cache
def get_settings() -> Settings:
    return Settings()
