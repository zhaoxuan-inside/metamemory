

<!-- hs-output:G1.O2:start -->
## 实现过程中的针对性验证

适用范围：metamemory 公开信息的默认用途规则

### 小步变更分别运行了什么检查，观察到什么行为和副作用？

最近一次完整受管运行收集241项测试，其中238通过、3项真实网关测试因未配置而明确跳过；质量组曾因测试Receiver空日志覆盖失败，移除覆盖并修正导入排序后，实际重跑相同quality命令已退出0，记录在layer-review.md。当前文档同步后仍须由最后一次完整run全部退出0才能提交；包括32项SQLite/PostgreSQL分层测试。真实Chrome15组闭环通过，含普通原文摄取、权限、画像生命周期、错误清理与手机布局。质量审计/lint/JS语法通过；wheel真实构建并核对策略和两套schema字节等于源。最终文档同步后的验证仍由本交付的最后一次run/submit固定。检查日志：layers → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/0.log；layers-pg-a → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/1.log；layers-pg-b → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/2.log；social → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/3.log；social-pg → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/4.log；console → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/5.log；api-clients → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/6.log；core-a → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/7.log；core-b → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/8.log；postgres → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/9.log；release-mcp → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/10.log；release-identity → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/11.log；processes → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/12.log；browser → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/13.log；quality → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/14.log；artifact → hs-dev/execution/evidence/d-2ebf0a22f4e74ba7/run-a956b504814e4b6d/15.log

状态：supported；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final, layer-proof-0, layer-proof-1, layer-proof-2, layer-proof-3, layer-proof-4, layer-proof-5, layer-proof-6, layer-proof-7, layer-proof-8, layer-proof-9, layer-proof-10, layer-proof-11, layer-proof-12, layer-proof-13, layer-proof-14, layer-proof-15

### 失败属于目标缺陷、既有问题、测试错误还是环境，证据对应哪个修订？

诊断保留：新测试context命名被fixture遮盖、NDJSON被误解析、版本冲突返回码、旧共享断言不符合新用户决定、低ceiling来源越权、缓存/混合模型来源缺陷均已分别处理。早期全套运行跨恢复窗口导致schema临时不存在，不能算同版验收；缓存改写引起工具拒绝后按rollback/replan恢复。曾有受管lint失败，按产品根目录修正导入后复验；最终出站复核还发现Webhook整包外发旁路，补上3项真实HTTP测试并修复新旧队列出站；两组超过工具30秒上限，保留124结果，再拆分相同全部用例，未删断言或减少分母。

<details>
<summary>原始诊断日志（保留失败，不作为最终同版验收）</summary>


### layer-browser-first.log

SHA256: 0503da86d397eadfc1ce37cde2f40c2a61f3bf767ed8c308b28c114f10a09b96

```text
node:internal/modules/run_main:123
    triggerUncaughtException(
    ^

AssertionError [ERR_ASSERTION]: Supply the actual Python interpreter and an external work directory
    at file:///Share/Common/code/metamemory/metamemory/tools/check-social-browser.mjs:9:1
    at ModuleJob.run (node:internal/modules/esm/module_job:343:25)
    at async onImport.tracePromise.__proto__ (node:internal/modules/esm/loader:665:26)
    at async asyncRunEntryPointWithESMLoader (node:internal/modules/run_main:117:5) {
  generatedMessage: false,
  code: 'ERR_ASSERTION',
  actual: undefined,
  expected: true,
  operator: '==',
  diff: 'simple'
}

Node.js v22.22.1

```

### layer-complete-policy.log

SHA256: 4958fffd225eee4c715bcdbc6e01b2ec7ee2a783d2da02b6e45149d74382e864

```text
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayers.test_default_sensitive_owner_human_and_agent_matrix) ... ok
test_entry_sensitivity_raise_closes_factual_raw_episode_and_worker_egress (test_memory_layers.TestMemoryLayers.test_entry_sensitivity_raise_closes_factual_raw_episode_and_worker_egress) ... ok
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayers.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ok
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayers.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ok
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayers.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ok
test_profile_contacts_requires_current_relationship (test_memory_layers.TestMemoryLayers.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayers.test_profile_draft_public_enable_and_disable) ... ok
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayers.test_profile_stale_revision_cannot_overwrite_newer_choice) ... ok
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers.TestMemoryLayers.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayers.test_revoking_credential_invalidates_existing_sensitive_permission) ... ok
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayers.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ok
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers.TestMemoryLayers.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers.TestMemoryLayers.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_sensitive_read_grant_does_not_authorize_any_model_http_egress (test_memory_layers.TestMemoryLayers.test_sensitive_read_grant_does_not_authorize_any_model_http_egress) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_correction_invalidates_previously_published_profile) ... ok
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_hard_delete_invalidates_previously_published_profile) ... ok
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers_postgres.TestMemoryLayersPostgres.test_default_sensitive_owner_human_and_agent_matrix) ... ok
test_entry_sensitivity_raise_closes_factual_raw_episode_and_worker_egress (test_memory_layers_postgres.TestMemoryLayersPostgres.test_entry_sensitivity_raise_closes_factual_raw_episode_and_worker_egress) ... ok
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers_postgres.TestMemoryLayersPostgres.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ok
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers_postgres.TestMemoryLayersPostgres.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ok
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers_postgres.TestMemoryLayersPostgres.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ok
test_profile_contacts_requires_current_relationship (test_memory_layers_postgres.TestMemoryLayersPostgres.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers_postgres.TestMemoryLayersPostgres.test_profile_draft_public_enable_and_disable) ... ok
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers_postgres.TestMemoryLayersPostgres.test_profile_stale_revision_cannot_overwrite_newer_choice) ... ok
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers_postgres.TestMemoryLayersPostgres.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers_postgres.TestMemoryLayersPostgres.test_revoking_credential_invalidates_existing_sensitive_permission) ... ok
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers_postgres.TestMemoryLayersPostgres.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ok
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers_postgres.TestMemoryLayersPostgres.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers_postgres.TestMemoryLayersPostgres.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_sensitive_read_grant_does_not_authorize_any_model_http_egress (test_memory_layers_postgres.TestMemoryLayersPostgres.test_sensitive_read_grant_does_not_authorize_any_model_http_egress) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers_postgres.TestMemoryLayersPostgres.test_source_correction_invalidates_previously_published_profile) ... ok
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers_postgres.TestMemoryLayersPostgres.test_source_hard_delete_invalidates_previously_published_profile) ... ok

----------------------------------------------------------------------
Ran 32 tests in 36.823s

OK

```

### layer-lint-first.log

SHA256: b86940e61a5231a4dcf3c8df85a0445407b88a6e4df43098bc049257f594a02e

