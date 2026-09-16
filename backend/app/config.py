import os
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_NAME: str = "ResQ Emergency Management"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://resq:resq_pass@localhost:5432/resq_db"

    # JWT
    SECRET_KEY: str = "resq-super-secret-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # MQTT
    MQTT_HOST: str = "localhost"
    MQTT_PORT: int = 1883
    MQTT_USERNAME: str = ""
    MQTT_PASSWORD: str = ""

    # Firebase (FCM)
    FIREBASE_CREDENTIALS_PATH: str = ""
    FCM_ENABLED: bool = False

    # ResQ Mode: "cloud" or "local"
    RESQ_MODE: str = "cloud"

    # Safety routing weights
    ROUTING_DISTANCE_WEIGHT: float = 1.0
    ROUTING_HAZARD_WEIGHT: float = 10.0
    ROUTING_CONGESTION_WEIGHT: float = 2.0
    ROUTING_FLOOR_CHANGE_COST: float = 15.0

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
