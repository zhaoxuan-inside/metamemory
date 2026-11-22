-- RLS v2（chg-019）：跨租户画像发现面——memory_entries SELECT 例外。
-- v1 是纯租户墙（全部命令 USING tenant_id=app.tenant_id），但产品语义（business/04，
-- SQLite 验收基线）允许跨租户读取"已发布画像"（发现/检索的公开面）。v1 在 SELECT
-- 一侧把跨租户公开画像一并屏蔽，机会发现/网络检索在 PG 档恒空。
-- v2 纪律：
--  * 写墙不动：INSERT/UPDATE/DELETE 仍由 v1 tenant_isolation（FOR ALL 的
--    WITH CHECK=租户）把守——跨租户写入永远拒绝（数据主权硬边界不变）。
--  * SELECT 增加两条 permissive 例外（与 v1 USING 取并集）：
--    1) 已发布画像行（行内条件，无子查询，无递归风险）；
--    2) 被画像源引用的行（_SOURCE_VALID 需要读源行做失效级联）——
--       子查询只触 profile_sources（其策略只查自身租户列，无环）。
--    受众（public/contacts）与活性仍由读策略层裁决——RLS 只放宽"行可见性"，
--    精确授权不在这里重复实现（防御纵深分层：RLS=粗粒度，Policy=精确裁决）。
--  * 本文件经 PostgresDb.apply_rls 以 checksum 守卫应用；内容变更需新增版本。
DO $$
BEGIN
  IF to_regclass('public.memory_entries') IS NOT NULL THEN
    -- 发布态在 memory_access（层/受众/状态列在此），行内条件改用 EXISTS（该表无 RLS，无递归）
    EXECUTE 'DROP POLICY IF EXISTS profile_public_select ON memory_entries';
    EXECUTE 'CREATE POLICY profile_public_select ON memory_entries FOR SELECT USING '
            '(EXISTS (SELECT 1 FROM memory_access m WHERE m.entry_id = memory_entries.entry_id '
            'AND m.memory_layer = ''profile'' AND m.profile_state = ''published''))';
    EXECUTE 'DROP POLICY IF EXISTS profile_source_select ON memory_entries';
    EXECUTE 'CREATE POLICY profile_source_select ON memory_entries FOR SELECT USING '
            '(EXISTS (SELECT 1 FROM profile_sources ref WHERE ref.source_id = memory_entries.entry_id))';
  END IF;
END $$;
