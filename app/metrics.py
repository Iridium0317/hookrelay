from prometheus_client import Counter, Histogram

EVENTS_ACCEPTED = Counter("hookrelay_events_accepted_total", "Events saved by the API")
DELIVERIES = Counter("hookrelay_deliveries_total", "Delivery attempts", ["result"])
DELIVERY_SECONDS = Histogram("hookrelay_delivery_seconds", "Time spent calling a receiver")
