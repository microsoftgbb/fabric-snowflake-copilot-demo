"""Required deployment configuration and fail-closed template rendering.

No credentials are read from files implicitly and no deployment target is guessed.
"""
import json
import os
from pathlib import Path
import re
import uuid
from urllib.parse import urlparse


TOKEN = re.compile(r"\$\{([A-Z][A-Z0-9_]*)\}")


def required(name):
    value = os.environ.get(name, "").strip()
    if not value or "${" in value or "<" in value or "example." in value:
        raise ValueError(f"Set {name} to an explicit deployment value")
    if not re.fullmatch(r"[A-Za-z0-9._:/@ ?=&%+\-]+", value):
        raise ValueError(f"Invalid characters in {name}")
    if name.endswith("_ID") and name not in ("POWER_PLATFORM_ENVIRONMENT_ID",):
        try:
            if uuid.UUID(value).int == 0:
                raise ValueError
        except ValueError:
            raise ValueError(f"{name} must be a nonzero UUID") from None
    if name.endswith("_URL"):
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError(f"{name} must be an HTTPS URL without credentials")
    if name == "SNOWFLAKE_HOST" and not re.fullmatch(r"[a-zA-Z0-9-]+\.snowflakecomputing\.com", value):
        raise ValueError("SNOWFLAKE_HOST must be an org-account Snowflake hostname")
    if name == "COPILOT_SCHEMA_NAME" and not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{1,7}_[A-Za-z][A-Za-z0-9_]*", value):
        raise ValueError("COPILOT_SCHEMA_NAME must include a valid publisher prefix and agent schema name")
    if name.endswith("_UPN") and not re.fullmatch(r"[A-Za-z0-9._+\-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value):
        raise ValueError(f"{name} must be a full user principal name")
    return value


def render(text):
    return TOKEN.sub(lambda match: required(match[1]), text)


def render_document(path):
    """Render JSON structurally, or validated text for SQL/YAML templates."""
    path = Path(path)
    if path.suffix == ".json":
        def walk(value):
            if isinstance(value, str):
                return render(value)
            if isinstance(value, list):
                return [walk(item) for item in value]
            if isinstance(value, dict):
                return {key: walk(item) for key, item in value.items()}
            return value
        return json.dumps(walk(json.loads(path.read_text())), indent=2) + "\n"
    return render(path.read_text())
