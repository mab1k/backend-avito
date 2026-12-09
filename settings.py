import os


class Settings:
    postgres_host: str = os.getenv("POSTGRES_HOST", "localhost")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5435"))
    postgres_db: str = os.getenv("POSTGRES_DB", "hw")
    postgres_user: str = os.getenv("POSTGRES_USER", "postgres")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "postgres")
    moderation_requests_topic: str = os.getenv(
        "MODERATION_REQUESTS_TOPIC",
        "moderation.requests",
    )
    moderation_requests_dlq_topic: str = os.getenv(
        "MODERATION_REQUESTS_DLQ_TOPIC",
        "moderation.requests.dlq",
    )
    moderation_consumer_group: str = os.getenv(
        "MODERATION_CONSUMER_GROUP",
        "moderation-worker",
    )
    kafka_bootstrap: str = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
    redis_host: str = os.getenv("REDIS_HOST", "localhost")
    redis_port: int = int(os.getenv("REDIS_PORT", "6379"))
    redis_db: int = int(os.getenv("REDIS_DB", "0"))

    @property
    def database_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"


settings = Settings()
