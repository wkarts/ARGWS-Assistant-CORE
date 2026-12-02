"""Versioned image entry point; legacy v1 remains an explicit compatible profile."""
import os

if os.getenv('CORE_MODE', 'gateway') == 'gateway':
    from argws_assistant.gateway import create_app
    app = create_app()
else:
    from core.main import app
