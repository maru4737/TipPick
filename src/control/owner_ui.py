"""Readable owner dashboard; raw operational records stay in the API and DB."""
from pathlib import Path


def render_owner_page() -> str:
    directory = Path(__file__).parent
    return (directory / 'dashboard.html').read_text().replace(
        '<!--APP_SCRIPT-->', (directory / 'dashboard.js').read_text())
