"""WSGI entry point for PythonAnywhere, Gunicorn, Render, and other hosts."""

from app import create_app

app = create_app()
application = app
