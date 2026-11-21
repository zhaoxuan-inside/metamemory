-- chg-014 PG 月分区父表（ADR-012/013）：audit_log / metering_events 明细的分区基座。
-- 本文件经 PostgresDb.__init__ 以 checksum 守卫应用（同 postgres_functions.sql 纪律）；
-- 内容变更需新增迁移版本，禁止原位修改。
-- 迁移路径：现网 audit_log/metering_events 为普通表——切分区走"新表+回填+改名"在线迁移，
-- 由部署方在维护窗口执行（deploy/README 规模章节）；本脚本只保证父表在全新部署即分区就绪。
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE tablename = 'audit_log_p') THEN
    -- 分区表主键必须包含分区列：LIKE 拷贝的原 PK(id) 不合法，显式声明 (id, logged_at)
    EXECUTE 'CREATE TABLE audit_log_p (LIKE audit_log INCLUDING DEFAULTS INCLUDING GENERATED, '
            || 'PRIMARY KEY (id, logged_at)) PARTITION BY RANGE (logged_at)';
    EXECUTE 'CREATE TABLE audit_log_p_default PARTITION OF audit_log_p DEFAULT';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_tables WHERE tablename = 'metering_events_p') THEN
    EXECUTE 'CREATE TABLE metering_events_p (LIKE metering_events INCLUDING DEFAULTS INCLUDING GENERATED, '
            || 'PRIMARY KEY (id, created_at)) PARTITION BY RANGE (created_at)';
    EXECUTE 'CREATE TABLE metering_events_p_default PARTITION OF metering_events_p DEFAULT';
  END IF;
END $$;
