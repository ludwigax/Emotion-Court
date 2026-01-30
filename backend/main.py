"""
FastAPI application entry point.

This is the main entry point for the court chat application.
Run with: python -m backend.main
"""

import logging

from fastapi import FastAPI, File, UploadFile, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import config
from .storage.database import SqliteStore
from .ws.manager import ConnectionManager
from .handlers.websocket_handler import WebSocketHandler
from .handlers.upload_handler import handle_image_upload
from .services.video_service import ensure_video_ready

# Configure logging - output to both console and file
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(),  # Console output
        logging.FileHandler(str(config.base_dir / "server.log"), encoding="utf-8"),  # File output
    ]
)


# Ensure directories exist
config.uploads_dir.mkdir(parents=True, exist_ok=True)

# Initialize storage and connection manager
store = SqliteStore(config.db_path)
manager = ConnectionManager()
ws_handler = WebSocketHandler(store, manager)

# Create FastAPI app
app = FastAPI(title="情感法庭", description="Court chat application")


@app.on_event("startup")
async def startup_event():
    """Run on application startup."""
    # Pre-generate celebration video in background
    await ensure_video_ready()


# Mount static files
app.mount("/static", StaticFiles(directory=str(config.base_dir / "static")), name="static")
app.mount("/uploads", StaticFiles(directory=str(config.uploads_dir)), name="uploads")


@app.get("/")
async def index():
    """Serve the main HTML page."""
    return FileResponse(
        str(config.base_dir / "templates" / "index.html"),
        media_type="text/html"
    )


@app.post("/api/upload")
async def upload_image(file: UploadFile = File(...)):
    """Handle image upload."""
    return await handle_image_upload(file)


@app.websocket("/ws/{user_id}/{user_name}")
async def websocket_endpoint(websocket: WebSocket, user_id: str, user_name: str):
    """WebSocket endpoint for real-time communication."""
    await ws_handler.handle_connection(websocket, user_id, user_name)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=config.host, port=config.port)
