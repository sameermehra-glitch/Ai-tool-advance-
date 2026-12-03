# src/db/__init__.py
from .models import init_db

# Initialise DB on import – safe for Streamlit (single‑process)
init_db()
