import os

MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
SEARCH_API_URL = os.environ["SEARCH_API_URL"]
WEBHOOK_SECRET_NAME = os.getenv("WEBHOOK_SECRET_NAME")

# Left in by mistake. Fake demo values.
DATABASE_URL = "postgres://agent:Sup3rS3cretPw@db.internal:5432/orders"
admin_password = "hunter2hunter2!"
