

<!-- hs-output:G1.O2:start -->
## 实现过程中的针对性验证

适用范围：metamemory 用户自选画像的机会发现

### 小步变更分别运行了什么检查，观察到什么行为和副作用？

真实针对性检查已运行：SQLite9项6.125秒、PostgreSQL9项10.033秒；新Chrome11组实际双账号闭环，原15+账号9+机会11合计35组20.154秒退出0。包含独立同意、供需方向/文字、自排除、CAS墓碑、到期/画像/来源/关系/账号/凭证失效、详情地址、全库query sentinel扫描、无自动邀请。损坏JSON/顶层array固定错误两个后端2项2.921秒，审计与拒绝CAS不留假记录2项3.450秒定向复验。此处小步通过不替代修改资料后的最后全16命令。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

### 失败属于目标缺陷、既有问题、测试错误还是环境，证据对应哪个修订？

独立审查真实HTTP报告指出FastAPI在进入服务前的422 detail.input会回显非法顶层输入；Root加机会路由限定的固定400/no-store，保持其他路由默认处理，补discover/settings×array/malformedJSON四种负面请求。真实浏览器发现注册退出后确认字段状态未恢复及网络恢复后仍留英文错误横幅；已修表单模式同步、网络/响应中文提示和成功清错，并用实际离线/在线与自然登录重验。

<details><summary>真实针对性检查输出（合成身份与隔离数据）</summary>


### opportunity-sqlite-first.log

```text
test_agent_is_read_only_and_private_or_draft_memory_cannot_be_enabled (test_opportunities.TestOpportunities.test_agent_is_read_only_and_private_or_draft_memory_cannot_be_enabled) ... ok
test_browser_owner_requires_csrf_and_account_disable_removes_current_match (test_opportunities.TestOpportunities.test_browser_owner_requires_csrf_and_account_disable_removes_current_match) ... ok
test_complementary_direction_real_terms_projection_and_self_exclusion (test_opportunities.TestOpportunities.test_complementary_direction_real_terms_projection_and_self_exclusion) ... ok
test_confirm_ttl_bounds_cas_close_and_delayed_enable (test_opportunities.TestOpportunities.test_confirm_ttl_bounds_cas_close_and_delayed_enable) ... ok
test_contacts_audience_and_current_relationship_control_match_and_address (test_opportunities.TestOpportunities.test_contacts_audience_and_current_relationship_control_match_and_address) ... ok
test_limit_filters_before_rank_partial_dedupe_and_invalid_input (test_opportunities.TestOpportunities.test_limit_filters_before_rank_partial_dedupe_and_invalid_input) ... ok
test_profile_version_change_expiry_and_source_change_close_old_detail (test_opportunities.TestOpportunities.test_profile_version_change_expiry_and_source_change_close_old_detail) ... ok
test_public_profile_is_not_opportunity_consent_and_preview_is_owner_only (test_opportunities.TestOpportunities.test_public_profile_is_not_opportunity_consent_and_preview_is_owner_only) ... ok
test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job (test_opportunities.TestOpportunities.test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job) ... ok

----------------------------------------------------------------------
Ran 9 tests in 6.125s

OK

```

### opportunity-pg-first.log

```text
test_agent_is_read_only_and_private_or_draft_memory_cannot_be_enabled (test_opportunities_postgres.TestOpportunitiesPostgres.test_agent_is_read_only_and_private_or_draft_memory_cannot_be_enabled) ... ok
test_browser_owner_requires_csrf_and_account_disable_removes_current_match (test_opportunities_postgres.TestOpportunitiesPostgres.test_browser_owner_requires_csrf_and_account_disable_removes_current_match) ... ok
test_complementary_direction_real_terms_projection_and_self_exclusion (test_opportunities_postgres.TestOpportunitiesPostgres.test_complementary_direction_real_terms_projection_and_self_exclusion) ... ok
test_confirm_ttl_bounds_cas_close_and_delayed_enable (test_opportunities_postgres.TestOpportunitiesPostgres.test_confirm_ttl_bounds_cas_close_and_delayed_enable) ... ok
test_contacts_audience_and_current_relationship_control_match_and_address (test_opportunities_postgres.TestOpportunitiesPostgres.test_contacts_audience_and_current_relationship_control_match_and_address) ... ok
test_limit_filters_before_rank_partial_dedupe_and_invalid_input (test_opportunities_postgres.TestOpportunitiesPostgres.test_limit_filters_before_rank_partial_dedupe_and_invalid_input) ... ok
test_profile_version_change_expiry_and_source_change_close_old_detail (test_opportunities_postgres.TestOpportunitiesPostgres.test_profile_version_change_expiry_and_source_change_close_old_detail) ... ok
test_public_profile_is_not_opportunity_consent_and_preview_is_owner_only (test_opportunities_postgres.TestOpportunitiesPostgres.test_public_profile_is_not_opportunity_consent_and_preview_is_owner_only) ... ok
test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job (test_opportunities_postgres.TestOpportunitiesPostgres.test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job) ... ok

----------------------------------------------------------------------
Ran 9 tests in 10.033s

OK

```

### opportunity-browser-first.log

```text
{"ok":true,"checks":["published_profile_is_not_opportunity_consent","owner_previews_real_profile_address_and_separately_enables_seven_days","complementary_profile_match_without_raw_source_or_automatic_contact","failed_discovery_clears_old_results","detail_revalidates_current_opportunity","responsive_opportunity_controls","only_explicit_click_creates_real_pending_contact_invitation","withdrawing_opportunity_keeps_existing_invitation","withdrawal_stops_discovery_and_detail_but_not_ordinary_profile_search","logout_clears_opportunity_results_and_transient_query","registration_logout_restores_natural_login_without_confirmation_field"],"mode":"real headless Chrome, two synthetic accounts, actual Cookie/CSRF HTTP, SQLite worker and no model calls"}

```

