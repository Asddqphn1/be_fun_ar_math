"""Switch provider AI untuk fitur generate soal.

Provider aktif dipilih lewat env AI_SOAL_PROVIDER:
- "9router" (default): implementasi lama di app/services/ai_service.py
- "deepseek": implementasi baru di app/services/deepseek_service.py

Balik ke 9router = ganti nilai AI_SOAL_PROVIDER di .env, tanpa ubah kode.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from fastapi import HTTPException

load_dotenv()

PROVIDER_ENV = "AI_SOAL_PROVIDER"
NINE_ROUTER = "9router"
DEEPSEEK = "deepseek"
DEFAULT_PROVIDER = NINE_ROUTER

# provider -> (env api key, env base url, env nama model)
_PROVIDER_ENV_KEYS = {
    NINE_ROUTER: ("OPENROUTER_API_KEY", "AI_BASE_URL", "MODEL_NAME"),
    DEEPSEEK: ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL"),
}


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    base_url: str
    model: str


def get_active_provider() -> str:
    """Nama provider aktif, dinormalisasi. Fail-fast kalau nilainya tidak dikenal."""
    raw = (os.getenv(PROVIDER_ENV) or DEFAULT_PROVIDER).strip().lower()
    if raw not in _PROVIDER_ENV_KEYS:
        supported = " | ".join(_PROVIDER_ENV_KEYS)
        raise HTTPException(
            status_code=500,
            detail=f"Nilai {PROVIDER_ENV}='{raw}' tidak dikenal. Gunakan: {supported}",
        )
    return raw


def get_provider_config(name: str | None = None) -> ProviderConfig:
    """Konfigurasi provider (api key, base url, model) dari env."""
    provider = name or get_active_provider()
    key_env, url_env, model_env = _PROVIDER_ENV_KEYS[provider]

    api_key = os.getenv(key_env)
    base_url = os.getenv(url_env)
    model = os.getenv(model_env)

    missing = [env for env, val in ((key_env, api_key), (url_env, base_url), (model_env, model)) if not val]
    if missing:
        raise HTTPException(
            status_code=500,
            detail=f"Provider '{provider}' belum dikonfigurasi. Isi di .env: {', '.join(missing)}",
        )

    return ProviderConfig(name=provider, api_key=api_key, base_url=base_url, model=model)


# Self-check: python -m app.services.ai_provider
if __name__ == "__main__":
    _saved = os.environ.get(PROVIDER_ENV)

    def _with(value):
        if value is None:
            os.environ.pop(PROVIDER_ENV, None)
        else:
            os.environ[PROVIDER_ENV] = value

    _with(None)
    assert get_active_provider() == NINE_ROUTER, "default harus 9router"
    _with("DeepSeek")
    assert get_active_provider() == DEEPSEEK, "harus case-insensitive"
    assert get_provider_config().model == os.getenv("DEEPSEEK_MODEL")
    _with("gemini")
    try:
        get_active_provider()
        raise AssertionError("provider tak dikenal seharusnya ditolak")
    except HTTPException:
        pass
    _with(_saved)
    print("ai_provider self-check OK")
