-- chg-011 R4 PG 行级安全（ADR-012 数据主权硬边界）：租户隔离下沉到库。
-- 本文件经 PostgresDb.__init__ 以 checksum 守卫应用（同 postgres_functions.sql 纪律）；
-- 内容变更需新增迁移版本，禁止原位修改。
-- 纪律：
--  * 范围=含 tenant_id 的业务表（core/layer/social/opportunity/followup 组）；
--    audit_log/metering_events（operator 跨租户读）与 auth/framework（注册无租户上下文）不入首批；
--    subject_edges/cell_*（无 tenant_id 列）不入。
--  * orgs/org_members/org_verifications 不入（chg-019）：org 域写入的 tenant_id 是
--    服务层铸造的组织租户（t_xxx），不是请求者租户——行级租户等值无法表达"成员制
--    授权"（org_members 自引用即递归）。组织数据主权由 cell 放置（ADR-012）+
--    服务层角色守卫（_require_org_role）+ 审计链承担。
--  * ENABLE + FORCE：表所有者同样被策略约束——应用 DSN 必须使用带
--    app.tenant_id 上下文的非超级用户角色（mm_app）；超级用户仅用于建库/清理。
--  * 未设 app.tenant_id 的池内事务 = 策谓词为假 = 拒绝（fail-closed）。
DO $$
DECLARE
  tab text;
  tables text[] := ARRAY[
    'memory_episodes','memory_entries','segments','episode_chunks','memory_terms','entry_annotations',
    'association_edges','conflict_queue','entities','entity_aliases','intent_details',
    'memory_access','episode_access',
    'sensitive_permissions','profile_sources',
    'social_relationships','social_authorizations',
    'opportunity_followups'
  ];
BEGIN
  FOREACH tab IN ARRAY tables LOOP
    IF to_regclass('public.' || tab) IS NOT NULL AND EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = tab AND column_name = 'tenant_id'
    ) THEN
      EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tab);
      EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tab);
      EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', tab);
      EXECUTE format(
        'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)) '
        'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true))', tab);
    END IF;
  END LOOP;
END $$;
