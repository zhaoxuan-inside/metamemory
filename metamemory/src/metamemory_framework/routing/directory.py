"""租户目录（ADR-012）：tenant_id → cell_id 路由的唯一真相源。

single 模式恒等映射（行为零变化）；cell 模式按静态映射或目录库查询，带进程内 TTL 缓存。
未知租户 fail-closed（返回 None，由调用方拒绝）——新租户必须先注册进目录。
"""

from __future__ import annotations

import time


class TenantDirectory:
    """静态映射 + DSN 目录库 + 进程内 TTL 缓存。单 cell 部署可完全离线。"""

    CACHE_TTL_SECONDS = 30
    CACHE_MAX = 100_000

    def __init__(self, cell_cfg: dict) -> None:
        self.cell_id: str = cell_cfg["cell_id"]
        self.mode: str = cell_cfg["mode"]
        self.dsn: str = cell_cfg.get("directory_dsn", "")
        self._static: dict[str, str] = {
            row["tenant_id"]: row["cell_id"] for row in cell_cfg.get("directory_static", [])
        }
        self._cache: dict[str, tuple[str | None, float]] = {}

    def cell_of(self, tenant_id: str) -> str | None:
        """返回租户归属 cell；unknown → None（fail-closed）。single 模式恒等。"""
        if self.mode != "cell":
            return self.cell_id
        hit = self._cache.get(tenant_id)
        now = time.monotonic()
        if hit and now - hit[1] < self.CACHE_TTL_SECONDS:
            return hit[0]
        cell_id = self._static.get(tenant_id)
        if cell_id is None and self.dsn:
            cell_id = self._lookup_dsn(tenant_id)
        if len(self._cache) >= self.CACHE_MAX:
            self._cache.clear()  # 粗粒度防膨胀；正式档由缓存槽位接管（ADR-012 读路径）
        self._cache[tenant_id] = (cell_id, now)
        return cell_id

    def _lookup_dsn(self, tenant_id: str) -> str | None:
        import psycopg  # 框架层禁止顶层外链依赖：仅 cell 模式才加载

        try:
            with psycopg.connect(self.dsn, row_factory=None) as conn:  # 短连接；正式档走连接池槽位
                row = conn.execute(
                    "SELECT cell_id FROM tenant_directory WHERE tenant_id=%s", (tenant_id,)
                ).fetchone()
                return row[0] if row else None
        except psycopg.Error as exc:  # 目录不可达=fail-closed，绝不回退本 cell
            raise RuntimeError(f"DIR-5030: 租户目录不可达: {exc}") from exc

    @staticmethod
    def ensure_table(dsn: str) -> None:
        """目录库建表（全局 DDL；租户注册时由运维/注册流程写入）。"""
        import psycopg

        with psycopg.connect(dsn) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tenant_directory("
                "tenant_id TEXT PRIMARY KEY, cell_id TEXT NOT NULL, "
                "home_region TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT now()::text)"
            )
            conn.commit()
