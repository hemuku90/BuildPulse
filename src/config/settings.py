from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class JenkinsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JENKINS_")

    url: str = "http://localhost:8080"
    username: str = "admin"
    api_token: str = ""
    webhook_secret: str = ""
    poll_interval_seconds: int = 30
    max_concurrent_downloads: int = 5
    log_stream_chunk_size: int = 1024 * 1024  # 1MB


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="")

    llm_provider: Literal["openai", "anthropic", "huggingface", "local"] = "anthropic"
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    huggingface_api_token: str = ""
    huggingface_model_url: str = ""  # Optional: custom Inference Endpoint URL
    llm_model: str = "claude-sonnet-4-20250514"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = 384
    llm_temperature: float = 0.1
    llm_max_tokens: int = 4096


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DATABASE_")

    url: str = "postgresql+asyncpg://aiops:aiops@localhost:5432/aiops"


class MinIOSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MINIO_")

    endpoint: str = "localhost:9000"
    access_key: str = "minioadmin"
    secret_key: str = "minioadmin"
    bucket: str = "aiops-logs"
    secure: bool = False


class KafkaSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KAFKA_")

    bootstrap_servers: str = "localhost:9092"
    topic_logs: str = "jenkins-logs"
    topic_diagnosis: str = "diagnosis-results"
    group_id: str = "aiops-workers"


class RedisSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="")

    redis_url: str = "redis://localhost:6379/0"


class APISettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="API_")

    host: str = "0.0.0.0"
    port: int = 8000
    secret_key: str = "change-this-in-production"
    cors_origins: list[str] = ["http://localhost:3000"]
    access_token_expire_minutes: int = 60


class ObservabilitySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="")

    otel_exporter_otlp_endpoint: str = "http://localhost:4317"
    prometheus_port: int = 9090
    log_level: str = "INFO"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    jenkins: JenkinsSettings = Field(default_factory=JenkinsSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    minio: MinIOSettings = Field(default_factory=MinIOSettings)
    kafka: KafkaSettings = Field(default_factory=KafkaSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    api: APISettings = Field(default_factory=APISettings)
    observability: ObservabilitySettings = Field(default_factory=ObservabilitySettings)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