```text
E501 Line too long (133 > 120)
  --> metamemory/api/mcp.py:23:121
   |
21 |         verb, payload = (
22 |             "add",
23 |             {"event": {**args, "actor": _identity(composition, headers)["owner_actor"] or _identity(composition, headers)["actor"]}},
   |                                                                                                                         ^^^^^^^^^^^^^
24 |         )
25 |     elif name in ("memory.search", "memory.context"):
   |

E501 Line too long (129 > 120)
  --> metamemory/api/oauth.py:37:121
   |
35 | ) -> dict:
36 |     """资源所有者同意：签发一次性授权码（挑战绑定 + 租户绑定）。"""
37 |     if identity.get("principal_kind", "human") != "human" or identity.get("owner_actor", identity["actor"]) != identity["actor"]:
   |                                                                                                                         ^^^^^^^^^
38 |         raise OAuthError("Only the human owner may delegate an agent")
39 |     if challenge_method != "S256":
   |

I001 [*] Import block is un-sorted or un-formatted
  --> metamemory/bootstrap.py:16:1
   |
15 |   # 注册核心层步骤（import 即注册：unified_method 装饰器副作用）
16 | / from metamemory.ingest import (  # noqa: F401,E402
17 | |     consolidate,
18 | |     embedding,
19 | |     entity,
20 | |     extract,
21 | |     fastpath,
22 | |     nlp,
23 | |     organize,
24 | |     steps,
25 | | )
26 | | from metamemory.protocol import arbiter, facade, governance, intents  # noqa: F401,E402
27 | | from metamemory.protocol.audit import AuditLog  # noqa: E402
28 | | from metamemory.protocol.authorization import AuthzRegistry  # noqa: E402
29 | | from metamemory.protocol.facade import protocol_add, protocol_search  # noqa: E402
30 | | from metamemory.protocol.metering import MeteringLedger  # noqa: E402
31 | | from metamemory.query import express, fusion, recall  # noqa: F401,E402
32 | | from metamemory_framework.adapters.inference import load_provider
33 | | from metamemory_framework.container.types import Evolution
34 | | from metamemory_framework.engine.executor import GraphExecutor
35 | | from metamemory_framework.engine.graph import pipeline_from_dict, validate_graph
36 | | from metamemory_framework.observe.metrics import MetricsImpl
37 | | from metamemory_framework.registry.registry import REGISTRY
38 | | from metamemory_framework.resources import asset_path
39 | | from metamemory_framework.stores.fallbacks import cosine_top_k  # noqa: F401  注册算法步骤
40 | |
41 | | from metamemory.config import MetaMemoryConfig, load_config, validate_data_dir  # noqa: E402
   | |______________________________________________________________________________^
42 |
43 |   FLOWS_DIR = asset_path("flows/core")
   |
help: Organize imports
   |
15 | # 注册核心层步骤（import 即注册：unified_method 装饰器副作用）
16 + from metamemory.config import MetaMemoryConfig, load_config, validate_data_dir  # noqa: E402
17 | from metamemory.ingest import (  # noqa: F401,E402
--------------------------------------------------------------------------------
40 | from metamemory_framework.stores.fallbacks import cosine_top_k  # noqa: F401  注册算法步骤
   -
   - from metamemory.config import MetaMemoryConfig, load_config, validate_data_dir  # noqa: E402
41 |
   |

I001 [*] Import block is un-sorted or un-formatted
   --> metamemory/bootstrap.py:357:9
    |
355 |                   worker.join(timeout=1)
356 |               return
357 | /         import uvicorn
358 | |         from api.app import create_app
359 | |         from api.runtime import ServiceServer
    | |_____________________________________________^
360 |
361 |           app = create_app(composition)
    |
help: Organize imports
    |
357 |         import uvicorn
358 +
359 |         from api.app import create_app
    |

I001 [*] Import block is un-sorted or un-formatted
   --> metamemory/src/metamemory/protocol/facade.py:216:5
    |
214 |       )
215 |       # 从数据库重新读取可读集合：撤回/删除/降档在长时模型调用期间发生也不再出站。
216 | /     from .access import scope_for, external_view, is_owner
217 | |     from ..domain.search import SearchRepository
218 | |     from ..query.recall import _candidate
    | |_________________________________________^
219 |
220 |       repo = SearchRepository(context.deps["store"], scope_for(context, tenant, input["scope"], input["purpose"]))
    |
help: Organize imports
    |
215 |     # 从数据库重新读取可读集合：撤回/删除/降档在长时模型调用期间发生也不再出站。
    -     from .access import scope_for, external_view, is_owner
216 |     from ..domain.search import SearchRepository
217 |     from ..query.recall import _candidate
218 +     from .access import external_view, is_owner, scope_for
219 |
    |

E501 Line too long (123 > 120)
   --> metamemory/src/metamemory/protocol/governance.py:233:121
    |
231 |                 params={
232 |                     "item_id": published_ref,
233 |                     "_identity": __import__("metamemory.protocol.access",fromlist=["principal"]).principal(context,tenant),
    |                                                                                                                         ^^^
234 |                 },
235 |                 tenant_id=tenant.tenant_id,
    |

I001 [*] Import block is un-sorted or un-formatted
   --> metamemory/src/metamemory/protocol/governance.py:536:5
    |
535 | def _owner_human(context, tenant, entry):
536 |     from .access import principal, is_owner
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
537 |
538 |     return principal(context, tenant)["principal_kind"] == "human" and is_owner(context, tenant, entry)
    |
help: Organize imports
    |
535 | def _owner_human(context, tenant, entry):
    -     from .access import principal, is_owner
536 +     from .access import is_owner, principal
537 |
    |

I001 [*] Import block is un-sorted or un-formatted
  --> metamemory/src/metamemory/query/recall.py:8:1
   |
 6 |   """
 7 |
 8 | / from __future__ import annotations
 9 | |
10 | | import re
11 | | import time
12 | |
13 | | from metamemory_framework.container.signature import unified_method
14 | |
15 | | from ..config import config_section
16 | | from ..domain.models import MemoryEntry
17 | | from ..protocol.access import scope_for
18 | | from ..domain.search import SearchRepository
   | |____________________________________________^
19 |
20 |   CJK_RUN = re.compile(r"([\u4e00-\u9fa5]+)|([a-z0-9_]+)")
   |
help: Organize imports
   |
16 | from ..domain.models import MemoryEntry
17 + from ..domain.search import SearchRepository
18 | from ..protocol.access import scope_for
   - from ..domain.search import SearchRepository
19 |
   |

E501 Line too long (121 > 120)
  --> metamemory/src/metamemory_framework/security/keys.py:49:121
   |
47 |             raise ValueError("Human credentials identify their owner; delegated agents require agent role")
48 |         with self.db.transaction():
49 |             return self._create(tenant_id, domain_id, actor, note, role, visibility_ceiling, owner_actor, principal_kind)
   |                                                                                                                         ^
50 |
51 |     def _create(self, tenant_id, domain_id, actor, note, role, visibility_ceiling, owner_actor, principal_kind):
   |

E501 Line too long (121 > 120)
   --> metamemory/src/metamemory_framework/security/keys.py:113:121
    |
111 |             "c.owner_actor,c.principal_kind FROM api_keys k LEFT JOIN credential_owners c "
112 |             "ON c.credential_id=k.key_hash WHERE k.tenant_id=? AND k.domain_id=? "
113 |             "AND (c.owner_actor=? OR (c.credential_id IS NULL AND k.role!='agent' AND k.actor=?)) ORDER BY k.created_at",
    |                                                                                                                         ^
114 |             (tenant_id, domain_id, owner_actor, owner_actor))]
    |

E501 Line too long (136 > 120)
   --> metamemory/src/metamemory_framework/security/keys.py:122:121
    |
120 | …id=? AND domain_id=? AND "
121 | ….credential_id=api_keys.key_hash AND c.owner_actor=?) "
122 | …CT 1 FROM credential_owners c WHERE c.credential_id=api_keys.key_hash)))",
    |                                                            ^^^^^^^^^^^^^^^^
123 | …r)).rowcount)
    |

I001 [*] Import block is un-sorted or un-formatted
   --> metamemory/tests/common.py:111:13
    |
110 |           try:
111 | /             import uvicorn
112 | |             from api.app import create_app
    | |__________________________________________^
113 |           except ImportError:
114 |               self.skipTest("真实 HTTP 测试需要 api 可选依赖")
    |
help: Organize imports
    |
111 |             import uvicorn
112 +
113 |             from api.app import create_app
    |

I001 [*] Import block is un-sorted or un-formatted
 --> metamemory/tests/test_arbiter.py:3:1
  |
1 |   """T-011：VisionArbiter——粗筛/精裁/目的闸/唯一裁决入口（US-5/6/7）。"""
2 |
3 | / import unittest
4 | | from dataclasses import replace
5 | |
6 | | from common import IntegrationCase, make_session
7 | | from metamemory.protocol.arbiter import arbiter_decide, coarse_filter, fine_check, purpose_gate
  | |_______________________________________________________________________________________________^
help: Organize imports
  |
6 | from common import IntegrationCase, make_session
7 +
8 | from metamemory.protocol.arbiter import arbiter_decide, coarse_filter, fine_check, purpose_gate
  |

I001 [*] Import block is un-sorted or un-formatted
 --> metamemory/tests/test_boundary_gaps.py:3:1
  |
1 |   """对外授权与真实部署边界。"""
2 |
3 | / import base64
4 | | import hashlib
5 | |
6 | | from api.oauth import OAuthError, exchange_token, issue_authorization_code
7 | | from common import IntegrationCase
  | |__________________________________^
help: Organize imports
   |
5  |
   - from api.oauth import OAuthError, exchange_token, issue_authorization_code
6  | from common import IntegrationCase
7  |
8  + from api.oauth import OAuthError, exchange_token, issue_authorization_code
9  +
10 |
   |

I001 [*] Import block is un-sorted or un-formatted
 --> metamemory/tests/test_client.py:3:1
  |
1 |   """客户端实际 HTTP、持久重试和源文件采集；无网络/存储替身。"""
2 |
3 | / from pathlib import Path
4 | |
5 | | from common import REPO_ROOT, HttpIntegrationCase
6 | | from metamemory_client.capture import capture, file_event, hook
7 | | from metamemory_client.config import ClientConfig
8 | | from metamemory_client.http import MemoryClient
9 | | from metamemory_client.outbox import CaptureOutbox
  | |__________________________________________________^
help: Organize imports
  |
5 | from common import REPO_ROOT, HttpIntegrationCase
6 +
7 | from metamemory_client.capture import capture, file_event, hook
  |

I001 [*] Import block is un-sorted or un-formatted
 --> metamemory/tests/test_dispatch.py:3:1
  |
1 |   """持久任务队列、租约、恢复和实际通知总线。"""
2 |
3 | / from common import IntegrationCase
4 | | from metamemory_framework.engine.executor import GraphExecutor
  | |______________________________________________________________^
help: Organize imports
  |
3 | from common import IntegrationCase
4 +
5 | from metamemory_framework.engine.executor import GraphExecutor
  |

I001 [*] Import block is un-sorted or un-formatted
 --> metamemory/tests/test_governance.py:3:1
  |
1 |   """写侧治理测试使用真实仓储、签名器、审计和计量。"""
2 |
3 | / from common import IntegrationCase
4 | | from metamemory.protocol import governance
  | |__________________________________________^
help: Organize imports
  |
3 | from common import IntegrationCase
4 +
5 | from metamemory.protocol import governance
  |

I001 [*] Import block is un-sorted or un-formatted
  --> metamemory/tests/test_memory_layers.py:6:1
   |
 4 |   """
 5 |
 6 | / import hashlib
 7 | | import json
 8 | | import time
 9 | | from dataclasses import replace
10 | |
11 | | from common import HttpIntegrationCase
12 | | from metamemory.domain.models import PublishedItem
13 | | from postgres_support import PostgresBackend
   | |____________________________________________^
help: Organize imports
   |
11 | from common import HttpIntegrationCase
   - from metamemory.domain.models import PublishedItem
12 | from postgres_support import PostgresBackend
13 |
14 + from metamemory.domain.models import PublishedItem
15 +
16 |
   |

E902 No such file or directory (os error 2)
--> metamemory/tests/test_memory_layers_postgres.py:1:1

I001 [*] Import block is un-sorted or un-formatted
  --> metamemory/tests/test_production.py:3:1
   |
 1 |   """生产阻塞回归：真实数据库约束/事务、独立连接和 TCP HTTP；没有替身。"""
 2 |
 3 | / import sqlite3
 4 | | import threading
 5 | | import time
 6 | | from dataclasses import replace
 7 | |
 8 | | import bootstrap
 9 | | from common import HttpIntegrationCase, IntegrationCase
10 | | from metamemory.domain.models import AssociationEdge, PublishedItem
11 | | from metamemory.protocol.governance import manage_forget
12 | | from metamemory.query.recall import query_recall
13 | | from metamemory_framework.container.types import Evolution
14 | | from metamemory_framework.security.context import make_tenant
15 | | from metamemory_framework.stores.sqlite_impl import LeaseLost
   | |_____________________________________________________________^
help: Organize imports
   |
7  |
   - import bootstrap
8  | from common import HttpIntegrationCase, IntegrationCase
9  +
10 + import bootstrap
11 | from metamemory.domain.models import AssociationEdge, PublishedItem
   |

I001 [*] Import block is un-sorted or un-formatted
 --> metamemory/tests/test_query.py:3:1
  |
1 |   """T-016：查询读路径——五路召回/RRF 融合/预算组装（C-G：rerank 可降档）。"""
2 |
3 | / import unittest
4 | |
5 | | from common import make_session
6 | | from metamemory.query.express import budget_pack
7 | | from metamemory.query.fusion import rrf_fuse
8 | | from metamemory.query.recall import query_recall
  | |________________________________________________^
help: Organize imports
  |
5 | from common import make_session
6 +
7 | from metamemory.query.express import budget_pack
  |

I001 [*] Import block is un-sorted or un-formatted
  --> metamemory/tests/test_social_postgres.py:10:1
   |
 9 |   # isort: split
10 | / import bootstrap
11 | | import psycopg
12 | | import test_social
13 | | from api.app import call_protocol
14 | | from metamemory.config import MetaMemoryConfig
15 | | from postgres_support import PostgresBackend
   | |____________________________________________^
help: Organize imports
   |
9  | # isort: split
   - import bootstrap
10 | import psycopg
11 | import test_social
12 + from postgres_support import PostgresBackend
13 +
14 + import bootstrap
15 | from api.app import call_protocol
16 | from metamemory.config import MetaMemoryConfig
   - from postgres_support import PostgresBackend
17 |
   |

Found 22 errors.
[*] 15 fixable with `--fix`.

```

### layer-regression-first.log

SHA256: 844cecf1b0c4d976c9ad3f018611112484bf58119bf8de21481d4916847576f2

