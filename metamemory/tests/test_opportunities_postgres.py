"""Real PostgreSQL repeat of opportunity scenarios; import only the scenario mixin."""

from common import HttpIntegrationCase
from postgres_support import PostgresBackend
from test_opportunities import OpportunityScenarios


class TestOpportunitiesPostgres(PostgresBackend, OpportunityScenarios, HttpIntegrationCase):
    pass
