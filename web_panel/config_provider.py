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
            if config:
                import json
                try:
                    return json.loads(config.value)
                except:
                    # Fallback for non-JSON strings if any crept in
                    return config.value 
            return default
        except Exception as e:
            print(f"Error fetching config {key}: {e}")
            return default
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
