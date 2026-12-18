import os

MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
SEARCH_API_URL = os.environ["SEARCH_API_URL"]
WEBHOOK_SECRET_NAME = os.getenv("WEBHOOK_SECRET_NAME")
DATABASE_URL = os.environ["DATABASE_URL"]