```text
test_actual_authentication_and_reader_scope (test_api.TestApi.test_actual_authentication_and_reader_scope) ... ok
test_add_accepts_and_persists_original (test_api.TestApi.test_add_accepts_and_persists_original) ... ok
test_invalid_input_is_rejected (test_api.TestApi.test_invalid_input_is_rejected) ... ok
test_mcp_lists_actual_tools (test_api.TestApi.test_mcp_lists_actual_tools) ... ok
test_search_and_metrics_use_same_runtime (test_api.TestApi.test_search_and_metrics_use_same_runtime) ... ok
test_single_entry_and_history_use_owner_identity (test_api.TestApi.test_single_entry_and_history_use_owner_identity) ... ok
test_end_to_end_three_stages (test_arbiter.TestArbiterDecide.test_end_to_end_three_stages) ... FAIL
test_authz_bridges_cross_tenant (test_arbiter.TestCoarseFilter.test_authz_bridges_cross_tenant) ... ok
test_cross_tenant_l1_blocked (test_arbiter.TestCoarseFilter.test_cross_tenant_l1_blocked) ... ok
test_cross_tenant_published_l4_allowed (test_arbiter.TestCoarseFilter.test_cross_tenant_published_l4_allowed)
network/public 面：已发布开放条目可达；self 面不混入（ADR 15 三重面）。 ... ok
test_public_scope_only_published (test_arbiter.TestCoarseFilter.test_public_scope_only_published)
public 面：仅已发布条目（本租户未发布条目也不入公共面）。 ... ok
test_same_tenant_allowed (test_arbiter.TestCoarseFilter.test_same_tenant_allowed) ... ok
test_injected_suspect_forced_l1 (test_arbiter.TestFineCheck.test_injected_suspect_forced_l1) ... ok
test_l1_stays_in_domain (test_arbiter.TestFineCheck.test_l1_stays_in_domain) ... ok
test_revoked_denied (test_arbiter.TestFineCheck.test_revoked_denied) ... ok
test_l4_requires_purpose (test_arbiter.TestPurposeGate.test_l4_requires_purpose) ... ok
test_purpose_match_allowed (test_arbiter.TestPurposeGate.test_purpose_match_allowed) ... ok
test_purpose_mismatch_blocked (test_arbiter.TestPurposeGate.test_purpose_mismatch_blocked) ... ok
test_bound_flow_version_missing_is_rejected (test_bootstrap.TestComposition.test_bound_flow_version_missing_is_rejected) ... ok
test_empty_store_and_valid_flows (test_bootstrap.TestComposition.test_empty_store_and_valid_flows) ... ok
test_no_unrequested_source_writes (test_bootstrap.TestComposition.test_no_unrequested_source_writes) ... ok
test_only_installed_profile_can_start (test_bootstrap.TestComposition.test_only_installed_profile_can_start) ... ok
test_pkce_issues_real_key_and_rejects_code_reuse (test_boundary_gaps.TestOAuth.test_pkce_issues_real_key_and_rejects_code_reuse) ... ok
test_document_roundtrip_and_version_isolation (test_cache.TestCache.test_document_roundtrip_and_version_isolation) ... ok
test_actual_file_capture_wait_and_recall (test_client.TestMemoryClient.test_actual_file_capture_wait_and_recall) ... ok
test_database_fault_queues_then_replays_real_capture (test_client.TestMemoryClient.test_database_fault_queues_then_replays_real_capture) ... ok
test_prompt_hook_retrieves_actual_memory (test_client.TestMemoryClient.test_prompt_hook_retrieves_actual_memory) ... ok
test_secret_files_are_not_captured (test_client.TestMemoryClient.test_secret_files_are_not_captured) ... ok
test_explicit_missing_file_is_not_ignored (test_config.TestConfigurationBoundaries.test_explicit_missing_file_is_not_ignored) ... ok
test_mandatory_governance_cannot_be_disabled (test_config.TestConfigurationBoundaries.test_mandatory_governance_cannot_be_disabled) ... ok
test_numeric_credential_remains_a_string (test_config.TestConfigurationBoundaries.test_numeric_credential_remains_a_string) ... ok
test_source_and_configuration_cannot_be_data_directories (test_config.TestConfigurationBoundaries.test_source_and_configuration_cannot_be_data_directories) ... ok
test_unknown_configuration_does_not_silently_disappear (test_config.TestConfigurationBoundaries.test_unknown_configuration_does_not_silently_disappear) ... ok
test_documented_defaults (test_config.TestDefaults.test_documented_defaults) ... ok
test_invalid_profile_rejected (test_config.TestDefaults.test_invalid_profile_rejected) ... ok
test_to_dict_roundtrip (test_config.TestDefaults.test_to_dict_roundtrip) ... ok
test_env_override (test_config.TestLoadConfig.test_env_override) ... ok
test_json_file (test_config.TestLoadConfig.test_json_file) ... ok
test_authentication_required_and_static_page_has_login (test_console.TestConsole.test_authentication_required_and_static_page_has_login) ... ok
test_config_cannot_claim_hot_applied (test_console.TestConsole.test_config_cannot_claim_hot_applied) ... ok
test_state_uses_api_database_and_redacts_credentials (test_console.TestConsole.test_state_uses_api_database_and_redacts_credentials) ... ERROR
test_write_is_accepted_then_processed_by_real_worker (test_console.TestConsole.test_write_is_accepted_then_processed_by_real_worker) ... ok
test_abstain_cannot_be_retried (test_container.TestContainer.test_abstain_cannot_be_retried) ... ok
test_contract_failure_goes_to_review (test_container.TestContainer.test_contract_failure_goes_to_review) ... ok
test_missing_step_fails (test_container.TestContainer.test_missing_step_fails) ... ok
test_real_dependency_failure_has_no_fabricated_result (test_container.TestContainer.test_real_dependency_failure_has_no_fabricated_result) ... ok
test_real_normalization_step (test_container.TestContainer.test_real_normalization_step) ... ok
test_active_lease_cannot_be_stolen_on_restore (test_dispatch.TestDispatch.test_active_lease_cannot_be_stolen_on_restore) ... ok
test_journal_restores_real_recompute (test_dispatch.TestDispatch.test_journal_restores_real_recompute) ... ok
test_outbox_replay_delivers_to_real_bus (test_dispatch.TestDispatch.test_outbox_replay_delivers_to_real_bus) ... ok
test_scheduler_enqueues_with_owning_identity (test_dispatch.TestDispatch.test_scheduler_enqueues_with_owning_identity) ... ERROR
test_task_queue_claim_ack (test_dispatch.TestDispatch.test_task_queue_claim_ack) ... ok
test_worker_stops_and_joins (test_dispatch.TestDispatch.test_worker_stops_and_joins) ... ok
test_find_entries_by_predicate (test_domain.TestBitemporalSupersede.test_find_entries_by_predicate) ... ok
test_supersede_closes_old_and_links (test_domain.TestBitemporalSupersede.test_supersede_closes_old_and_links) ... ok
test_content_hash_stable (test_domain.TestEpisode.test_content_hash_stable) ... ok
test_store_uri_index (test_domain.TestEpisode.test_store_uri_index) ... ok
test_all_flows_load_and_validate (test_flows.TestFlows.test_all_flows_load_and_validate) ... ok
test_contract_sample_shape (test_flows.TestFlows.test_contract_sample_shape) ... ok
test_ingest_steps_registered (test_flows.TestFlows.test_ingest_steps_registered) ... ok
test_registry_categories_complete (test_flows.TestFlows.test_registry_categories_complete) ... ok
test_validate_contract_with_assertor (test_flows.TestFlows.test_validate_contract_with_assertor) ... ok
test_authorization_grant_revoke_is_persisted (test_governance.TestGovernance.test_authorization_grant_revoke_is_persisted) ... FAIL
test_correct_supersedes_without_erasing_history (test_governance.TestGovernance.test_correct_supersedes_without_erasing_history) ... ok
test_forget_removes_real_index_and_survives_reopen (test_governance.TestGovernance.test_forget_removes_real_index_and_survives_reopen) ... ok
test_unrecomputed_stale_cannot_be_cleared (test_governance.TestGovernance.test_unrecomputed_stale_cannot_be_cleared) ... ok
test_visibility_requires_valid_confirmation_after_restart (test_governance.TestGovernance.test_visibility_requires_valid_confirmation_after_restart) ... ok
test_core_graphs_validate (test_graph.TestGraph.test_core_graphs_validate) ... ok
test_default_cannot_hide_failure (test_graph.TestGraph.test_default_cannot_hide_failure) ... ok
test_loop_limit_fails_with_real_normalizer (test_graph.TestGraph.test_loop_limit_fails_with_real_normalizer) ... ok
test_missing_reference_rejected (test_graph.TestGraph.test_missing_reference_rejected) ... ok
test_no_gateway_task_fails_before_organize (test_graph.TestGraph.test_no_gateway_task_fails_before_organize) ... ok
test_real_recompute_loop_completes_empty_queue (test_graph.TestGraph.test_real_recompute_loop_completes_empty_queue) ... ok
test_task_ids_survive_engine_recreation (test_graph.TestGraph.test_task_ids_survive_engine_recreation) ... ok
test_config_controls_worthiness_and_injection_detection (test_ingest.TestIngest.test_config_controls_worthiness_and_injection_detection) ... ok
test_nli_parser_rejects_unknown_confidence (test_ingest.TestIngest.test_nli_parser_rejects_unknown_confidence) ... ok
test_quote_must_match_completely (test_ingest.TestIngest.test_quote_must_match_completely) ... ok
test_real_config_changes_segmentation_version (test_ingest.TestIngest.test_real_config_changes_segmentation_version) ... ok
test_whitespace_and_offsets_remain_original (test_ingest.TestIngest.test_whitespace_and_offsets_remain_original) ... ok
test_actual_embeddings_when_configured (test_m2.TestRealGateway.test_actual_embeddings_when_configured) ... skipped '真实模型测试未执行：设置 MM_RUN_GATEWAY_TESTS=1 并配置可用网关'
test_gateway_extracts_anchored_document_and_uses_cache (test_m2.TestRealGateway.test_gateway_extracts_anchored_document_and_uses_cache) ... skipped '真实模型测试未执行：设置 MM_RUN_GATEWAY_TESTS=1 并配置可用网关'
test_nli_on_actual_project_statement (test_m2.TestRealGateway.test_nli_on_actual_project_statement) ... skipped '真实模型测试未执行：设置 MM_RUN_GATEWAY_TESTS=1 并配置可用网关'
test_judgment_step_requires_confidence (test_mapper.TestAssertFields.test_judgment_step_requires_confidence) ... ok
test_missing_confidence_violation (test_mapper.TestAssertFields.test_missing_confidence_violation) ... ok
test_range_assertion (test_mapper.TestAssertFields.test_range_assertion) ... ok
test_extract_missing_required_raises (test_mapper.TestExtractFlatten.test_extract_missing_required_raises) ... ok
test_extract_with_default_and_type (test_mapper.TestExtractFlatten.test_extract_with_default_and_type) ... ok
test_flatten_writes_output_map (test_mapper.TestExtractFlatten.test_flatten_writes_output_map) ... ok
test_invalid_path_rejected (test_mapper.TestResolvePath.test_invalid_path_rejected) ... ok
test_missing (test_mapper.TestResolvePath.test_missing) ... ok
test_nested_path (test_mapper.TestResolvePath.test_nested_path) ... ok
test_wildcard_array (test_mapper.TestResolvePath.test_wildcard_array) ... ok
test_mcp_validates_origin_and_authentication (test_mcp_sdk.TestMcpSdk.test_mcp_validates_origin_and_authentication) ... WARNING:mcp.server.transport_security:Invalid Origin header: https://untrusted.invalid
ok
test_reader_discovers_only_read_tools (test_mcp_sdk.TestMcpSdk.test_reader_discovers_only_read_tools) ... ok
test_stdio_actual_client_and_http_bridge (test_mcp_sdk.TestMcpSdk.test_stdio_actual_client_and_http_bridge) ... ok
test_streamable_http_actual_client (test_mcp_sdk.TestMcpSdk.test_streamable_http_actual_client) ... ok
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayers.test_default_sensitive_owner_human_and_agent_matrix) ... ok
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayers.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ok
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayers.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ERROR
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayers.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ok
test_profile_contacts_requires_current_relationship (test_memory_layers.TestMemoryLayers.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayers.test_profile_draft_public_enable_and_disable) ... ok
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayers.test_profile_stale_revision_cannot_overwrite_newer_choice) ... ok
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers.TestMemoryLayers.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayers.test_revoking_credential_invalidates_existing_sensitive_permission) ... ok
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayers.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ok
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers.TestMemoryLayers.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers.TestMemoryLayers.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_sensitive_read_grant_does_not_authorize_any_model_http_egress (test_memory_layers.TestMemoryLayers.test_sensitive_read_grant_does_not_authorize_any_model_http_egress) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_correction_invalidates_previously_published_profile) ... ok
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_hard_delete_invalidates_previously_published_profile) ... ok
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayersPostgres.test_default_sensitive_owner_human_and_agent_matrix) ... ok
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayersPostgres.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ok
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayersPostgres.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ERROR
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayersPostgres.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ok
test_profile_contacts_requires_current_relationship (test_memory_layers.TestMemoryLayersPostgres.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayersPostgres.test_profile_draft_public_enable_and_disable) ... ok
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayersPostgres.test_profile_stale_revision_cannot_overwrite_newer_choice) ... ok
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers.TestMemoryLayersPostgres.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayersPostgres.test_revoking_credential_invalidates_existing_sensitive_permission) ... ok
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ok
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_sensitive_read_grant_does_not_authorize_any_model_http_egress (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_read_grant_does_not_authorize_any_model_http_egress) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_correction_invalidates_previously_published_profile) ... ok
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_hard_delete_invalidates_previously_published_profile) ... ok
test_auto_mode_produces_anchored_memory_without_gateway (test_nlp.TestNlp.test_auto_mode_produces_anchored_memory_without_gateway) ... ok
test_explicit_modes_and_invalid_configuration (test_nlp.TestNlp.test_explicit_modes_and_invalid_configuration) ... ok
test_two_actual_documents_link_by_keywords_without_crossing_domain (test_nlp.TestNlp.test_two_actual_documents_link_by_keywords_without_crossing_domain) ... ok
test_entity_edges_survive_cleanup (test_p1_gaps.TestDataBoundaries.test_entity_edges_survive_cleanup) ... ok
test_pattern_requires_independent_contexts (test_p1_gaps.TestDataBoundaries.test_pattern_requires_independent_contexts) ... ok
test_empty_fold_inventory_has_no_fabricated_score (test_p1_gaps.TestMetricEvidence.test_empty_fold_inventory_has_no_fabricated_score) ... ok
test_concurrent_writes_single_connection (test_persist.TestPersistentStore.test_concurrent_writes_single_connection)
并发写穿（线程池/HTTP handler 场景）：单连接互斥，零锁死零丢失。 ... ok
test_gray_and_hard_forget (test_persist.TestPersistentStore.test_gray_and_hard_forget)
遗忘双轨：gray 降权可恢复；hard 物理删除+级联（唯一真删除）。 ... ok
test_memory_store_uses_same_sql_contract (test_persist.TestPersistentStore.test_memory_store_uses_same_sql_contract)
进程内 MemoryStore 不是运行档数据面：仅单测/纯内存场景（三分离语义锚）。 ... ok
test_restart_roundtrip (test_persist.TestPersistentStore.test_restart_roundtrip)
真源在文件：进程重启（新实例）后全量重建——episodes/segments/entries/edges/authz。 ... ok
test_supersede_persists (test_persist.TestPersistentStore.test_supersede_persists)
更新=关闭旧原子+指针：valid_to/supersedes/边全部写穿。 ... ok
test_touch_entry_persists (test_persist.TestPersistentStore.test_touch_entry_persists)
检索命中重置再巩固锚点：last_recall_at 写穿（数据流不变式⑤）。 ... ok
test_actual_nlp_persists_searches_and_reopens (test_postgres.TestPostgres.test_actual_nlp_persists_searches_and_reopens) ... ok
test_concurrent_acceptance_is_atomic_and_idempotent (test_postgres.TestPostgres.test_concurrent_acceptance_is_atomic_and_idempotent) ... ok
test_nested_rollback_and_stale_lease_rejected (test_postgres.TestPostgres.test_nested_rollback_and_stale_lease_rejected) ... ok
test_no_postgres_dsn_in_task_snapshot_or_console_config (test_postgres.TestPostgres.test_no_postgres_dsn_in_task_snapshot_or_console_config) ... ok
test_pgvector_real_index_scoped_similarity_and_removal (test_postgres.TestPostgres.test_pgvector_real_index_scoped_similarity_and_removal) ... ok
test_cli_processes_accept_process_and_restore_encrypted_original (test_processes.TestSeparateProcesses.test_cli_processes_accept_process_and_restore_encrypted_original) ... ok
test_liveness_and_readiness_reports_unconfigured_gateway (test_production.TestProductionHttp.test_liveness_and_readiness_reports_unconfigured_gateway) ... ok
test_no_key_bootstrap_is_closed (test_production.TestProductionHttp.test_no_key_bootstrap_is_closed) ... ok
test_other_tenant_admin_cannot_read_task_or_sse (test_production.TestProductionHttp.test_other_tenant_admin_cannot_read_task_or_sse) ... ok
test_reader_cannot_write_via_mcp (test_production.TestProductionHttp.test_reader_cannot_write_via_mcp) ... WARNING:mcp.server.lowlevel.server:Tool 'memory.add' not listed, no validation will be performed
ok
test_sse_replays_persistent_events_from_another_composition (test_production.TestProductionHttp.test_sse_replays_persistent_events_from_another_composition) ... ok
test_agent_cannot_declare_active_intent_or_confirm_own_candidate (test_production.TestProductionIdentityBoundaries.test_agent_cannot_declare_active_intent_or_confirm_own_candidate) ... ok
test_same_tenant_other_domain_cannot_read_raw_task_and_confirm_card (test_production.TestProductionIdentityBoundaries.test_same_tenant_other_domain_cannot_read_raw_task_and_confirm_card) ... ok
test_domain_isolation_in_recall_context_and_raw_grep (test_production.TestProductionIsolation.test_domain_isolation_in_recall_context_and_raw_grep) ... ok
test_foreign_candidates_cannot_displace_owner_before_limit (test_production.TestProductionIsolation.test_foreign_candidates_cannot_displace_owner_before_limit) ... ok
test_grant_is_bound_to_issuer_recipient_tenant_and_purpose (test_production.TestProductionIsolation.test_grant_is_bound_to_issuer_recipient_tenant_and_purpose) ... FAIL
test_invalid_deny_rule_fails_closed_before_rerank (test_production.TestProductionIsolation.test_invalid_deny_rule_fails_closed_before_rerank) ... ok
test_l4_search_returns_only_published_projection (test_production.TestProductionIsolation.test_l4_search_returns_only_published_projection) ... FAIL
test_other_tenant_cannot_delete_or_correct_record (test_production.TestProductionIsolation.test_other_tenant_cannot_delete_or_correct_record) ... ok
test_unrelated_issuer_wildcard_grant_cannot_open_other_tenant (test_production.TestProductionIsolation.test_unrelated_issuer_wildcard_grant_cannot_open_other_tenant) ... ok
test_vector_store_reads_other_connection_and_deletion (test_production.TestProductionIsolation.test_vector_store_reads_other_connection_and_deletion) ... ok
test_api_rate_limit_is_shared_by_connections (test_production.TestProductionMigrations.test_api_rate_limit_is_shared_by_connections) ... ok
test_cache_namespaces_separate_tenants_and_models (test_production.TestProductionMigrations.test_cache_namespaces_separate_tenants_and_models) ... ok
test_failed_migration_rolls_back_ddl (test_production.TestProductionMigrations.test_failed_migration_rolls_back_ddl) ... ok
test_migrations_are_idempotent_and_checksum_protected (test_production.TestProductionMigrations.test_migrations_are_idempotent_and_checksum_protected) ... ok
test_key_visibility_ceiling_applies_to_search_and_direct_read (test_production.TestProductionRequestBounds.test_key_visibility_ceiling_applies_to_search_and_direct_read) ... ok
test_large_body_rejected_before_ingest (test_production.TestProductionRequestBounds.test_large_body_rejected_before_ingest) ... ok
test_acceptance_failure_rolls_back_original_task_key_and_outbox (test_production.TestProductionTransactions.test_acceptance_failure_rolls_back_original_task_key_and_outbox) ... ok
test_concurrent_same_source_accepts_once_and_counts_once (test_production.TestProductionTransactions.test_concurrent_same_source_accepts_once_and_counts_once) ... ok
test_expired_worker_cannot_write_after_another_worker_claims (test_production.TestProductionTransactions.test_expired_worker_cannot_write_after_another_worker_claims) ... ok
test_hard_forget_invalidates_derived_and_all_materialized_indexes (test_production.TestProductionTransactions.test_hard_forget_invalidates_derived_and_all_materialized_indexes) ... ok
test_index_failure_rolls_back_entry (test_production.TestProductionTransactions.test_index_failure_rolls_back_entry) ... ok
test_nested_execute_does_not_commit_outer_transaction (test_production.TestProductionTransactions.test_nested_execute_does_not_commit_outer_transaction) ... ok
test_reader_observes_other_connection_update_and_deletion (test_production.TestProductionTransactions.test_reader_observes_other_connection_update_and_deletion) ... ok
test_upsert_preserves_related_rows_and_indexes_once (test_production.TestProductionTransactions.test_upsert_preserves_related_rows_and_indexes_once) ... ok
test_issuance_listing_revocation_and_domain_scoped_audit (test_production_release.TestKeyLifecycle.test_issuance_listing_revocation_and_domain_scoped_audit) ... ok
test_mcp_validates_origin_and_authentication (test_production_release.TestPostgresMcp.test_mcp_validates_origin_and_authentication) ... WARNING:mcp.server.transport_security:Invalid Origin header: https://untrusted.invalid
ok
test_reader_discovers_only_read_tools (test_production_release.TestPostgresMcp.test_reader_discovers_only_read_tools) ... ok
test_stdio_actual_client_and_http_bridge (test_production_release.TestPostgresMcp.test_stdio_actual_client_and_http_bridge) ... ok
test_streamable_http_actual_client (test_production_release.TestPostgresMcp.test_streamable_http_actual_client) ... ok
test_code_can_be_consumed_only_once_concurrently (test_production_release.TestPostgresOAuth.test_code_can_be_consumed_only_once_concurrently) ... ok
test_code_can_be_consumed_only_once_concurrently (test_production_release.TestSQLiteRelease.test_code_can_be_consumed_only_once_concurrently) ... ok
test_export_uses_virtualenv_executable_and_no_inline_credentials (test_production_release.TestSQLiteRelease.test_export_uses_virtualenv_executable_and_no_inline_credentials) ... ok
test_add_is_idempotent_and_snapshots_identity (test_protocol.TestProtocol.test_add_is_idempotent_and_snapshots_identity) ... ok
test_quota_uses_persisted_pending_tasks (test_protocol.TestProtocol.test_quota_uses_persisted_pending_tasks) ... ok
test_search_honors_configured_token_budget (test_protocol.TestProtocol.test_search_honors_configured_token_budget) ... ok
test_stale_is_not_served_as_current (test_protocol.TestProtocol.test_stale_is_not_served_as_current) ... ok
test_all_fit (test_query.TestBudgetPack.test_all_fit) ... ok
test_respects_budget (test_query.TestBudgetPack.test_respects_budget) ... ok
test_empty_store_returns_empty (test_query.TestRecall.test_empty_store_returns_empty) ... ok
test_five_paths_merge (test_query.TestRecall.test_five_paths_merge) ... FAIL
test_custom_k (test_query.TestRrfFuse.test_custom_k) ... ok
test_multi_path_summation (test_query.TestRrfFuse.test_multi_path_summation) ... ok
test_legacy_gcm_format_compatibility (test_security.TestAesGcm.test_legacy_gcm_format_compatibility) ... ok
test_roundtrip_and_tamper_detection (test_security.TestAesGcm.test_roundtrip_and_tamper_detection)
往返一致；篡改密文/标签/AAD 任一项 → InvalidTag（恒时比较防计时侧信道）。 ... ok
test_kek_file_created_with_tight_permissions (test_security.TestDekKek.test_kek_file_created_with_tight_permissions)
KEK 与数据分离：自动生成落 var/keys/kek，权限 0600；env 优先。 ... ok
test_rotated_key_decrypts_after_keystore_recreation (test_security.TestDekKek.test_rotated_key_decrypts_after_keystore_recreation) ... ok
test_rotation_and_lazy_reencrypt (test_security.TestDekKek.test_rotation_and_lazy_reencrypt)
轮转：新版本入历史；旧密文按版本解密（惰性重加密）；写路径即用新版。 ... ok
test_memory_store_is_exempt (test_security.TestEpisodeEncryptionAtRest.test_memory_store_is_exempt)
:memory: 实例无落盘 → 无加密对象（三分离边界，非降级路径）。 ... ok
test_plaintext_never_touches_disk (test_security.TestEpisodeEncryptionAtRest.test_plaintext_never_touches_disk)
原文层加密：落库 content 列为空、真源=密文；重启经 DEK 解密读回。 ... ok
test_audit_failure_rolls_back_relationship_and_revocation (test_social.TestSocial.test_audit_failure_rolls_back_relationship_and_revocation) ... FAIL
test_authorization_expiry_and_intent_update_invalidate_shares (test_social.TestSocial.test_authorization_expiry_and_intent_update_invalidate_shares) ... FAIL
test_candidates_and_private_intents_are_not_implicitly_published (test_social.TestSocial.test_candidates_and_private_intents_are_not_implicitly_published) ... FAIL
test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant (test_social.TestSocial.test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant) ... ok
test_contact_acceptance_is_not_content_permission (test_social.TestSocial.test_contact_acceptance_is_not_content_permission) ... ok
test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter (test_social.TestSocial.test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter) ... ok
test_explicit_purposes_shared_context_and_domain_isolation (test_social.TestSocial.test_explicit_purposes_shared_context_and_domain_isolation) ... FAIL
test_grant_failure_rolls_back_all_purposes (test_social.TestSocial.test_grant_failure_rolls_back_all_purposes) ... FAIL
test_identity_role_and_input_rejections (test_social.TestSocial.test_identity_role_and_input_rejections) ... FAIL
test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social.TestSocial.test_low_ceiling_admin_cannot_share_a_higher_level_intent) ... FAIL
test_relationship_revoke_removes_only_its_own_grants (test_social.TestSocial.test_relationship_revoke_removes_only_its_own_grants) ... FAIL
test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social.TestSocial.test_withdraw_and_repeated_share_are_persistent_and_idempotent) ... FAIL
test_own_intent_list_filters_actor_domain_ceiling_and_pagination (test_social_console.TestSocialConsole.test_own_intent_list_filters_actor_domain_ceiling_and_pagination) ... ok
test_proxy_does_not_offer_arbitrary_backend_paths (test_social_console.TestSocialConsole.test_proxy_does_not_offer_arbitrary_backend_paths) ... ok
test_real_consumer_flow_through_proxy (test_social_console.TestSocialConsole.test_real_consumer_flow_through_proxy) ... ok
test_social_page_static_assets_and_authenticated_identity (test_social_console.TestSocialConsole.test_social_page_static_assets_and_authenticated_identity) ... ok
test_audit_failure_rolls_back_relationship_and_revocation (test_social_postgres.TestSocialPostgres.test_audit_failure_rolls_back_relationship_and_revocation) ... FAIL
test_authorization_expiry_and_intent_update_invalidate_shares (test_social_postgres.TestSocialPostgres.test_authorization_expiry_and_intent_update_invalidate_shares) ... FAIL
test_candidates_and_private_intents_are_not_implicitly_published (test_social_postgres.TestSocialPostgres.test_candidates_and_private_intents_are_not_implicitly_published) ... FAIL
test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant (test_social_postgres.TestSocialPostgres.test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant) ... ok
test_contact_acceptance_is_not_content_permission (test_social_postgres.TestSocialPostgres.test_contact_acceptance_is_not_content_permission) ... ok
test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter (test_social_postgres.TestSocialPostgres.test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter) ... ok
test_explicit_purposes_shared_context_and_domain_isolation (test_social_postgres.TestSocialPostgres.test_explicit_purposes_shared_context_and_domain_isolation) ... FAIL
test_grant_failure_rolls_back_all_purposes (test_social_postgres.TestSocialPostgres.test_grant_failure_rolls_back_all_purposes) ... FAIL
test_identity_role_and_input_rejections (test_social_postgres.TestSocialPostgres.test_identity_role_and_input_rejections) ... FAIL
test_intent_update_and_share_use_the_same_real_database_lock (test_social_postgres.TestSocialPostgres.test_intent_update_and_share_use_the_same_real_database_lock) ... FAIL
test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social_postgres.TestSocialPostgres.test_low_ceiling_admin_cannot_share_a_higher_level_intent) ... FAIL
test_relationship_revoke_removes_only_its_own_grants (test_social_postgres.TestSocialPostgres.test_relationship_revoke_removes_only_its_own_grants) ... FAIL
test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social_postgres.TestSocialPostgres.test_withdraw_and_repeated_share_are_persistent_and_idempotent) ... ERROR
test_object_write_cannot_escape_data_directory (test_stores.TestObjectBoundaries.test_object_write_cannot_escape_data_directory) ... ERROR
test_fts_indexes_real_document (test_stores.TestStores.test_fts_indexes_real_document) ... ERROR
test_inmemory_components_execute_actual_semantics (test_stores.TestStores.test_inmemory_components_execute_actual_semantics) ... ERROR
test_lock_and_object_storage (test_stores.TestStores.test_lock_and_object_storage) ... ERROR
test_vector_persistence_uses_numerical_input (test_stores.TestStores.test_vector_persistence_uses_numerical_input) ... ERROR

======================================================================
ERROR: test_state_uses_api_database_and_redacts_credentials (test_console.TestConsole.test_state_uses_api_database_and_redacts_credentials)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_console.py", line 59, in test_state_uses_api_database_and_redacts_credentials
    self.assertNotIn("api_key", state["config"]["inference"])
                                ~~~~~~~~~~~~~~~^^^^^^^^^^^^^
KeyError: 'inference'

======================================================================
ERROR: test_scheduler_enqueues_with_owning_identity (test_dispatch.TestDispatch.test_scheduler_enqueues_with_owning_identity)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_dispatch.py", line 63, in test_scheduler_enqueues_with_owning_identity
    context, tenant = worker.context_factory(record)
                      ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 136, in _worker_context
    raise PermissionError("Task credential is missing or revoked; explicit owner resubmission is required")
PermissionError: Task credential is missing or revoked; explicit owner resubmission is required

======================================================================
ERROR: test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayers.test_grep_history_and_task_do_not_reveal_source_to_other_owner)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 336, in test_grep_history_and_task_do_not_reveal_source_to_other_owner
    status, out = self.request("/v1/search", {
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 157, in request
    result = json.loads(data) if "json" in response.headers.get("Content-Type", "") else data.decode()
             ^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 337, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 355, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)

======================================================================
ERROR: test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayersPostgres.test_grep_history_and_task_do_not_reveal_source_to_other_owner)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 336, in test_grep_history_and_task_do_not_reveal_source_to_other_owner
    status, out = self.request("/v1/search", {
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 157, in request
    result = json.loads(data) if "json" in response.headers.get("Content-Type", "") else data.decode()
             ^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 337, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 355, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)

======================================================================
ERROR: test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social_postgres.TestSocialPostgres.test_withdraw_and_repeated_share_are_persistent_and_idempotent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 12, in setUp
    super().setUp()
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 105, in setUp
    super().setUp()
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 46, in setUp
    self.composition = bootstrap.build_composition(config=cfg)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 106, in build_composition
    store = PersistentMemoryStore(db)
            ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 87, in __init__
    if keystore is not None:
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/postgres.py", line 204, in ensure_schema
    script = path.read_text()
             ^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1029, in read_text
    with self.open(mode='r', encoding=encoding, errors=errors) as f:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1015, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/Share/Common/code/metamemory/metamemory/schemas/postgres_layer_tables.sql'

======================================================================
ERROR: test_object_write_cannot_escape_data_directory (test_stores.TestObjectBoundaries.test_object_write_cannot_escape_data_directory)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 46, in setUp
    self.composition = bootstrap.build_composition(config=cfg)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 106, in build_composition
    store = PersistentMemoryStore(db)
            ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 87, in __init__
    if keystore is not None:
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 79, in ensure_schema
    self._conn.executescript(Path(schema_path).read_text(encoding="utf-8"))
                             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1029, in read_text
    with self.open(mode='r', encoding=encoding, errors=errors) as f:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1015, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/Share/Common/code/metamemory/metamemory/schemas/sqlite_layer_tables.sql'

======================================================================
ERROR: test_fts_indexes_real_document (test_stores.TestStores.test_fts_indexes_real_document)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 46, in setUp
    self.composition = bootstrap.build_composition(config=cfg)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 106, in build_composition
    store = PersistentMemoryStore(db)
            ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 87, in __init__
    if keystore is not None:
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 79, in ensure_schema
    self._conn.executescript(Path(schema_path).read_text(encoding="utf-8"))
                             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1029, in read_text
    with self.open(mode='r', encoding=encoding, errors=errors) as f:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1015, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/Share/Common/code/metamemory/metamemory/schemas/sqlite_layer_tables.sql'

======================================================================
ERROR: test_inmemory_components_execute_actual_semantics (test_stores.TestStores.test_inmemory_components_execute_actual_semantics)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 46, in setUp
    self.composition = bootstrap.build_composition(config=cfg)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 106, in build_composition
    store = PersistentMemoryStore(db)
            ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 87, in __init__
    if keystore is not None:
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 79, in ensure_schema
    self._conn.executescript(Path(schema_path).read_text(encoding="utf-8"))
                             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1029, in read_text
    with self.open(mode='r', encoding=encoding, errors=errors) as f:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1015, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/Share/Common/code/metamemory/metamemory/schemas/sqlite_layer_tables.sql'

======================================================================
ERROR: test_lock_and_object_storage (test_stores.TestStores.test_lock_and_object_storage)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 46, in setUp
    self.composition = bootstrap.build_composition(config=cfg)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 106, in build_composition
    store = PersistentMemoryStore(db)
            ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 87, in __init__
    if keystore is not None:
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 79, in ensure_schema
    self._conn.executescript(Path(schema_path).read_text(encoding="utf-8"))
                             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1029, in read_text
    with self.open(mode='r', encoding=encoding, errors=errors) as f:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1015, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/Share/Common/code/metamemory/metamemory/schemas/sqlite_layer_tables.sql'

======================================================================
ERROR: test_vector_persistence_uses_numerical_input (test_stores.TestStores.test_vector_persistence_uses_numerical_input)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 46, in setUp
    self.composition = bootstrap.build_composition(config=cfg)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 106, in build_composition
    store = PersistentMemoryStore(db)
            ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 87, in __init__
    if keystore is not None:
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 79, in ensure_schema
    self._conn.executescript(Path(schema_path).read_text(encoding="utf-8"))
                             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1029, in read_text
    with self.open(mode='r', encoding=encoding, errors=errors) as f:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/pathlib.py", line 1015, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/Share/Common/code/metamemory/metamemory/schemas/sqlite_layer_tables.sql'

======================================================================
FAIL: test_end_to_end_three_stages (test_arbiter.TestArbiterDecide.test_end_to_end_three_stages)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_arbiter.py", line 249, in test_end_to_end_three_stages
    self.assertEqual(allowed_ids, {"m_in", "m_pub"})
AssertionError: Items in the second set but not the first:
'm_pub'
'm_in'

======================================================================
FAIL: test_authorization_grant_revoke_is_persisted (test_governance.TestGovernance.test_authorization_grant_revoke_is_persisted)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_governance.py", line 53, in test_authorization_grant_revoke_is_persisted
    self.assertTrue(ok)
AssertionError: False is not true

======================================================================
FAIL: test_grant_is_bound_to_issuer_recipient_tenant_and_purpose (test_production.TestProductionIsolation.test_grant_is_bound_to_issuer_recipient_tenant_and_purpose)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_production.py", line 195, in test_grant_is_bound_to_issuer_recipient_tenant_and_purpose
    self.assertEqual(len(self.call(self.composition["protocol"]["search"], query)[1]["items"]), 1)
AssertionError: 0 != 1

======================================================================
FAIL: test_l4_search_returns_only_published_projection (test_production.TestProductionIsolation.test_l4_search_returns_only_published_projection)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_production.py", line 233, in test_l4_search_returns_only_published_projection
    self.assertEqual([i["content"] for i in items], [summary])
AssertionError: Lists differ: [] != ['MetaMemory']

Second list contains 1 additional elements.
First extra element 0:
'MetaMemory'

- []
+ ['MetaMemory']

======================================================================
FAIL: test_five_paths_merge (test_query.TestRecall.test_five_paths_merge)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_query.py", line 78, in test_five_paths_merge
    self.assertGreaterEqual(len(out["candidates"]), 1)
AssertionError: 0 not greater than or equal to 1

======================================================================
FAIL: test_audit_failure_rolls_back_relationship_and_revocation (test_social.TestSocial.test_audit_failure_rolls_back_relationship_and_revocation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 303, in test_audit_failure_rolls_back_relationship_and_revocation
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_authorization_expiry_and_intent_update_invalidate_shares (test_social.TestSocial.test_authorization_expiry_and_intent_update_invalidate_shares)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 262, in test_authorization_expiry_and_intent_update_invalidate_shares
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_candidates_and_private_intents_are_not_implicitly_published (test_social.TestSocial.test_candidates_and_private_intents_are_not_implicitly_published)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 256, in test_candidates_and_private_intents_are_not_implicitly_published
    self.assertEqual(self.share(rid, candidate)[0], 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_explicit_purposes_shared_context_and_domain_isolation (test_social.TestSocial.test_explicit_purposes_shared_context_and_domain_isolation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 100, in test_explicit_purposes_shared_context_and_domain_isolation
    self.assertEqual(self.share(rid, mid, purposes=["search"])[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_grant_failure_rolls_back_all_purposes (test_social.TestSocial.test_grant_failure_rolls_back_all_purposes)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 292, in test_grant_failure_rolls_back_all_purposes
    self.assertGreaterEqual(self.share(rid, mid)[0], 500)
AssertionError: 400 not greater than or equal to 500

======================================================================
FAIL: test_identity_role_and_input_rejections (test_social.TestSocial.test_identity_role_and_input_rejections)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 232, in test_identity_role_and_input_rejections
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social.TestSocial.test_low_ceiling_admin_cannot_share_a_higher_level_intent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 376, in test_low_ceiling_admin_cannot_share_a_higher_level_intent
    self.assertEqual(status, 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_relationship_revoke_removes_only_its_own_grants (test_social.TestSocial.test_relationship_revoke_removes_only_its_own_grants)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 130, in test_relationship_revoke_removes_only_its_own_grants
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social.TestSocial.test_withdraw_and_repeated_share_are_persistent_and_idempotent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 169, in test_withdraw_and_repeated_share_are_persistent_and_idempotent
    self.assertEqual(status, 200, first)
AssertionError: 400 != 200 : {'detail': {'ok': False, 'reason_code': 'VALID_FAILED', 'reason': 'Direct private-memory sharing has been replaced by user-enabled profiles', 'retryable': False}}

======================================================================
FAIL: test_audit_failure_rolls_back_relationship_and_revocation (test_social_postgres.TestSocialPostgres.test_audit_failure_rolls_back_relationship_and_revocation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social_postgres.py", line 80, in test_audit_failure_rolls_back_relationship_and_revocation
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_authorization_expiry_and_intent_update_invalidate_shares (test_social_postgres.TestSocialPostgres.test_authorization_expiry_and_intent_update_invalidate_shares)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 262, in test_authorization_expiry_and_intent_update_invalidate_shares
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_candidates_and_private_intents_are_not_implicitly_published (test_social_postgres.TestSocialPostgres.test_candidates_and_private_intents_are_not_implicitly_published)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 256, in test_candidates_and_private_intents_are_not_implicitly_published
    self.assertEqual(self.share(rid, candidate)[0], 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_explicit_purposes_shared_context_and_domain_isolation (test_social_postgres.TestSocialPostgres.test_explicit_purposes_shared_context_and_domain_isolation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 100, in test_explicit_purposes_shared_context_and_domain_isolation
    self.assertEqual(self.share(rid, mid, purposes=["search"])[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_grant_failure_rolls_back_all_purposes (test_social_postgres.TestSocialPostgres.test_grant_failure_rolls_back_all_purposes)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social_postgres.py", line 69, in test_grant_failure_rolls_back_all_purposes
    self.assertGreaterEqual(self.share(rid, mid)[0], 500)
AssertionError: 400 not greater than or equal to 500

======================================================================
FAIL: test_identity_role_and_input_rejections (test_social_postgres.TestSocialPostgres.test_identity_role_and_input_rejections)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 232, in test_identity_role_and_input_rejections
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_intent_update_and_share_use_the_same_real_database_lock (test_social_postgres.TestSocialPostgres.test_intent_update_and_share_use_the_same_real_database_lock)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social_postgres.py", line 114, in test_intent_update_and_share_use_the_same_real_database_lock
    self.assertTrue(
AssertionError: False is not true : Sharing did not wait on the actual intent lock

======================================================================
FAIL: test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social_postgres.TestSocialPostgres.test_low_ceiling_admin_cannot_share_a_higher_level_intent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 376, in test_low_ceiling_admin_cannot_share_a_higher_level_intent
    self.assertEqual(status, 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_relationship_revoke_removes_only_its_own_grants (test_social_postgres.TestSocialPostgres.test_relationship_revoke_removes_only_its_own_grants)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 130, in test_relationship_revoke_removes_only_its_own_grants
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

----------------------------------------------------------------------
Ran 232 tests in 103.917s

FAILED (failures=23, errors=10, skipped=3)

```

