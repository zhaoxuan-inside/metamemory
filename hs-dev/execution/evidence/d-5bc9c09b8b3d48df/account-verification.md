

<!-- hs-output:G1.O2:start -->
## 实现过程中的针对性验证

适用范围：metamemory 大众用户自助账号与Agent接入

### 小步变更分别运行了什么检查，观察到什么行为和副作用？

实际小步顺序：独立角色外置暂存→主写者managed apply→真实SQLite/PG/HTTP/Chrome检查→独立只读反例复核→修复并同版复验。SQLite/PG均验证session过期与旧ReadScope失效、账号停用对外画像消失、Agent与网页独立、敏感权限基础回归、receipt持久/内存/实际输入/config/pipeline篡改、logout继续、cancel与改密停止、坏队头不阻塞、共享KDF及跨事务撤销。完整命令与源哈希由最后一次Skill run保存，提交要求全部16命令为0；不能用本文替代该运行结果。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

### 失败属于目标缺陷、既有问题、测试错误还是环境，证据对应哪个修订？

真实失败分类：首次SameSite输出大小写为接口序列化差异；DEK解密嵌套授权导致事务递归为实现缺陷；两个旧admin/代理断言为已变更合同的过期预期；wheel已构建但schema成员寻址错误为验证错误；PG账号整README fixture组与新增API guard MCP整轮超30秒为实际时限失败，原日志保留。账号fixture改为明确短合成来源，原README端到端不删；MCP保留完整四项和原时限，减少同一行锁事务内重复授权后真实四项19.112秒通过。独立entity范围缺口已修复，双后端跨事务撤销写入检查4.723秒通过。

<details><summary>初次集成及针对性复验原始输出（合成身份/隔离数据）</summary>


### accounts-first.log

```text
test_accounts_operator_and_private_credential_boundaries (test_accounts.TestAccounts.test_accounts_operator_and_private_credential_boundaries) ... FAIL
test_browser_challenge_csrf_identity_sessions_and_agent_independence (test_accounts.TestAccounts.test_browser_challenge_csrf_identity_sessions_and_agent_independence) ... FAIL
test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context (test_accounts.TestAccounts.test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context) ... FAIL
test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances (test_accounts.TestAccounts.test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances) ... ok
test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve (test_accounts.TestAccounts.test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve) ... FAIL
test_receipt_binds_source_version_real_input_config_and_pipeline (test_accounts.TestAccounts.test_receipt_binds_source_version_real_input_config_and_pipeline) ... FAIL

======================================================================
FAIL: test_accounts_operator_and_private_credential_boundaries (test_accounts.TestAccounts.test_accounts_operator_and_private_credential_boundaries)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 174, in test_accounts_operator_and_private_credential_boundaries
    account, other = self.register(browser), self.register(stranger)
                     ^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 86, in register
    self.assertIn("SameSite=Strict", "; ".join(headers.get_all("Set-Cookie", [])))
AssertionError: 'SameSite=Strict' not found in 'mm_session=mm_a8eda8e0e5ecf6a76f3b060153c8d7654f639e5ce8ac61834865a7282907cb7d; HttpOnly; Max-Age=43200; Path=/; SameSite=strict; mm_challenge=""; expires=Sun, 15 Nov 2026 02:28:16 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=strict'

======================================================================
FAIL: test_browser_challenge_csrf_identity_sessions_and_agent_independence (test_accounts.TestAccounts.test_browser_challenge_csrf_identity_sessions_and_agent_independence)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 134, in test_browser_challenge_csrf_identity_sessions_and_agent_independence
    account = self.register(first)
              ^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 86, in register
    self.assertIn("SameSite=Strict", "; ".join(headers.get_all("Set-Cookie", [])))
AssertionError: 'SameSite=Strict' not found in 'mm_session=mm_56155e5b5f560c933d89f9cfc14089bcf878ffce76abe624436b4eb39ded9d50; HttpOnly; Max-Age=43200; Path=/; SameSite=strict; mm_challenge=""; expires=Sun, 15 Nov 2026 02:28:17 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=strict'

======================================================================
FAIL: test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context (test_accounts.TestAccounts.test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 318, in test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context
    account = self.register(browser)
              ^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 86, in register
    self.assertIn("SameSite=Strict", "; ".join(headers.get_all("Set-Cookie", [])))
AssertionError: 'SameSite=Strict' not found in 'mm_session=mm_288c76f283388f4dadacfcc208f79e8d6739e69988d2d73cbf067d83e7cfc33c; HttpOnly; Max-Age=43200; Path=/; SameSite=strict; mm_challenge=""; expires=Sun, 15 Nov 2026 02:28:17 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=strict'

======================================================================
FAIL: test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve (test_accounts.TestAccounts.test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 442, in test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve
    account = self.register(browser)
              ^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 86, in register
    self.assertIn("SameSite=Strict", "; ".join(headers.get_all("Set-Cookie", [])))
AssertionError: 'SameSite=Strict' not found in 'mm_session=mm_19c0387329b703dbb036e6de035df40fe3fd6695c943b159af0ec82503e46d54; HttpOnly; Max-Age=43200; Path=/; SameSite=strict; mm_challenge=""; expires=Sun, 15 Nov 2026 02:28:18 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=strict'

======================================================================
FAIL: test_receipt_binds_source_version_real_input_config_and_pipeline (test_accounts.TestAccounts.test_receipt_binds_source_version_real_input_config_and_pipeline)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 378, in test_receipt_binds_source_version_real_input_config_and_pipeline
    account = self.register(browser)
              ^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 86, in register
    self.assertIn("SameSite=Strict", "; ".join(headers.get_all("Set-Cookie", [])))
AssertionError: 'SameSite=Strict' not found in 'mm_session=mm_4116cc0e99d32b6ba3e9b9115ff1db735e0d52338bb3d7ee1946e31aa37bad64; HttpOnly; Max-Age=43200; Path=/; SameSite=strict; mm_challenge=""; expires=Sun, 15 Nov 2026 02:28:19 GMT; HttpOnly; Max-Age=0; Path=/; SameSite=strict'

----------------------------------------------------------------------
Ran 6 tests in 5.305s

FAILED (failures=5)

```

