"""Vercel loads this ASGI entry point. Local development uses the factory."""
from app import create_app

app = create_app()
