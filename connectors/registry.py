"""Connector registry used by workflows and diagnostics."""

from __future__ import annotations

from connectors.cninfo import CninfoConnector
from connectors.exchange import ExchangeConnector
from connectors.official_data import OfficialDataConnector


def get_default_connectors():
    return [OfficialDataConnector(), CninfoConnector(), ExchangeConnector()]


def describe_connectors() -> list[dict[str, str]]:
    return [
        {
            "name": connector.name,
            "description": getattr(connector, "description", ""),
            "class": connector.__class__.__name__,
        }
        for connector in get_default_connectors()
    ]