### layer-social-hardened.log

SHA256: 4f16349e5a0f3427a61a0c7a2da4a2ae81c2761e228cec16ebdac188ade47e0a

```text
test_audit_failure_rolls_back_relationship_and_revocation (test_social.TestSocial.test_audit_failure_rolls_back_relationship_and_revocation) ... FAIL
test_authorization_expiry_and_intent_update_invalidate_shares (test_social.TestSocial.test_authorization_expiry_and_intent_update_invalidate_shares) ... FAIL
test_candidates_and_private_intents_are_not_implicitly_published (test_social.TestSocial.test_candidates_and_private_intents_are_not_implicitly_published) ... FAIL
test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant (test_social.TestSocial.test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant) ... ok
test_contact_acceptance_is_not_content_permission (test_social.TestSocial.test_contact_acceptance_is_not_content_permission) ... ok
test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter (test_social.TestSocial.test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter) ... ok
test_explicit_purposes_shared_context_and_domain_isolation (test_social.TestSocial.test_explicit_purposes_shared_context_and_domain_isolation) ... FAIL
test_grant_failure_rolls_back_all_purposes (test_social.TestSocial.test_grant_failure_rolls_back_all_purposes) ... FAIL
test_identity_role_and_input_rejections (test_social.TestSocial.test_identity_role_and_input_rejections) ... FAIL
test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social.TestSocial.test_low_ceiling_admin_cannot_share_a_higher_level_intent) ... FAIL
test_relationship_revoke_removes_only_its_own_grants (test_social.TestSocial.test_relationship_revoke_removes_only_its_own_grants) ... FAIL
test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social.TestSocial.test_withdraw_and_repeated_share_are_persistent_and_idempotent) ... FAIL
test_audit_failure_rolls_back_relationship_and_revocation (test_social_postgres.TestSocialPostgres.test_audit_failure_rolls_back_relationship_and_revocation) ... FAIL
test_authorization_expiry_and_intent_update_invalidate_shares (test_social_postgres.TestSocialPostgres.test_authorization_expiry_and_intent_update_invalidate_shares) ... FAIL
test_candidates_and_private_intents_are_not_implicitly_published (test_social_postgres.TestSocialPostgres.test_candidates_and_private_intents_are_not_implicitly_published) ... FAIL
test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant (test_social_postgres.TestSocialPostgres.test_concurrent_share_and_revoke_cannot_leave_a_live_relationship_grant) ... ok
test_contact_acceptance_is_not_content_permission (test_social_postgres.TestSocialPostgres.test_contact_acceptance_is_not_content_permission) ... ok
test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter (test_social_postgres.TestSocialPostgres.test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter) ... ok
test_explicit_purposes_shared_context_and_domain_isolation (test_social_postgres.TestSocialPostgres.test_explicit_purposes_shared_context_and_domain_isolation) ... FAIL
test_grant_failure_rolls_back_all_purposes (test_social_postgres.TestSocialPostgres.test_grant_failure_rolls_back_all_purposes) ... FAIL
test_identity_role_and_input_rejections (test_social_postgres.TestSocialPostgres.test_identity_role_and_input_rejections) ... FAIL
test_intent_update_and_share_use_the_same_real_database_lock (test_social_postgres.TestSocialPostgres.test_intent_update_and_share_use_the_same_real_database_lock) ... FAIL
test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social_postgres.TestSocialPostgres.test_low_ceiling_admin_cannot_share_a_higher_level_intent) ... FAIL
test_relationship_revoke_removes_only_its_own_grants (test_social_postgres.TestSocialPostgres.test_relationship_revoke_removes_only_its_own_grants) ... FAIL
test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social_postgres.TestSocialPostgres.test_withdraw_and_repeated_share_are_persistent_and_idempotent) ... FAIL
test_pkce_issues_real_key_and_rejects_code_reuse (test_boundary_gaps.TestOAuth.test_pkce_issues_real_key_and_rejects_code_reuse) ... ok

======================================================================
FAIL: test_audit_failure_rolls_back_relationship_and_revocation (test_social.TestSocial.test_audit_failure_rolls_back_relationship_and_revocation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 303, in test_audit_failure_rolls_back_relationship_and_revocation
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_authorization_expiry_and_intent_update_invalidate_shares (test_social.TestSocial.test_authorization_expiry_and_intent_update_invalidate_shares)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 262, in test_authorization_expiry_and_intent_update_invalidate_shares
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_candidates_and_private_intents_are_not_implicitly_published (test_social.TestSocial.test_candidates_and_private_intents_are_not_implicitly_published)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 256, in test_candidates_and_private_intents_are_not_implicitly_published
    self.assertEqual(self.share(rid, candidate)[0], 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_explicit_purposes_shared_context_and_domain_isolation (test_social.TestSocial.test_explicit_purposes_shared_context_and_domain_isolation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 100, in test_explicit_purposes_shared_context_and_domain_isolation
    self.assertEqual(self.share(rid, mid, purposes=["search"])[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_grant_failure_rolls_back_all_purposes (test_social.TestSocial.test_grant_failure_rolls_back_all_purposes)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 292, in test_grant_failure_rolls_back_all_purposes
    self.assertGreaterEqual(self.share(rid, mid)[0], 500)
AssertionError: 400 not greater than or equal to 500

======================================================================
FAIL: test_identity_role_and_input_rejections (test_social.TestSocial.test_identity_role_and_input_rejections)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 232, in test_identity_role_and_input_rejections
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social.TestSocial.test_low_ceiling_admin_cannot_share_a_higher_level_intent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 376, in test_low_ceiling_admin_cannot_share_a_higher_level_intent
    self.assertEqual(status, 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_relationship_revoke_removes_only_its_own_grants (test_social.TestSocial.test_relationship_revoke_removes_only_its_own_grants)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 130, in test_relationship_revoke_removes_only_its_own_grants
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social.TestSocial.test_withdraw_and_repeated_share_are_persistent_and_idempotent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 169, in test_withdraw_and_repeated_share_are_persistent_and_idempotent
    self.assertEqual(status, 200, first)
AssertionError: 400 != 200 : {'detail': {'ok': False, 'reason_code': 'VALID_FAILED', 'reason': 'Request validation failed', 'retryable': False}}

======================================================================
FAIL: test_audit_failure_rolls_back_relationship_and_revocation (test_social_postgres.TestSocialPostgres.test_audit_failure_rolls_back_relationship_and_revocation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social_postgres.py", line 80, in test_audit_failure_rolls_back_relationship_and_revocation
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_authorization_expiry_and_intent_update_invalidate_shares (test_social_postgres.TestSocialPostgres.test_authorization_expiry_and_intent_update_invalidate_shares)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 262, in test_authorization_expiry_and_intent_update_invalidate_shares
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_candidates_and_private_intents_are_not_implicitly_published (test_social_postgres.TestSocialPostgres.test_candidates_and_private_intents_are_not_implicitly_published)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 256, in test_candidates_and_private_intents_are_not_implicitly_published
    self.assertEqual(self.share(rid, candidate)[0], 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_explicit_purposes_shared_context_and_domain_isolation (test_social_postgres.TestSocialPostgres.test_explicit_purposes_shared_context_and_domain_isolation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 100, in test_explicit_purposes_shared_context_and_domain_isolation
    self.assertEqual(self.share(rid, mid, purposes=["search"])[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_grant_failure_rolls_back_all_purposes (test_social_postgres.TestSocialPostgres.test_grant_failure_rolls_back_all_purposes)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social_postgres.py", line 69, in test_grant_failure_rolls_back_all_purposes
    self.assertGreaterEqual(self.share(rid, mid)[0], 500)
AssertionError: 400 not greater than or equal to 500

======================================================================
FAIL: test_identity_role_and_input_rejections (test_social_postgres.TestSocialPostgres.test_identity_role_and_input_rejections)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 232, in test_identity_role_and_input_rejections
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_intent_update_and_share_use_the_same_real_database_lock (test_social_postgres.TestSocialPostgres.test_intent_update_and_share_use_the_same_real_database_lock)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social_postgres.py", line 114, in test_intent_update_and_share_use_the_same_real_database_lock
    self.assertTrue(
AssertionError: False is not true : Sharing did not wait on the actual intent lock

======================================================================
FAIL: test_low_ceiling_admin_cannot_share_a_higher_level_intent (test_social_postgres.TestSocialPostgres.test_low_ceiling_admin_cannot_share_a_higher_level_intent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 376, in test_low_ceiling_admin_cannot_share_a_higher_level_intent
    self.assertEqual(status, 404)
AssertionError: 400 != 404

======================================================================
FAIL: test_relationship_revoke_removes_only_its_own_grants (test_social_postgres.TestSocialPostgres.test_relationship_revoke_removes_only_its_own_grants)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social.py", line 130, in test_relationship_revoke_removes_only_its_own_grants
    self.assertEqual(self.share(rid, mid)[0], 200)
AssertionError: 400 != 200

======================================================================
FAIL: test_withdraw_and_repeated_share_are_persistent_and_idempotent (test_social_postgres.TestSocialPostgres.test_withdraw_and_repeated_share_are_persistent_and_idempotent)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_social_postgres.py", line 21, in test_withdraw_and_repeated_share_are_persistent_and_idempotent
    self.assertEqual(status, 200, first)
AssertionError: 400 != 200 : {'detail': {'ok': False, 'reason_code': 'VALID_FAILED', 'reason': 'Request validation failed', 'retryable': False}}

----------------------------------------------------------------------
Ran 26 tests in 18.949s

FAILED (failures=19)

```

