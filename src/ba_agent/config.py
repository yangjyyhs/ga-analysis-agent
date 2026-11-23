"""集中管理設定。所有值都可以用環境變數或 .env 覆寫。"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    model: str = os.getenv("BA_AGENT_MODEL", "claude-opus-5-5")
    effort: str = os.getenv("BA_AGENT_EFFORT", "medium")
    gcp_project: str | None = os.getenv("GOOGLE_CLOUD_PROJECT") or None
    dataset: str = os.getenv(
        "BA_AGENT_DATASET", "bigquery-public-data.ga4_obfuscated_sample_ecommerce"
    )
    max_bytes_billed: int = int(os.getenv("BA_AGENT_MAX_BYTES_BILLED", str(2 * 10**9)))
    max_rows: int = int(os.getenv("BA_AGENT_MAX_ROWS", "200"))
    max_sql_retries: int = int(os.getenv("BA_AGENT_MAX_SQL_RETRIES", "3"))
    knowledge_dir: Path = PROJECT_ROOT / "knowledge"
    skills_dir: Path = PROJECT_ROOT / "skills"


settings = Settings()
