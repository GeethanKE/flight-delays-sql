"""Settings come from environment variables so the same code runs locally and in Docker."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://flights:flights@localhost:5432/flights")
RAW_DIR = Path(os.getenv("RAW_DIR", ROOT / "data" / "raw"))
MODEL_PATH = Path(os.getenv("MODEL_PATH", ROOT / "models" / "model.joblib"))
REPORT_DIR = Path(os.getenv("REPORT_DIR", ROOT / "reports"))