### layer-test-first.log

SHA256: 878f665b4bb018d444e425de3ebff9433acd35b52338332fdef74ebe00f84e56

```text
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayers.test_default_sensitive_owner_human_and_agent_matrix) ... ERROR
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayers.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ERROR
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayers.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ERROR
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayers.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ERROR
test_profile_contacts_requires_current_relationship (test_memory_layers.TestMemoryLayers.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayers.test_profile_draft_public_enable_and_disable) ... ERROR
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayers.test_profile_stale_revision_cannot_overwrite_newer_choice) ... FAIL
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers.TestMemoryLayers.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayers.test_revoking_credential_invalidates_existing_sensitive_permission) ... FAIL
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayers.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ERROR
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers.TestMemoryLayers.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers.TestMemoryLayers.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_correction_invalidates_previously_published_profile) ... ERROR
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_hard_delete_invalidates_previously_published_profile) ... ERROR
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayersPostgres.test_default_sensitive_owner_human_and_agent_matrix) ... ERROR
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayersPostgres.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ERROR
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayersPostgres.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ERROR
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayersPostgres.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ERROR
test_profile_contacts_requires_current_relationship (test_memory_layers.TestMemoryLayersPostgres.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayersPostgres.test_profile_draft_public_enable_and_disable) ... ERROR
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayersPostgres.test_profile_stale_revision_cannot_overwrite_newer_choice) ... FAIL
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers.TestMemoryLayersPostgres.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayersPostgres.test_revoking_credential_invalidates_existing_sensitive_permission) ... FAIL
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ERROR
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_correction_invalidates_previously_published_profile) ... ERROR
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_hard_delete_invalidates_previously_published_profile) ... ERROR

======================================================================
ERROR: test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayers.test_default_sensitive_owner_human_and_agent_matrix)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 89, in test_default_sensitive_owner_human_and_agent_matrix
    self.assertIn(entry.entry_id, self.context(self.owner))
                                  ^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayers.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 100, in test_factual_only_own_agent_can_read_same_tenant_is_not_ownership
    self.assertIn(entry.entry_id, self.context(self.agent))
                                  ^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayers.test_grep_history_and_task_do_not_reveal_source_to_other_owner)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 266, in test_grep_history_and_task_do_not_reveal_source_to_other_owner
    status, out = self.request("/v1/search", {
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 157, in request
    result = json.loads(data) if "json" in response.headers.get("Content-Type", "") else data.decode()
             ^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 337, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 355, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)

======================================================================
ERROR: test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayers.test_old_l5_publication_and_authorization_do_not_cross_layer)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 136, in test_old_l5_publication_and_authorization_do_not_cross_layer
    self.assertNotIn(entry.entry_id, self.context(headers, scope="network"))
                                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayers.test_profile_draft_public_enable_and_disable)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 200, in test_profile_draft_public_enable_and_disable
    self.assertIn(mid, self.context(self.foreign_agent, scope="public"))
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayers.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 142, in test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke
    self.assertNotIn(entry.entry_id, self.context(self.agent))
                                     ^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_correction_invalidates_previously_published_profile)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 252, in test_source_correction_invalidates_previously_published_profile
    self.assertNotIn(profile["memory_id"], self.context(self.foreign_agent, scope="public"))
                                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_hard_delete_invalidates_previously_published_profile)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 261, in test_source_hard_delete_invalidates_previously_published_profile
    self.assertNotIn(profile["memory_id"], self.context(self.foreign_agent, scope="public"))
                                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayersPostgres.test_default_sensitive_owner_human_and_agent_matrix)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 89, in test_default_sensitive_owner_human_and_agent_matrix
    self.assertIn(entry.entry_id, self.context(self.owner))
                                  ^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayersPostgres.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 100, in test_factual_only_own_agent_can_read_same_tenant_is_not_ownership
    self.assertIn(entry.entry_id, self.context(self.agent))
                                  ^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayersPostgres.test_grep_history_and_task_do_not_reveal_source_to_other_owner)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 266, in test_grep_history_and_task_do_not_reveal_source_to_other_owner
    status, out = self.request("/v1/search", {
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 157, in request
    result = json.loads(data) if "json" in response.headers.get("Content-Type", "") else data.decode()
             ^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 337, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 355, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)

======================================================================
ERROR: test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayersPostgres.test_old_l5_publication_and_authorization_do_not_cross_layer)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 136, in test_old_l5_publication_and_authorization_do_not_cross_layer
    self.assertNotIn(entry.entry_id, self.context(headers, scope="network"))
                                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayersPostgres.test_profile_draft_public_enable_and_disable)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 200, in test_profile_draft_public_enable_and_disable
    self.assertIn(mid, self.context(self.foreign_agent, scope="public"))
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 142, in test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke
    self.assertNotIn(entry.entry_id, self.context(self.agent))
                                     ^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_correction_invalidates_previously_published_profile)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 252, in test_source_correction_invalidates_previously_published_profile
    self.assertNotIn(profile["memory_id"], self.context(self.foreign_agent, scope="public"))
                                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
ERROR: test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_hard_delete_invalidates_previously_published_profile)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 261, in test_source_hard_delete_invalidates_previously_published_profile
    self.assertNotIn(profile["memory_id"], self.context(self.foreign_agent, scope="public"))
                                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: 'Context' object is not callable

======================================================================
FAIL: test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayers.test_profile_stale_revision_cannot_overwrite_newer_choice)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 240, in test_profile_stale_revision_cannot_overwrite_newer_choice
    self.assertEqual(status, 409, out)
AssertionError: 400 != 409 : {'detail': {'ok': False, 'reason_code': 'VALID_FAILED', 'reason': 'Profile revision changed; refresh before changing presentation', 'retryable': False}}

======================================================================
FAIL: test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayers.test_revoking_credential_invalidates_existing_sensitive_permission)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 172, in test_revoking_credential_invalidates_existing_sensitive_permission
    self.assertTrue(self.composition["keys"].revoke(key_id, "t1", "d1"))
AssertionError: False is not true

======================================================================
FAIL: test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayersPostgres.test_profile_stale_revision_cannot_overwrite_newer_choice)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 240, in test_profile_stale_revision_cannot_overwrite_newer_choice
    self.assertEqual(status, 409, out)
AssertionError: 400 != 409 : {'detail': {'ok': False, 'reason_code': 'VALID_FAILED', 'reason': 'Profile revision changed; refresh before changing presentation', 'retryable': False}}

======================================================================
FAIL: test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayersPostgres.test_revoking_credential_invalidates_existing_sensitive_permission)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 172, in test_revoking_credential_invalidates_existing_sensitive_permission
    self.assertTrue(self.composition["keys"].revoke(key_id, "t1", "d1"))
AssertionError: False is not true

----------------------------------------------------------------------
Ran 28 tests in 15.058s

FAILED (failures=4, errors=16)

```

