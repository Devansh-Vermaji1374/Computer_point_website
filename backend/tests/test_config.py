import pytest

from app.config import Settings


def test_local_auth_bypass_is_rejected_outside_development():
    with pytest.raises(ValueError, match='only permitted'):
        Settings(app_env='production', local_dev_auth=True).validate_startup()


def test_production_rejects_missing_database_jwt_cors_and_storage():
    settings = Settings(
        app_env='production',
        local_dev_auth=False,
        database_url='sqlite:///./test.db',
        jwt_secret='local-development-secret-change-before-deploy',
        cors_origins='http://localhost:5173',
        supabase_url='',
        supabase_secret_key='',
        require_supabase_storage=True,
    )
    with pytest.raises(ValueError, match='DATABASE_URL') as error:
        settings.validate_startup()
    assert 'JWT_SECRET' in str(error.value)
    assert 'CORS_ORIGINS' in str(error.value)
    assert 'SUPABASE_URL' in str(error.value)


def test_valid_production_settings_pass():
    Settings(
        app_env='production',
        local_dev_auth=False,
        database_url='postgresql+psycopg://app:strong@db.example.com/business',
        jwt_secret='a-unique-random-production-signing-key-with-adequate-length',
        jwt_algorithm='HS256',
        cors_origins='https://computerpoint.example.com,https://www.computerpoint.example.com',
        supabase_url='https://project.supabase.co',
        supabase_secret_key='backend-only-placeholder',
        require_supabase_storage=True,
    ).validate_startup()
