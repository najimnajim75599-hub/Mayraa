import os
from pathlib import Path


def load_cloud_config():
    """Load Supabase settings from environment or the local .env file."""
    try:
        from dotenv import load_dotenv
        app_dir = Path(__file__).resolve().parent.parent
        load_dotenv(app_dir / ".env", override=False)
        load_dotenv(Path.cwd() / ".env", override=False)
    except Exception:
        pass

    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY") or "").strip()
    return url, key