### layer-test-second.log

SHA256: 1acb0d5d5defb4db58fde1d8d36d1192f406b0774426ebdfed1e7ed38101e0a1

```text
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayers.test_default_sensitive_owner_human_and_agent_matrix) ... ok
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayers.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ok
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayers.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ERROR
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayers.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ok
test_profile_contacts_requires_current_relationship (test_memory_layers.TestMemoryLayers.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayers.test_profile_draft_public_enable_and_disable) ... ok
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayers.test_profile_stale_revision_cannot_overwrite_newer_choice) ... ok
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers.TestMemoryLayers.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayers.test_revoking_credential_invalidates_existing_sensitive_permission) ... ok
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayers.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ok
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers.TestMemoryLayers.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers.TestMemoryLayers.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_sensitive_read_grant_does_not_authorize_any_model_http_egress (test_memory_layers.TestMemoryLayers.test_sensitive_read_grant_does_not_authorize_any_model_http_egress) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_correction_invalidates_previously_published_profile) ... ok
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayers.test_source_hard_delete_invalidates_previously_published_profile) ... ok
test_default_sensitive_owner_human_and_agent_matrix (test_memory_layers.TestMemoryLayersPostgres.test_default_sensitive_owner_human_and_agent_matrix) ... ok
test_factual_only_own_agent_can_read_same_tenant_is_not_ownership (test_memory_layers.TestMemoryLayersPostgres.test_factual_only_own_agent_can_read_same_tenant_is_not_ownership) ... ok
test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayersPostgres.test_grep_history_and_task_do_not_reveal_source_to_other_owner) ... ERROR
test_old_l5_publication_and_authorization_do_not_cross_layer (test_memory_layers.TestMemoryLayersPostgres.test_old_l5_publication_and_authorization_do_not_cross_layer) ... ok
test_profile_contacts_requires_current_relationship (test_memory_layers.TestMemoryLayersPostgres.test_profile_contacts_requires_current_relationship) ... ok
test_profile_draft_public_enable_and_disable (test_memory_layers.TestMemoryLayersPostgres.test_profile_draft_public_enable_and_disable) ... ok
test_profile_stale_revision_cannot_overwrite_newer_choice (test_memory_layers.TestMemoryLayersPostgres.test_profile_stale_revision_cannot_overwrite_newer_choice) ... ok
test_request_body_cannot_impersonate_owner_or_classify_for_owner (test_memory_layers.TestMemoryLayersPostgres.test_request_body_cannot_impersonate_owner_or_classify_for_owner) ... ok
test_revoking_credential_invalidates_existing_sensitive_permission (test_memory_layers.TestMemoryLayersPostgres.test_revoking_credential_invalidates_existing_sensitive_permission) ... ok
test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke) ... ok
test_sensitive_grant_expiry_and_record_revision_invalidate_read (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_expiry_and_record_revision_invalidate_read) ... ok
test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl) ... ok
test_sensitive_read_grant_does_not_authorize_any_model_http_egress (test_memory_layers.TestMemoryLayersPostgres.test_sensitive_read_grant_does_not_authorize_any_model_http_egress) ... ok
test_source_correction_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_correction_invalidates_previously_published_profile) ... ok
test_source_hard_delete_invalidates_previously_published_profile (test_memory_layers.TestMemoryLayersPostgres.test_source_hard_delete_invalidates_previously_published_profile) ... ok

======================================================================
ERROR: test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayers.test_grep_history_and_task_do_not_reveal_source_to_other_owner)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 336, in test_grep_history_and_task_do_not_reveal_source_to_other_owner
    status, out = self.request("/v1/search", {
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 157, in request
    result = json.loads(data) if "json" in response.headers.get("Content-Type", "") else data.decode()
             ^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 337, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 355, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)

======================================================================
ERROR: test_grep_history_and_task_do_not_reveal_source_to_other_owner (test_memory_layers.TestMemoryLayersPostgres.test_grep_history_and_task_do_not_reveal_source_to_other_owner)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_memory_layers.py", line 336, in test_grep_history_and_task_do_not_reveal_source_to_other_owner
    status, out = self.request("/v1/search", {
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/common.py", line 157, in request
    result = json.loads(data) if "json" in response.headers.get("Content-Type", "") else data.decode()
             ^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 337, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/json/decoder.py", line 355, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)

----------------------------------------------------------------------
Ran 30 tests in 18.726s

FAILED (errors=2)

```

