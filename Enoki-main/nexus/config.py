import logging
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://nexus:nexus@localhost:5432/nexus")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
JWT_SECRET = os.getenv("JWT_SECRET", "enoki-dev-secret-change-in-production")
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "")

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536
LLM_MODEL = "gpt-4o"
LLM_MODEL_FAST = "gpt-4o-mini"

# Custom log level below DEBUG for fine-grain profiling.
TRACE = 5
logging.TRACE = TRACE  # type: ignore[attr-defined]
logging.addLevelName(TRACE, "TRACE")
