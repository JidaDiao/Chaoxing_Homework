from typing import Any
from . import database, crud

class DBConfigProvider:
    """
    Provider to fetch configuration from DB, falling back to defaults if necessary.
    This replaces direct usage of 'config.args'.
    """
    def __init__(self):
        pass

    def get(self, key: str, default: Any = None) -> Any:
        db = database.SessionLocal()
        try:
            config = crud.get_config(db, key)
            return crud.config_value(config) if config else default
        finally:
            db.close()
    
    def close(self):
        pass

# Global instance
config_provider = DBConfigProvider()

def get_config(key: str, default: Any = None):
    # Helper function to be used throughout the app
    # Note: in a real async app, we might want to be careful with blocking DB calls here.
    # For this scale (sqlite, single user), it's acceptable.
    return config_provider.get(key, default)
