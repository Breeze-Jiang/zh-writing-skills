# Event pipeline notes

The pipeline validates an event, enriches it, and sends it to a sink.
Each stage returns a new event so callers can test stages independently.
