from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    openai_api_key: str
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    chroma_dir: str = "chroma_data"

    model_config = SettingsConfigDict(env_file=".env")
        
@lru_cache
def get_settings() -> Settings:
    return Settings()
    