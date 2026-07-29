"""Streamlit Cloud / local entry point for the dashboard.

Streamlit runs the main file as a top-level script. Pointing it at
`stock_scanner/dashboard.py` directly breaks that module's relative imports
(`from .auth import ...`) because it has no parent package in that context.
Importing the dashboard here as a package submodule keeps those imports working.

Deploy config: set the Streamlit "Main file path" to `streamlit_app.py`.
Local run: `streamlit run streamlit_app.py`
"""
from stock_scanner.dashboard import run

run()
