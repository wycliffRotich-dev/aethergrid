from __future__ import annotations

import pytest

from app.infrastructure.repositories.in_memory_scenario_run_repository import (
    InMemoryScenarioRunRepository,
)
from tests.infrastructure.repositories.contract.scenario_run_repository_contract import (
    ScenarioRunRepositoryContract,
)


class TestInMemoryScenarioRunRepositoryContract(
    ScenarioRunRepositoryContract,
):
    @pytest.fixture
    def repository(self) -> InMemoryScenarioRunRepository:
        return InMemoryScenarioRunRepository()
