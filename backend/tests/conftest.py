"""Private test fixture configuration; never used by production processes."""

import os
import secrets
import shutil
from contextlib import ExitStack
from pathlib import Path

import pytest

os.environ.setdefault("DEMO_SEED_PASSWORD", f"pytest-{secrets.token_urlsafe(24)}")


def pytest_configure(config):
    root = Path(__file__).resolve().parents[2]
    ocr = root / "tmp" / "ocr-tools" / "tesseract"
    if not shutil.which("tesseract") and (ocr / "tesseract.exe").is_file():
        os.environ["PATH"] = str(ocr) + os.pathsep + os.environ["PATH"]
        os.environ.setdefault("TESSDATA_PREFIX", str(ocr / "tessdata"))
    if not shutil.which("pdftoppm"):
        for folder in (Path.home() / ".cache" / "codex-runtimes").glob(
                "*/dependencies/native/poppler/Library/bin"):
            if (folder / "pdftoppm.exe").is_file():
                os.environ["PATH"] = str(folder) + os.pathsep + os.environ["PATH"]
                break
    if config.option.collectonly:
        return
    from sqlalchemy.exc import SQLAlchemyError

    from pytest_local_database import local_test_database

    stack = ExitStack()
    config._local_database_stack = stack
    try:
        stack.enter_context(local_test_database())
    except (RuntimeError, OSError) as exc:
        stack.close()
        pytest.exit(f"Local test setup failed: {exc}", returncode=2)
    except SQLAlchemyError:
        stack.close()
        pytest.exit("Local test database setup failed. Check PostgreSQL credentials and database creation permissions.",
                    returncode=2)
    except Exception:
        stack.close()
        raise


def pytest_collection_finish(session):
    manifest = os.getenv("AGROVERSE_QA_MANIFEST")
    if manifest:
        import json

        Path(manifest).write_text(json.dumps([item.nodeid for item in session.items]), encoding="utf-8")


def pytest_unconfigure(config):
    stack = getattr(config, "_local_database_stack", None)
    if stack:
        import sys

        database = sys.modules.get("app.core.database")
        if database:
            database.engine.dispose()
            database.admin_engine.dispose()
        stack.close()


@pytest.fixture
def mocked_public_web(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable the retrieval path for tests that supply fake web providers."""
    import dns.resolver

    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    def no_dns(*args, **kwargs):
        raise OSError("DNS disabled in ASK tests")

    monkeypatch.setattr(dns.resolver, "resolve", no_dns)
