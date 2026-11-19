"""chg-011 R1 组织租户——PostgreSQL 真库同构验收（场景复用 OrgScenarios）。"""

import unittest

from common import HttpIntegrationCase
from postgres_support import PostgresBackend
from test_org import OrgScenarios


class TestOrgPostgres(PostgresBackend, OrgScenarios, HttpIntegrationCase):
    """真实 Docker PG（MM_TEST_POSTGRES_DSN 或临时容器）；本沙箱无 registry 时由 CI 验收。"""


if __name__ == "__main__":
    unittest.main()