### layer-webhook-quality.log

SHA256: 8e33b53836c2f8dab9831004b9f0b9b6aff5594fbb8a99bdb43753752c78962e

```text
{
  "python_files": 128,
  "findings": [],
  "ok": true
}
All checks passed!

```

</details>


状态：supported；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final, layer-proof-0, layer-proof-1, layer-proof-2, layer-proof-3, layer-proof-4, layer-proof-5, layer-proof-6, layer-proof-7, layer-proof-8, layer-proof-9, layer-proof-10, layer-proof-11, layer-proof-12, layer-proof-13, layer-proof-14, layer-proof-15

### 行为意外改变或检查因环境失败时，如何保留原结果并返回对应责任活动？

任何失败均保留真实stdout与状态；不把“测试正文打印OK但进程124”算通过。源变化通过程序恢复，配置/真实数据不被擅自迁移。所有本轮代码与使用说明同步后，按同一完整命令集复验再一致性提交。Skill优化候选：排除/外置工具缓存、按实测耗时分组、提前校验execution输出路径、减少纯文档变更造成的无差别全量重跑；本轮只记录这些候选，不声称已修改Skill源码。

状态：supported；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final, layer-proof-0, layer-proof-1, layer-proof-2, layer-proof-3, layer-proof-4, layer-proof-5, layer-proof-6, layer-proof-7, layer-proof-8, layer-proof-9, layer-proof-10, layer-proof-11, layer-proof-12, layer-proof-13, layer-proof-14, layer-proof-15

