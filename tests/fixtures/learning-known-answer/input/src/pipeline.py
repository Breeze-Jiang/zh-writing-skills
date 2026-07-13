from __future__ import annotations


def normalize(event: dict[str, str]) -> dict[str, str]:
    return {**event, "kind": event["kind"].strip().lower()}


def deliver(event: dict[str, str]) -> str:
    return f"delivered:{event['kind']}"
