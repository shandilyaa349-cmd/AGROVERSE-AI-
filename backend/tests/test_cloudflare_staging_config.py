import json
import re
from pathlib import Path


def _read_jsonc(path: Path) -> dict:
    text = re.sub(r"^\s*//.*?$", "", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    return json.loads(text)


def test_staging_worker_isolated_config_is_fail_closed():
    config = _read_jsonc(Path(__file__).parents[1] / "wrangler.staging.jsonc")
    assert config["name"] == "agroverse-api-staging"
    assert config["vars"]["APP_ENV"] == "staging"
    assert config["vars"]["AI_ALLOW_DETERMINISTIC_FALLBACK"] == "false"
    assert config["vars"]["TURNSTILE_ENFORCE"] == "true"
    assert config["triggers"]["crons"] == ["*/5 * * * *"]
    assert {item["binding"] for item in config["hyperdrive"]} == {"HYPERDRIVE", "HYPERDRIVE_ADMIN"}
    assert config["r2_buckets"][0]["binding"] == "PRIVATE_STORAGE"
    assert "ai" not in config
    assert config["vars"]["STAGING_OFFLINE_PROVIDERS"] == "true"
    assert config["vars"]["ASK_ALLOW_PAID_PROVIDERS"] == "false"
    assert config["vars"]["EMAIL_BACKEND"] == "disabled"
    ids = [item["id"] for item in config["hyperdrive"]]
    assert len(set(ids)) == 2
    assert all(re.fullmatch(r"[0-9a-fA-F]{32}", value) for value in ids)