### 达成判据

- 代码写完没有被当作行为通过。：supported；代码写完没有被当作行为通过。 本轮采用真实数据面与固定版本检查，用户决定、实现、失败和未完成能力分别可定位；未把本地试用写成全平台完成。；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final, layer-proof-0, layer-proof-1, layer-proof-2, layer-proof-3, layer-proof-4, layer-proof-5, layer-proof-6, layer-proof-7, layer-proof-8, layer-proof-9, layer-proof-10, layer-proof-11, layer-proof-12, layer-proof-13, layer-proof-14, layer-proof-15
- 相关修改后旧证据未继续冒用。：supported；相关修改后旧证据未继续冒用。 本轮采用真实数据面与固定版本检查，用户决定、实现、失败和未完成能力分别可定位；未把本地试用写成全平台完成。；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final, layer-proof-0, layer-proof-1, layer-proof-2, layer-proof-3, layer-proof-4, layer-proof-5, layer-proof-6, layer-proof-7, layer-proof-8, layer-proof-9, layer-proof-10, layer-proof-11, layer-proof-12, layer-proof-13, layer-proof-14, layer-proof-15

证据与结论边界：本地受控试用；三项真实网关验证未配置，完整大众平台与商业交易尚未交付，没有真实旧数据迁移、公开部署或push。

<!-- hs-output:G1.O2:end -->
