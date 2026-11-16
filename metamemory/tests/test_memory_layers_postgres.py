"""The same layer contracts against a real isolated PostgreSQL service."""

from common import HttpIntegrationCase
from postgres_support import PostgresBackend
from test_memory_layers import MemoryLayerScenarios


class TestMemoryLayersPostgres(PostgresBackend, MemoryLayerScenarios, HttpIntegrationCase):
    pass