### accounts-second.log

```text
test_accounts_operator_and_private_credential_boundaries (test_accounts.TestAccounts.test_accounts_operator_and_private_credential_boundaries) ... ok
test_browser_challenge_csrf_identity_sessions_and_agent_independence (test_accounts.TestAccounts.test_browser_challenge_csrf_identity_sessions_and_agent_independence) ... ok
test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context (test_accounts.TestAccounts.test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context) ... Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/queue/worker.py", line 121, in _process_task
    self.engine.run_flow({"task_id": task_id}, {}, context, tenant, self.metrics, Evolution())
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/container/signature.py", line 33, in wrapper
    ok = fn(*args, **kwargs)
         ^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 237, in run_flow
    self._drive(task, context, tenant, metrics, evolution)
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 296, in _drive
    self._execute_node(task, node, context, tenant, metrics, evolution)
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 307, in _execute_node
    guard(task)
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 168, in guard
    return composition["jobs"].validate(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/protocol/jobs.py", line 161, in validate
    source = self.c["store"].episodes[r["source_id"]]
             ~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/repository.py", line 17, in __getitem__
    return self.decode(rows[0])
           ^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 202, in _decode_episode
    content=self._decrypt_episode(row).decode("utf-8") if row["content_encrypted"] else (row["content"] or ""),
            ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 365, in _decrypt_episode
    cipher = self.keystore.get(row["tenant_id"], int(row["content_key_version"]))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/security/dek.py", line 71, in get
    with self.db.transaction(lock_key="dek:" + tenant_id):
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 160, in __enter__
    self.db.assert_lease(*fence)
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 122, in assert_lease
    authorize()
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 236, in <lambda>
    with self.journal.db.fenced(task_id, owner, (lambda: guard(task, locked=True)) if guard else None):
                                                         ^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 168, in guard
    return composition["jobs"].validate(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/protocol/jobs.py", line 161, in validate
    source = self.c["store"].episodes[r["source_id"]]
             ~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/repository.py", line 17, in __getitem__
    return self.decode(rows[0])
           ^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 202, in _decode_episode
    content=self._decrypt_episode(row).decode("utf-8") if row["content_encrypted"] else (row["content"] or ""),
            ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 365, in _decrypt_episode
    cipher = self.keystore.get(row["tenant_id"], int(row["content_key_version"]))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/security/dek.py", line 71, in get
    with self.db.transaction(lock_key="dek:" + tenant_id):
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 157, in __enter__
    self.db._conn.execute("BEGIN IMMEDIATE" if not self.depth else f"SAVEPOINT tx_{self.depth}")
sqlite3.OperationalError: cannot start a transaction within a transaction
FAIL
test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances (test_accounts.TestAccounts.test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances) ... ok
test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve (test_accounts.TestAccounts.test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve) ... Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/queue/worker.py", line 121, in _process_task
    self.engine.run_flow({"task_id": task_id}, {}, context, tenant, self.metrics, Evolution())
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/container/signature.py", line 33, in wrapper
    ok = fn(*args, **kwargs)
         ^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 237, in run_flow
    self._drive(task, context, tenant, metrics, evolution)
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 296, in _drive
    self._execute_node(task, node, context, tenant, metrics, evolution)
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 307, in _execute_node
    guard(task)
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 168, in guard
    return composition["jobs"].validate(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/protocol/jobs.py", line 161, in validate
    source = self.c["store"].episodes[r["source_id"]]
             ~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/repository.py", line 17, in __getitem__
    return self.decode(rows[0])
           ^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 202, in _decode_episode
    content=self._decrypt_episode(row).decode("utf-8") if row["content_encrypted"] else (row["content"] or ""),
            ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 365, in _decrypt_episode
    cipher = self.keystore.get(row["tenant_id"], int(row["content_key_version"]))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/security/dek.py", line 71, in get
    with self.db.transaction(lock_key="dek:" + tenant_id):
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 160, in __enter__
    self.db.assert_lease(*fence)
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 122, in assert_lease
    authorize()
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/engine/executor.py", line 236, in <lambda>
    with self.journal.db.fenced(task_id, owner, (lambda: guard(task, locked=True)) if guard else None):
                                                         ^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/bootstrap.py", line 168, in guard
    return composition["jobs"].validate(
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/protocol/jobs.py", line 161, in validate
    source = self.c["store"].episodes[r["source_id"]]
             ~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/repository.py", line 17, in __getitem__
    return self.decode(rows[0])
           ^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 202, in _decode_episode
    content=self._decrypt_episode(row).decode("utf-8") if row["content_encrypted"] else (row["content"] or ""),
            ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory/domain/persist.py", line 365, in _decrypt_episode
    cipher = self.keystore.get(row["tenant_id"], int(row["content_key_version"]))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/security/dek.py", line 71, in get
    with self.db.transaction(lock_key="dek:" + tenant_id):
  File "/Share/Common/code/metamemory/metamemory/src/metamemory_framework/stores/sqlite_impl.py", line 157, in __enter__
    self.db._conn.execute("BEGIN IMMEDIATE" if not self.depth else f"SAVEPOINT tx_{self.depth}")
sqlite3.OperationalError: cannot start a transaction within a transaction
FAIL
test_receipt_binds_source_version_real_input_config_and_pipeline (test_accounts.TestAccounts.test_receipt_binds_source_version_real_input_config_and_pipeline) ... ok

======================================================================
FAIL: test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context (test_accounts.TestAccounts.test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 321, in test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context
    self.assertEqual(self.composition["journal"].load_task(tid)["status"], "succeeded")
AssertionError: 'running' != 'succeeded'
- running
+ succeeded


======================================================================
FAIL: test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve (test_accounts.TestAccounts.test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Share/Common/code/metamemory/metamemory/tests/test_accounts.py", line 451, in test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve
    self.assertEqual(self.composition["journal"].load_task(continued)["status"], "succeeded")
AssertionError: 'running' != 'succeeded'
- running
+ succeeded


----------------------------------------------------------------------
Ran 6 tests in 5.862s

FAILED (failures=2)

```

