import random
import time


def call_search(client, query):
    """Backoff, jitter and a limit."""
    delay = 0.5
    for attempt in range(5):
        try:
            return client.search(query)
        except Exception:
            if attempt == 4:
                raise
            time.sleep(delay + random.random() * 0.2)
            delay *= 2
