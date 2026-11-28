"""从数据库实时读取领域对象，不缓存可变业务记录。"""

import time
from collections.abc import Mapping, ValuesView
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from metamemory.memory.domain.policies import PolicySet


class SqlRows[T](Mapping[str, T]):
    def __init__(self, db, table: str, key: str, decode):
        # table/key 仅由仓储代码提供，绝不接受请求输入。
        self.db, self.table, self.key, self.decode = db, table, key, decode

    def __getitem__(self, key: str) -> T:
        rows = self.db.query(f"SELECT * FROM {self.table} WHERE {self.key}=?", (key,))
        if not rows:
            raise KeyError(key)
        decoded: T = self.decode(rows[0])
        return decoded

    def __contains__(self, key) -> bool:
        return bool(self.db.query(f"SELECT 1 FROM {self.table} WHERE {self.key}=?", (key,)))

    def __len__(self) -> int:
        return int(self.db.query(f"SELECT COUNT(*) AS n FROM {self.table}")[0]["n"])

    def __iter__(self):
        for row in self._rows():
            yield row[self.key]

    def _rows(self):
        cursor = ""
        while True:
            rows = self.db.query(
                f"SELECT * FROM {self.table} WHERE {self.key}>? ORDER BY {self.key} LIMIT 256",
                (cursor,),
            )
            if not rows:
                return
            yield from rows
            cursor = rows[-1][self.key]

    def values(self):
        return SqlValues(self)


class SqlValues[T](ValuesView[T]):
    def __iter__(self):
        for row in self._mapping._rows():
            yield self._mapping.decode(row)


@dataclass(frozen=True)
class ReadScope:
    tenant_id: str
    domain_id: str
    actor: str
    scope: str = "self"
    purpose: str | None = None
    visibility_ceiling: str = "L5"

    principal_kind: str = "human"
    owner_actor: str | None = None
    credential_id: str = ""
    policy_set: "PolicySet | None" = None  # 注册表组合产物；None = 基底默认（包缺席部署）
    dialect: str = "sqlite"  # chg-015 R4：sqlite|postgres——读策略 SQL 方言（JSON 取值函数差异）

    def predicate(self, alias: str = "e") -> tuple[str, tuple]:
        """在所有召回路线的 LIMIT/排序之前隔离租户、授权与发布目的。

        授权分支由读策略组合（ADR-008）：grants OR 组合（归属/委托/画像…），
        本方法只持有协议本体语义（发布目的闸/可见性上限/质量过滤）。
        """
        if self.scope not in ("self", "network", "public"):
            raise ValueError("scope 仅支持 self|network|public")
        from metamemory_framework.stores.interfaces import json_each_values

        pub_je_from, pub_je_val = json_each_values(self.dialect, "p.allowed_purposes")
        grant_je_from, grant_je_val = json_each_values(self.dialect, "a.allowed_purposes")
        owned = f"{alias}.tenant_id=?"
        published = (
            f"({alias}.visibility IN ('L4','L5') AND EXISTS (SELECT 1 FROM published_items p "
            f"WHERE p.entry_id={alias}.entry_id AND p.level={alias}.visibility AND p.review_status='published' "
            "AND (p.level!='L4' OR p.summary!='') "
            f"AND EXISTS (SELECT 1 FROM {pub_je_from} WHERE {pub_je_val}=?)))"
        )
        granted = (
            "EXISTS (SELECT 1 FROM authorization_records a "
            f"WHERE a.tenant_id={alias}.tenant_id AND a.domain_id={alias}.domain_id "
            f"AND (a.object_ref={alias}.entry_id OR a.object_ref='*') "
            "AND (a.grantee=? OR (a.tenant_id=? AND a.grantee=?)) "
            "AND a.status='active' AND (a.expires_at IS NULL OR a.expires_at>?) "
            f"AND EXISTS (SELECT 1 FROM {grant_je_from} WHERE {grant_je_val}=?) "
            "AND NOT EXISTS (SELECT 1 FROM social_authorizations s "
            "WHERE s.auth_id=a.auth_id AND s.recipient_domain!=?))"
        )
        grant_params = (
            f"{self.tenant_id}:{self.actor}",
            self.tenant_id,
            self.actor,
            time.time(),
            self.purpose,
            self.domain_id,
        )
        params: tuple
        if self.scope == "public":
            visibility, params = published, (self.purpose,)
        elif self.scope == "network":
            visibility, params = (
                f"({owned} OR {granted} OR {published})",
                (self.tenant_id, *grant_params, self.purpose),
            )
        else:
            visibility, params = (
                f"({owned} OR {granted})",
                (self.tenant_id, *grant_params),
            )
        levels = ("L1", "L2", "L3", "L3D", "L4", "L5")
        if self.visibility_ceiling not in levels:
            raise ValueError("非法可见性上限")
        allowed_levels = levels[: levels.index(self.visibility_ceiling) + 1]
        ceiling = ",".join("?" for _ in allowed_levels)
        from .policies import substrate_defaults

        policy_set = self.policy_set if self.policy_set is not None else substrate_defaults()
        grants_sql, grants_args = policy_set.compose(self, alias)
        return (
            f"{grants_sql} AND {visibility} AND {alias}.gray_forgotten=0 AND {alias}.stale=0 "
            f"AND {alias}.visibility IN ({ceiling}) "
            f"AND (({alias}.visibility!='L1' AND {alias}.injected_suspect=0) "
            f"OR ({alias}.tenant_id=? AND {alias}.domain_id=?)) "
            f"AND ({alias}.visibility NOT IN ('L4','L5') OR {published})",
            (*grants_args, *params, *allowed_levels, self.tenant_id, self.domain_id, self.purpose),
        )

    def raw_predicate(self, alias: str = "p") -> tuple[str, tuple]:
        """原文层谓词（grep 捞回/模型出站）：原文归属授权 + agent 层约束（策略组合）。"""
        from .policies import substrate_defaults

        policy_set = self.policy_set if self.policy_set is not None else substrate_defaults()
        return policy_set.compose_raw(self, alias)

    def eligible_entries(self) -> tuple[str, tuple]:
        where, params = self.predicate()
        return f"SELECT e.entry_id FROM memory_entries e WHERE {where}", params


def transactional(method):
    """治理写入失败也回滚，防止 bool 失败返回遗留半次更新。"""
    from functools import wraps

    @wraps(method)
    def call(input, output, context, tenant, metrics, evolution):
        try:
            with context.deps["store"].db.transaction():
                ok = method(input, output, context, tenant, metrics, evolution)
                if not ok:
                    raise RejectedTransaction()
                return True
        except RejectedTransaction:
            return False

    return call


class RejectedTransaction(Exception):
    """协议明确拒绝，在保持 Evolution 原因的同时撤销事务。"""