### accounts-third.log

```text
test_accounts_operator_and_private_credential_boundaries (test_accounts.TestAccounts.test_accounts_operator_and_private_credential_boundaries) ... ok
test_browser_challenge_csrf_identity_sessions_and_agent_independence (test_accounts.TestAccounts.test_browser_challenge_csrf_identity_sessions_and_agent_independence) ... ok
test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context (test_accounts.TestAccounts.test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context) ... ok
test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances (test_accounts.TestAccounts.test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances) ... ok
test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve (test_accounts.TestAccounts.test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve) ... ok
test_receipt_binds_source_version_real_input_config_and_pipeline (test_accounts.TestAccounts.test_receipt_binds_source_version_real_input_config_and_pipeline) ... ok

----------------------------------------------------------------------
Ran 6 tests in 17.843s

OK

```

### accounts-pg-focused.log

```text
test_accounts_operator_and_private_credential_boundaries (test_accounts_postgres.TestAccountsPostgres.test_accounts_operator_and_private_credential_boundaries) ... ok
test_browser_challenge_csrf_identity_sessions_and_agent_independence (test_accounts_postgres.TestAccountsPostgres.test_browser_challenge_csrf_identity_sessions_and_agent_independence) ... ok
test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context (test_accounts_postgres.TestAccountsPostgres.test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context) ... ok
test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances (test_accounts_postgres.TestAccountsPostgres.test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances) ... ok
test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve (test_accounts_postgres.TestAccountsPostgres.test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve) ... ok
test_receipt_binds_source_version_real_input_config_and_pipeline (test_accounts_postgres.TestAccountsPostgres.test_receipt_binds_source_version_real_input_config_and_pipeline) ... ok

----------------------------------------------------------------------
Ran 6 tests in 13.928s

OK

```

