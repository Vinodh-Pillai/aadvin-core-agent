"""Backend entrypoint for FastAPI runtime."""

from aadvin_core_agent.api.app import create_api_app


def create_app():
    return create_api_app()
