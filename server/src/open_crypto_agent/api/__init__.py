"""The HTTP API, in two routers: ``agents`` and ``operations``."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import Request

    from open_crypto_agent.app import Services


def services(request: Request) -> Services:
    """Return what the app made when it started (see ``app.lifespan``)."""
    return request.app.state.services
