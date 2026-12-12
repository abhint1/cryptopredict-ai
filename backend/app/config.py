from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "CryptoPredict AI"
    database_path: str = "./data/market.db"
    binance_rest_base: str = "https://fapi.binance.com"
    binance_ws_base: str = "wss://fstream.binance.com"
    quote_asset: str = "USDT"
    backfill_days: int = 30
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
