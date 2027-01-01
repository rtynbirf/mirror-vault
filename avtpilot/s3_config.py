"""Validate S3-compatible upload settings without exposing credential values."""
from urllib.parse import urlsplit


def load_s3_config(env):
    names = {
        "endpoint": "OBJECT_ENDPOINT",
        "bucket": "OBJECT_BUCKET",
        "access_key_id": "OBJECT_ACCESS_KEY_ID",
        "secret_access_key": "OBJECT_SECRET_ACCESS_KEY",
    }
    missing = [env_name for env_name in names.values() if not str(env.get(env_name, "")).strip()]
    if missing:
        raise ValueError("missing/empty required S3 setting(s): " + ", ".join(missing))

    endpoint = str(env[names["endpoint"]]).strip()
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("OBJECT_ENDPOINT must be an absolute HTTPS endpoint without embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("OBJECT_ENDPOINT must not contain a query string or fragment")

    return {
        "endpoint": endpoint.rstrip("/"),
        "bucket": str(env[names["bucket"]]).strip(),
        "access_key_id": str(env[names["access_key_id"]]).strip(),
        "secret_access_key": str(env[names["secret_access_key"]]).strip(),
    }
