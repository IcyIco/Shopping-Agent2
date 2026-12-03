from app.core.config import Settings
from app.factory import create_app

settings = Settings()
app = create_app(settings)
