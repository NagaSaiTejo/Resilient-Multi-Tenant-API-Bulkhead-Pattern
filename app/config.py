import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str = os.getenv("DATABASE_URL", "postgresql://user:password@db:5432/tenantdb")
    API_PORT: int = int(os.getenv("API_PORT", "8080"))

settings = Settings()