### accounts-mcp-optimized.log

```text
test_mcp_validates_origin_and_authentication (test_production_release.TestPostgresMcp.test_mcp_validates_origin_and_authentication) ... Invalid Origin header: https://untrusted.invalid
ok
test_reader_discovers_only_read_tools (test_production_release.TestPostgresMcp.test_reader_discovers_only_read_tools) ... ok
test_stdio_actual_client_and_http_bridge (test_production_release.TestPostgresMcp.test_stdio_actual_client_and_http_bridge) ... ok
test_streamable_http_actual_client (test_production_release.TestPostgresMcp.test_streamable_http_actual_client) ... ok

----------------------------------------------------------------------
Ran 4 tests in 19.112s

OK

```

### accounts-fence-final.log

```text
test_finite_job_does_not_touch_old_entities_and_write_fence_rechecks_revocation (test_accounts.TestAccounts.test_finite_job_does_not_touch_old_entities_and_write_fence_rechecks_revocation) ... ok
test_finite_job_does_not_touch_old_entities_and_write_fence_rechecks_revocation (test_accounts_postgres.TestAccountsPostgres.test_finite_job_does_not_touch_old_entities_and_write_fence_rechecks_revocation) ... ok

----------------------------------------------------------------------
Ran 2 tests in 4.723s

OK

```

</details>


状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

### 行为意外改变或检查因环境失败时，如何保留原结果并返回对应责任活动？

每次修改后旧检查不冒用。两次因精确路径/错误归档成员而调整计划，均保全当前自有内容，Skill rollback恢复前像→unlock→advance/重新评估→plan/已有授权绑定→lock→managed apply，未手改控制状态或删除失败。hs-dev/execution/evidence内各run保留原始日志；模板和README/使用说明更新后，再运行全16命令作为提交版本。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

### 达成判据

- 代码写完没有被当作行为通过。：supported；代码写完没有被当作行为通过。 有真实实现与有标记的诊断/复验，最终同版本检查作为提交闸门，长期未实现能力仍明确保留。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review
- 相关修改后旧证据未继续冒用。：supported；相关修改后旧证据未继续冒用。 有真实实现与有标记的诊断/复验，最终同版本检查作为提交闸门，长期未实现能力仍明确保留。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

证据与结论边界：本地可操作原型；真实网关3项仍未配置/跳过，不计通过；公网身份/恢复、生产容量与商机交易未完成。

<!-- hs-output:G1.O2:end -->
