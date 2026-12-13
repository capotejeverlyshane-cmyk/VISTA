from pathlib import Path

from fastapi.staticfiles import StaticFiles

from app import app

portal = Path(__file__).resolve().parents[1] / "frontend"
app.mount("/portal", StaticFiles(directory=portal, html=True), name="portal")
