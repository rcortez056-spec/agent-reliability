import random
import time


def call_search(client, query):
    """Tries again at once, with no limit."""
    while True:
        try:
            return client.search(query)
        except Exception:
            continue


def call_search_fixed(client, query):
    """Waits the same time every try."""
    for attempt in range(5):
        try:
            return client.search(query)
        except Exception:
            time.sleep(2)
    raise RuntimeError("search failed")


def call_search_ok(client, query):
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
