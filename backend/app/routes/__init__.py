"""
API Routes

FastAPI route definitions organized by functionality.

Each submodule exposes an ``APIRouter`` instance; ``app.main`` includes them without
a URL prefix, so paths are exactly ``/upload``, ``/ask``, etc.
"""

from .auth import router as auth_router
from .chat import router as chat_router
from .commands import router as commands_router
from .export import router as export_router
from .health import router as health_router
from .runtime_summary import router as runtime_summary_router
from .tunnel import router as tunnel_router
from .upload import router as upload_router
from .visuals import router as visuals_router

__all__ = [
    "auth_router",
    "health_router",
    "runtime_summary_router",
    "upload_router",
    "chat_router",
    "commands_router",
    "export_router",
    "tunnel_router",
    "visuals_router",
]
