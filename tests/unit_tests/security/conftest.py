import sys

import pytest


@pytest.fixture(autouse=True)
def _no_webhook_side_effects(monkeypatch):
    """superagi.worker skips its AgentExecution.status webhook listener when sys._called_from_test is set
    (the same switch tests/unit_tests/jobs/conftest.py uses); without it, building a model object contacts Redis."""
    monkeypatch.setattr(sys, "_called_from_test", True, raising=False)
