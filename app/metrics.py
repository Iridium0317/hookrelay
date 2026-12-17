from prometheus_client import Counter, Histogram
from prometheus_client.core import GaugeMetricFamily

EVENTS_ACCEPTED = Counter("hookrelay_events_accepted_total", "Events saved by the API")
DELIVERIES = Counter("hookrelay_deliveries_total", "Delivery attempts", ["result"])
DELIVERY_SECONDS = Histogram("hookrelay_delivery_seconds", "Time spent calling a receiver")


class OldestPendingEvent:
    """Computed at scrape time: how long the oldest undelivered event has been waiting.

    A growing value means events arrive faster than they are delivered (or deliveries keep failing).
    It is 0 when nothing is pending.
    """

    def collect(self):
        from app import db  # imported here: db needs config, metrics is imported everywhere
        with db.pool.connection() as conn:
            age = conn.execute("SELECT COALESCE(EXTRACT(EPOCH FROM now() - min(created_at)), 0)::float AS age "
                               "FROM events WHERE status = 'pending'").fetchone()["age"]
        gauge = GaugeMetricFamily("hookrelay_oldest_pending_event_age_seconds",
                                  "Age of the oldest event that is not yet delivered or dead")
        gauge.add_metric([], age)
        yield gauge
