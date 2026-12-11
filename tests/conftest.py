import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """테스트는 항상 데모 모드(API 호출 없음) + 임시 DB에서 돈다. 실제 .env 키와 보관함을 건드리지 않는다."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("PROPOSALFIT_DB", str(tmp_path / "test.db"))
    yield
