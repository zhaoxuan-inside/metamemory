"""Repeat the same account contract against a real PostgreSQL service, without imported Test classes."""

from common import HttpIntegrationCase
from postgres_support import PostgresBackend
from test_accounts import AccountScenarios


class TestAccountsPostgres(PostgresBackend, AccountScenarios, HttpIntegrationCase):
    pass
