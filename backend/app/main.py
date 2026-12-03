import logging

from app.core.config import Settings
from app.factory import create_app

# Our middleware logs route templates. Uvicorn's default access log includes raw query strings.
logging.getLogger("uvicorn.access").disabled = True
settings = Settings()
app = create_app(settings)
