"""Moves saved events from the outbox table to the queue.

The API does not send to the queue itself. If it did, a crash between the database
commit and the send would lose the event. Here a crash after the send but before
the commit sends the event twice, so delivery is "at least once", never "lost".
"""
import logging
import time

from app import db
from app.queue import Queue

log = logging.getLogger("relay")


def relay_once(queue: Queue, limit: int = 50) -> int:
    with db.pool.connection() as conn:
        # SKIP LOCKED lets several relays run without picking the same rows.
        rows = conn.execute("SELECT id, event_id FROM outbox ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED",
                            (limit,)).fetchall()
        for row in rows:
            queue.send(str(row["event_id"]))
        conn.execute("DELETE FROM outbox WHERE id = ANY(%s)", ([row["id"] for row in rows],))
    return len(rows)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    db.init()
    queue = Queue()
    while True:
        try:
            moved = relay_once(queue)
        except Exception:
            log.exception("relay failed, will try again")
            moved = 0
        if moved == 0:
            time.sleep(0.5)


if __name__ == "__main__":
    main()
