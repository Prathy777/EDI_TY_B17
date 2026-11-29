import os
from pydantic import model_validator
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
    DATABASE_URL: str = ""

    # JWT
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # MQTT
    MQTT_HOST: str = "localhost"
    MQTT_PORT: int = 1883
    MQTT_USERNAME: str = ""
    MQTT_PASSWORD: str = ""
    IOT_API_KEY: str = ""

    # Firebase (FCM)
    FIREBASE_CREDENTIALS_PATH: str = ""
    FCM_ENABLED: bool = False

    # ResQ Mode: "cloud" or "local"
    RESQ_MODE: str = "cloud"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    BOOTSTRAP_ADMIN_EMAIL: str = ""
    BOOTSTRAP_ADMIN_PASSWORD: str = ""
    BOOTSTRAP_ADMIN_NAME: str = "ResQ Administrator"

    @model_validator(mode="after")
    def require_runtime_secrets(self):
        if not self.DATABASE_URL:
            raise ValueError("DATABASE_URL must be set in the environment")
        if not self.SECRET_KEY or (not self.DEBUG and len(self.SECRET_KEY) < 32):
            raise ValueError("Set SECRET_KEY to a strong random value (at least 32 characters in production)")
        if bool(self.BOOTSTRAP_ADMIN_EMAIL) != bool(self.BOOTSTRAP_ADMIN_PASSWORD):
            raise ValueError("BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD must be supplied together")
        if self.BOOTSTRAP_ADMIN_PASSWORD and len(self.BOOTSTRAP_ADMIN_PASSWORD) < 12:
            raise ValueError("BOOTSTRAP_ADMIN_PASSWORD must be at least 12 characters")
        return self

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
