"""Same private followup scenarios on actual PostgreSQL, without imported Test classes."""

from common import HttpIntegrationCase
from postgres_support import PostgresBackend
from test_followups import FollowupScenarios


class TestFollowupsPostgres(PostgresBackend, FollowupScenarios, HttpIntegrationCase):
    pass