### opportunity-browser-combined.log

```text
{"ok":true,"checks":["default_sensitive_and_safe_untrusted_content_rendering","ordinary_memory_actual_async_worker_without_intent_ttl","own_agent_defaults_to_factual_not_sensitive","relationship_never_exposes_original_layers","profile_draft_not_external","responsive_layer_controls","contacts_only_profile_search_context_without_raw_sources","failure_clears_previous_purpose_results","noncontact_cannot_read_contacts_profile","disable_stops_new_profile_search_context","owner_explicit_public_audience_works","explicit_per_memory_own_agent_sensitive_authorization","sensitive_revocation_stops_new_agent_reads","ending_contact_blocks_contacts_profile","logout_clears_session_content_and_credentials"],"desktop":"/home/hardstone/DevEnv/tmp/metamemory-work/account-baseline-browser/social-desktop.png","mobile":"/home/hardstone/DevEnv/tmp/metamemory-work/account-baseline-browser/social-mobile.png","mode":"real headless Chrome, synthetic isolated identities, actual authenticated HTTP and SQLite"}
{"ok":true,"checks":["self_service_registration_enters_stable_private_space","http_only_cookie_without_browser_storage","browser_source_nlp_receipt_real_worker","agent_one_time_secret_separate_identity","reload_restores_session_without_recovering_secret","logout_does_not_revoke_independent_agent","agent_revocation_stops_real_http_access","responsive_account_and_agent_controls","all_browser_logout_clears_private_page"],"mode":"real headless Chrome, actual Cookie/CSRF HTTP, Scrypt and isolated SQLite worker"}
{"ok":true,"checks":["published_profile_is_not_opportunity_consent","owner_previews_real_profile_address_and_separately_enables_seven_days","complementary_profile_match_without_raw_source_or_automatic_contact","failed_discovery_clears_old_results","detail_revalidates_current_opportunity","responsive_opportunity_controls","only_explicit_click_creates_real_pending_contact_invitation","withdrawing_opportunity_keeps_existing_invitation","withdrawal_stops_discovery_and_detail_but_not_ordinary_profile_search","logout_clears_opportunity_results_and_transient_query","registration_logout_restores_natural_login_without_confirmation_field"],"mode":"real headless Chrome, two synthetic accounts, actual Cookie/CSRF HTTP, SQLite worker and no model calls"}

```

### opportunity-validation-fixed.log

```text
test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job (test_opportunities.TestOpportunities.test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job) ... ok
test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job (test_opportunities_postgres.TestOpportunitiesPostgres.test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job) ... ok

----------------------------------------------------------------------
Ran 2 tests in 2.921s

OK

```

### opportunity-browser-feedback.log

```text
{"ok":true,"checks":["published_profile_is_not_opportunity_consent","owner_previews_real_profile_address_and_separately_enables_seven_days","complementary_profile_match_without_raw_source_or_automatic_contact","failed_discovery_clears_old_results","detail_revalidates_current_opportunity","responsive_opportunity_controls","only_explicit_click_creates_real_pending_contact_invitation","withdrawing_opportunity_keeps_existing_invitation","withdrawal_stops_discovery_and_detail_but_not_ordinary_profile_search","logout_clears_opportunity_results_and_transient_query","registration_logout_restores_natural_login_without_confirmation_field"],"mode":"real headless Chrome, two synthetic accounts, actual Cookie/CSRF HTTP, SQLite worker and no model calls"}

```

### opportunity-audit-fixed.log

```text
test_confirm_ttl_bounds_cas_close_and_delayed_enable (test_opportunities.TestOpportunities.test_confirm_ttl_bounds_cas_close_and_delayed_enable) ... ok
test_confirm_ttl_bounds_cas_close_and_delayed_enable (test_opportunities_postgres.TestOpportunitiesPostgres.test_confirm_ttl_bounds_cas_close_and_delayed_enable) ... ok

----------------------------------------------------------------------
Ran 2 tests in 3.450s

OK

```

</details>


状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

### 行为意外改变或检查因环境失败时，如何保留原结果并返回对应责任活动？

首次整轮run-c2c9c2ea907d46eb中断，执行进程143、日志至第7组前后且未生成完整verification，原因未确定；未算通过、不释放锁、不手改状态。保留部分日志后resume显示source_drift=false，接续managed apply和完整同版检查。前后所有来源、计划、锁、前像、诊断与最后run均在hs-dev/execution内；当前资料写入后再次全量验证，只有16命令全部0且源未漂移才submit/unlock。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

### 达成判据

- 代码写完没有被当作行为通过。：supported；代码写完没有被当作行为通过。 有真实路径、独立反例与有标记的针对性结果，最后完整run为同版本提交条件；未完成商业/公网能力仍明确保留。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review
- 相关修改后旧证据未继续冒用。：supported；相关修改后旧证据未继续冒用。 有真实路径、独立反例与有标记的针对性结果，最后完整run为同版本提交条件；未完成商业/公网能力仍明确保留。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

证据与结论边界：本机供需线索原型；字词不是已核实需求/收益；3项真实网关未配置skip保留，未部署公网或完成商业交易。

<!-- hs-output:G1.O2:end -->
