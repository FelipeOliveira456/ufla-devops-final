"""Auth Service --- microsservico de autenticacao.

Para subir a API:

    uvicorn app:api --host 0.0.0.0 --port 8000
"""

from app.config import VERSAO as __version__
from app.main import api

__all__ = ["api", "__version__"]
