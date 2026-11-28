"""SQLite 持久化仓储（三分离·数据侧，ADR-004 lite 档必需槽位的真实现）。

真源为 SQLite（WAL）。业务对象按需从数据库读取，进程间不共享可变缓存。
条目/片段与全文索引、向量更新在同一事务提交，见 schemas/sqlite_core_tables.sql。

infra 技术动作（豁免五段，_00.conventions.signature_exemptions）。
"""

from __future__ import annotations

import json
import time
from functools import wraps
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from metamemory_framework.resources import asset_path
from metamemory_framework.stores.sqlite_impl import (
    SqliteDb,
    blob_to_vec,
    vec_to_blob,
)

from .models import (
    AssociationEdge,
    AuthorizationRecord,
    Entity,
    IntentRecord,
    MemoryEntry,
    MemoryEpisode,
    PublishedItem,
    Segment,
)
from .repository import SqlRows

CORE_SCHEMA = asset_path("schemas/sqlite_core_tables.sql")


def _NOW():
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _load(text: str | None, default):
    if not text:
        return default
    return json.loads(text)


def atomic(method):
    @wraps(method)
    def committed(self, *args, **kwargs):
        with self.db.transaction():
            return method(self, *args, **kwargs)

    return committed


def memory_atomic(method):
    @wraps(method)
    def committed(self, entry, *args, **kwargs):
        with self.db.transaction(lock_key="memory-policy:" + entry.entry_id):
            return method(self, entry, *args, **kwargs)

    return committed


def intent_atomic(method):
    @wraps(method)
    def committed(self, intent, *args, **kwargs):
        with self.db.transaction(lock_key="intent:" + intent.entry_id):
            return method(self, intent, *args, **kwargs)

    return committed


class PersistentMemoryStore:
    """写穿式核心仓储：接口与 MemoryStore 完全一致，真源在 SQLite 文件。

    原文层加密（_04 安全基线）：文件库强制 DEK/KEK 加密 episodes.content（证据层
    最敏感字段，落库即密文）；:memory: 测试实例无落盘可保护 → 显式豁免（非降级路径）。
    """

    def __init__(self, db_path=":memory:", keystore=None, object_store=None, episodes_in_object_store=False) -> None:
        if not isinstance(db_path, (str, Path)):
            self.db = db_path
            self.db.ensure_schema(CORE_SCHEMA)  # 核心表分离装载（ADR-002）
        else:
            self.db = SqliteDb(db_path, schemas=[])  # 仅建连接；核心表随后装载
            self.db.ensure_schema(CORE_SCHEMA)
        # 基底当前 SQL 依赖面（ADR-007 R2 如实登记，逐文件解耦阶段）：
        #   nlp——摄取管道标注（基底长期拥有）；
        #   layer——读路径谓词 layer_predicate JOIN 产品表（R3 读策略 SPI 后归包装载）；
        #   social——save_intent 级联读 social_authorizations（R5 领域事件后归包装载）；
        #   auth——credential_policy.owner_live_sql JOIN accounts 活性谓词（R3 策略化后归包装载）；
        #   opportunity/followup——已归包（packs/* 安装时装载，基底零引用）。
        self.db.ensure_schema(CORE_SCHEMA.with_name("sqlite_nlp_tables.sql"))
        self.db.ensure_schema(CORE_SCHEMA.with_name("sqlite_layer_tables.sql"))
        self.db.ensure_schema(CORE_SCHEMA.with_name("sqlite_social_tables.sql"))
        self.db.ensure_schema(CORE_SCHEMA.with_name("sqlite_auth_tables.sql"))
        # 事件正本（v1.1 P2）：内存面行镜像捕获（触发器式，双方言；含裸 SQL 写路径）
        from .event_journal import install_event_capture

        install_event_capture(self.db)
        if keystore is not None:
            self.keystore = keystore
        elif str(self.db.db_path) == ":memory:":
            self.keystore = None  # 进程内实例：无落盘（三分离边界，见模块 docstring）
        else:
            from metamemory_framework.security.dek import TenantKeyStore

            self.keystore = TenantKeyStore(self.db, self.db.db_path.parent)  # 文件库强制加密
        # ADR-013 原文对象化：on=密文分块出对象槽（PG 只存块引用）；仅支持加密路径（:memory: 无 DEK → 拒绝）
        if episodes_in_object_store and object_store is None:
            raise ValueError("episodes_in_object_store 需要 object_store 槽位")
        if episodes_in_object_store and self.keystore is None:
            raise ValueError("episodes_in_object_store 仅支持加密存储路径（文件库）")
        self.object_store = object_store
        self.episodes_in_object_store = bool(episodes_in_object_store and object_store is not None)
        # chg-013 信任栈：逐条签名（文件库有 KEK 体系才可用；:memory: 显式豁免）
        self.signing = None
        if self.keystore is not None:
            from metamemory_framework.security.signing import TenantSigningKeys

            self.signing = TenantSigningKeys(self.db, self.keystore)
        self.episodes: SqlRows[MemoryEpisode] = SqlRows(self.db, "memory_episodes", "episode_id", self._decode_episode)
        self.segments: SqlRows[Segment] = SqlRows(self.db, "segments", "segment_id", self._decode_segment)
        self.entries: SqlRows[MemoryEntry] = SqlRows(self.db, "memory_entries", "entry_id", self._decode_entry)
        self.authz: SqlRows[AuthorizationRecord] = SqlRows(
            self.db, "authorization_records", "auth_id", self._decode_authz
        )
        self.published: SqlRows[PublishedItem] = SqlRows(self.db, "published_items", "item_id", self._decode_published)
        self.intents: SqlRows[IntentRecord] = SqlRows(self.db, "intent_details", "entry_id", self._decode_intent)
        self.entities: SqlRows[Entity] = SqlRows(self.db, "entities", "id", self._decode_entity)

    @property
    def edges(self):
        return SqlRows(self.db, "association_edges", "edge_id", self._decode_edge).values()

    def next_id(self, prefix: str) -> str:
        from uuid import uuid4

        return f"{prefix}_{uuid4().hex}"

    def find_episode(self, tenant_id: str, domain_id: str, source_uri: str):
        rows = self.db.query(
            "SELECT * FROM memory_episodes WHERE tenant_id=? AND source_uri=? AND domain_id=?",
            (tenant_id, source_uri, domain_id),
        )
        return self._decode_episode(rows[0]) if rows else None

    def duplicate_episodes(self, content_hash: str, tenant_id: str, domain_id: str):
        return [
            row["episode_id"]
            for row in self.db.query(
                "SELECT episode_id FROM memory_episodes WHERE content_hash=? AND tenant_id=? AND domain_id=?",
                (content_hash, tenant_id, domain_id),
            )
        ]

    def find_entries(self, subject=None, predicate=None, tenant_id=None, domain_id=None):
        clauses, params = [], []
        for field, value in (
            ("subject", subject),
            ("predicate", predicate),
            ("tenant_id", tenant_id),
            ("domain_id", domain_id),
        ):
            if value is not None:
                clauses.append(f"{field}=?")
                params.append(value)
        return [
            self._decode_entry(row)
            for row in self.db.query(
                "SELECT * FROM memory_entries" + (" WHERE " + " AND ".join(clauses) if clauses else ""),
                params,
            )
        ]

    def entries_of(self, episode_id: str):
        return [
            self._decode_entry(row)
            for row in self.db.query("SELECT * FROM memory_entries WHERE anchor_episode=?", (episode_id,))
        ]

    def get_intent(self, entry_id: str):
        return self.intents.get(entry_id)

    @staticmethod
    def normalize_alias(name: str) -> str:
        return name.strip().lower()

    def resolve_entity(self, name: str, tenant_id: str):
        rows = self.db.query(
            ("SELECT e.* FROM entities e JOIN entity_aliases a ON a.entity_id=e.id WHERE a.alias=? AND e.tenant_id=?"),
            (self.normalize_alias(name), tenant_id),
        )
        hits = [self._decode_entity(row) for row in rows]
        return ("match" if len(hits) == 1 else "abstain" if hits else "new"), hits

    def create_entity(self, tenant_id: str, name: str, entity_type: str = ""):
        return self.save_entity(
            Entity(
                entity_id=self.next_id("ent"),
                tenant_id=tenant_id,
                canonical_name=name.strip(),
                entity_type=entity_type,
                mention_count=1,
            )
        )

    def _decode_episode(self, row):
        access = self.db.query("SELECT * FROM episode_access WHERE episode_id=?", (row["episode_id"],))
        policy = dict(access[0]) if access else {}
        return MemoryEpisode(
            owner_actor=policy.get("owner_actor", ""),
            memory_layer=policy.get("memory_layer", "sensitive"),
            episode_id=row["episode_id"],
            tenant_id=row["tenant_id"],
            domain_id=row["domain_id"],
            source_uri=row["source_uri"],
            content=self._decrypt_episode(row).decode("utf-8") if row["content_encrypted"] else (row["content"] or ""),
            actor=row["actor"],
            occurred_at=row["occurred_at"],
            topics=_load(row["topics"], []),
        )

    def _decode_segment(self, row):
        return Segment(
            segment_id=row["segment_id"],
            episode_id=row["episode_id"],
            text=row["text"],
            span=(row["span_start"], row["span_end"]),
            basis=row["basis"],
            param_version=row["param_version"],
        )

    def _decode_entry(self, row):
        access = self.db.query("SELECT * FROM memory_access WHERE entry_id=?", (row["entry_id"],))
        policy = dict(access[0]) if access else {}
        return MemoryEntry(
            owner_actor=policy.get("owner_actor", ""),
            memory_layer=policy.get("memory_layer", "sensitive"),
            policy_revision=policy.get("revision", 0),
            profile_state=policy.get("profile_state", "draft"),
            profile_audience=policy.get("profile_audience", "contacts"),
            entry_id=row["entry_id"],
            tenant_id=row["tenant_id"],
            domain_id=row["domain_id"],
            subject=row["subject"] or "",
            predicate=row["predicate"] or "",
            object_value=row["object_value"],
            entry_type=row["entry_type"],
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            learned_at=row["learned_at"],
            supersedes=row["supersedes"],
            anchor_episode=row["anchor_episode"] or "",
            anchor_span=(row["anchor_start"], row["anchor_end"]),
            source_level=row["source_level"],
            confidence=row["confidence"],
            visibility=row["visibility"],
            strength=row["strength"],
            last_recall_at=row["last_recall_at"],
            embedding=blob_to_vec(row["embedding"]),
            embedding_model=row["embedding_model"] or "",
            injected_suspect=bool(row["injected_suspect"]),
            gray_forgotten=bool(row["gray_forgotten"]),
            stale=bool(row["stale"]),
            conflict_pending=bool(row["conflict_pending"]),
            entity_id=row["entity_id"] or "",
        )

    def _decode_edge(self, row):
        return AssociationEdge(
            edge_id=row["edge_id"],
            edge_type=row["edge_type"],
            src_id=row["src_id"],
            dst_id=row["dst_id"],
            weight=row["weight"],
            confidence=row["confidence"],
            evidence=_load(row["evidence"], {}),
        )

    def _decode_authz(self, row):
        return AuthorizationRecord(
            auth_id=row["auth_id"],
            grantee=row["grantee"],
            object_ref=row["object_ref"],
            level=row["level"],
            purpose=row["purpose"],
            allowed_purposes=_load(row["allowed_purposes"], []),
            expires_at=row["expires_at"],
            status=row["status"],
            tenant_id=row["tenant_id"] or "",
            domain_id=row["domain_id"] or "",
        )

    def _decode_published(self, row):
        return PublishedItem(
            item_id=row["item_id"],
            entry_id=row["entry_id"],
            level=row["level"],
            allowed_purposes=_load(row["allowed_purposes"], []),
            review_status=row["review_status"],
            published_at=row["published_at"],
            withdraw_deadline=row["withdraw_deadline"],
            summary=row["summary"] or "",
        )

    def _decode_intent(self, row):
        return IntentRecord(
            intent_id=f"intent_{row['entry_id']}",
            entry_id=row["entry_id"],
            state=row["state"],
            ttl_expires_at=row["ttl_expires_at"],
            visibility=row["visibility"],
            expected_response=row["expected_response"],
            origin=row["origin"],
        )

    def _decode_entity(self, row):
        return Entity(
            entity_id=row["id"],
            tenant_id=row["tenant_id"],
            canonical_name=row["canonical_name"],
            entity_type=row["entity_type"] or "",
            mention_count=row["mention_count"],
        )

    @atomic
    def add_episode(self, episode: MemoryEpisode) -> MemoryEpisode:
        """原文落袋：文件库强制 AES-256-GCM 加密（证据层最敏感字段，落库即密文）。

        ADR-013 对象化路径：密文分块出对象槽（put 先于本事务提交=块先持久；
        事务回滚仅留孤儿块，GC 归运维数据面），PG 行只存块引用，同租户内同 hash 幂等合并。
        """
        encrypted = None
        key_version = 1
        content_column: str | None = episode.content
        if self.keystore is not None:
            import os

            cipher = self.keystore.get(episode.tenant_id)
            key_version = self.keystore.current_version(episode.tenant_id)
            nonce = os.urandom(12)
            encrypted = nonce + cipher.encrypt(
                nonce,
                episode.content.encode("utf-8"),
                aad=episode.episode_id.encode("utf-8"),
            )
            content_column = None  # 明文不落盘（真源=密文）
        chunk_refs: list[tuple[str, int]] = []
        if self.episodes_in_object_store:
            if not encrypted:
                raise ValueError("对象化路径必须先完成加密（明文不落盘不落对象）")
            chunks = self.object_store.split(encrypted)
            for chunk_hash, chunk in chunks:  # 块先持久：DB 提交前对象已在（引用与字节一致）
                self.object_store.put(f"episodes/{episode.tenant_id}", chunk_hash, chunk)
            chunk_refs = [(chunk_hash, len(chunk)) for chunk_hash, chunk in chunks]
            encrypted = None  # 字节出库；真源=对象块（hash 引用可验完整性）
        self.db.execute(
            (
                "INSERT INTO memory_episodes(episode_id, tenant_id, domain_id, source_uri, content, "
                "actor, occurred_at, topics, content_hash, content_encrypted, content_key_version, "
                "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(episode_id) DO UPDATE SET "
                "tenant_id=excluded.tenant_id, domain_id=excluded.domain_id, "
                "source_uri=excluded.source_uri, content=excluded.content, actor=excluded.actor, "
                "occurred_at=excluded.occurred_at, topics=excluded.topics, "
                "content_hash=excluded.content_hash, content_encrypted=excluded.content_encrypted, "
                "content_key_version=excluded.content_key_version"
            ),
            (
                episode.episode_id,
                episode.tenant_id,
                episode.domain_id,
                episode.source_uri,
                content_column,
                episode.actor,
                episode.occurred_at,
                _dump(episode.topics),
                episode.content_hash(),
                encrypted,
                key_version,
                _NOW(),
            ),
        )
        for index, (chunk_hash, byte_size) in enumerate(chunk_refs):
            self.db.execute(
                "INSERT INTO episode_chunks(episode_id,chunk_index,chunk_hash,byte_size) VALUES(?,?,?,?) "
                "ON CONFLICT(episode_id,chunk_index) DO UPDATE SET chunk_hash=excluded.chunk_hash, "
                "byte_size=excluded.byte_size",
                (episode.episode_id, index, chunk_hash, byte_size),
            )
        if episode.owner_actor:
            self.db.execute(
                "INSERT INTO episode_access(episode_id,owner_actor,memory_layer) VALUES(?,?,?) "
                "ON CONFLICT(episode_id) DO NOTHING",
                (episode.episode_id, episode.owner_actor, episode.memory_layer),
            )
        # chg-018 R3：delegated 标记（agent 行为 vs 本人行为）
        if episode.owner_actor:
            deleg_rows = self.db.query(
                "SELECT c.principal_kind FROM credential_owners c "
                "JOIN api_keys k ON k.key_hash=c.credential_id "
                "WHERE c.owner_actor=? AND k.actor=? LIMIT 1",
                (episode.owner_actor, episode.actor),
            )
            delegated = deleg_rows and deleg_rows[0]["principal_kind"] == "agent"
            self.db.execute(
                "INSERT INTO episode_delegation(episode_id,delegated) VALUES(?,?) "
                "ON CONFLICT(episode_id) DO UPDATE SET delegated=excluded.delegated",
                (episode.episode_id, 1 if delegated else 0),
            )
        if self.signing is not None:  # chg-013 R1：逐条签名（同事务；密文 hash 为核，不触原文）
            self.signing.sign_episode(
                episode.episode_id, episode.tenant_id, episode.content_hash(), episode.actor, episode.occurred_at
            )
        return episode

    def _decrypt_episode(self, row) -> bytes:
        """按密文版本解密原文（读路径；轮转后旧版本经 tenant_deks 历史解开）。

        ADR-013 对象化行（content_encrypted 为空）：按块引用重组——逐块验 hash，
        hash 不符=对象损坏，显式报错不静默降级。
        """
        cipher = self.keystore.get(row["tenant_id"], int(row["content_key_version"]))
        blob = row["content_encrypted"]
        if blob is None:
            refs = self.db.query(
                "SELECT chunk_hash FROM episode_chunks WHERE episode_id=? ORDER BY chunk_index",
                (row["episode_id"],),
            )
            if not refs:
                raise ValueError(f"OBJ-5310: episode {row['episode_id']} 无密文也无块引用（数据不一致）")
            parts = []
            for ref in refs:
                chunk_hash = ref["chunk_hash"]
                chunk = self.object_store.get(f"episodes/{row['tenant_id']}", chunk_hash)
                import hashlib

                if hashlib.sha256(chunk).hexdigest() != chunk_hash:
                    raise ValueError(f"OBJ-5311: episode {row['episode_id']} 块 {chunk_hash[:12]} 完整性校验失败")
                parts.append(chunk)
            blob = b"".join(parts)
        plaintext: bytes = cipher.decrypt(blob[:12], blob[12:], aad=row["episode_id"].encode("utf-8"))
        return plaintext

    @atomic
    def add_segment(self, segment: Segment) -> Segment:
        self.db.execute(
            (
                "INSERT INTO segments(segment_id, episode_id, text, span_start, span_end, basis, "
                "param_version) VALUES(?,?,?,?,?,?,?) ON CONFLICT(segment_id) DO UPDATE SET "
                "episode_id=excluded.episode_id, text=excluded.text, span_start=excluded.span_start, "
                "span_end=excluded.span_end, basis=excluded.basis, param_version=excluded.param_version"
            ),
            (
                segment.segment_id,
                segment.episode_id,
                segment.text,
                segment.span[0],
                segment.span[1],
                segment.basis,
                segment.param_version,
            ),
        )
        self.db.fulltext_store().index("segments", segment.segment_id, segment.text)
        return segment

    @memory_atomic
    def add_entry(self, entry: MemoryEntry) -> MemoryEntry:
        existing = self.entries.get(entry.entry_id)
        if existing is not None and existing.object_value != entry.object_value:
            self.db.execute(
                "UPDATE published_items SET review_status='withdrawn' WHERE entry_id=?",
                (entry.entry_id,),
            )
            self.db.execute("DELETE FROM vectors WHERE ns='entries' AND doc_id=?", (entry.entry_id,))
        self.db.execute(
            (
                "INSERT INTO memory_entries(entry_id, tenant_id, domain_id, subject, predicate, "
                "object_value, entry_type, valid_from, valid_to, learned_at, supersedes, anchor_episode, "
                "anchor_start, anchor_end, source_level, confidence, visibility, strength, "
                "last_recall_at, embedding, embedding_model, injected_suspect, gray_forgotten, stale, "
                "conflict_pending, entity_id, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(entry_id) DO "
                "UPDATE SET tenant_id=excluded.tenant_id, domain_id=excluded.domain_id, "
                "subject=excluded.subject, predicate=excluded.predicate, "
                "object_value=excluded.object_value, entry_type=excluded.entry_type, "
                "valid_from=excluded.valid_from, valid_to=excluded.valid_to, "
                "learned_at=excluded.learned_at, supersedes=excluded.supersedes, "
                "anchor_episode=excluded.anchor_episode, anchor_start=excluded.anchor_start, "
                "anchor_end=excluded.anchor_end, source_level=excluded.source_level, "
                "confidence=excluded.confidence, visibility=excluded.visibility, "
                "strength=excluded.strength, last_recall_at=excluded.last_recall_at, "
                "embedding=excluded.embedding, embedding_model=excluded.embedding_model, "
                "injected_suspect=excluded.injected_suspect, gray_forgotten=excluded.gray_forgotten, "
                "stale=excluded.stale, conflict_pending=excluded.conflict_pending, "
                "entity_id=excluded.entity_id"
            ),
            (
                entry.entry_id,
                entry.tenant_id,
                entry.domain_id,
                entry.subject,
                entry.predicate,
                entry.object_value,
                entry.entry_type,
                entry.valid_from,
                entry.valid_to,
                entry.learned_at,
                entry.supersedes,
                entry.anchor_episode or None,
                entry.anchor_span[0],
                entry.anchor_span[1],
                entry.source_level,
                entry.confidence,
                entry.visibility,
                entry.strength,
                entry.last_recall_at,
                vec_to_blob(entry.embedding) if entry.embedding is not None else None,
                entry.embedding_model,
                int(entry.injected_suspect),
                int(entry.gray_forgotten),
                int(entry.stale),
                int(entry.conflict_pending),
                entry.entity_id,
                _NOW(),
            ),
        )
        policy = self.db.query("SELECT * FROM memory_access WHERE entry_id=?", (entry.entry_id,))
        if policy:
            old = dict(policy[0])
            changed = existing is not None and any(
                getattr(existing, k) != getattr(entry, k)
                for k in (
                    "object_value",
                    "valid_to",
                    "subject",
                    "predicate",
                    "anchor_episode",
                    "anchor_span",
                    "stale",
                    "gray_forgotten",
                    "conflict_pending",
                )
            )
            if changed:
                self.db.execute(
                    "UPDATE memory_access SET revision=revision+1,profile_state=CASE WHEN memory_layer='profile' "
                    "THEN 'stale' ELSE profile_state END WHERE entry_id=?",
                    (entry.entry_id,),
                )
            entry.owner_actor, entry.memory_layer = old["owner_actor"], old["memory_layer"]
        else:
            origin: MemoryEntry | MemoryEpisode | None = (
                self.entries.get(entry.supersedes) if entry.supersedes else None
            )
            if origin is None and entry.anchor_episode:
                origin = self.episodes.get(entry.anchor_episode)
            if origin is not None:
                entry.owner_actor, entry.memory_layer = origin.owner_actor, origin.memory_layer
            if entry.owner_actor:
                self.db.execute(
                    "INSERT INTO memory_access(entry_id,owner_actor,memory_layer,profile_audience) VALUES(?,?,?,?)",
                    (entry.entry_id, entry.owner_actor, entry.memory_layer, entry.profile_audience),
                )
        self.index_entry(entry)
        return self.entries[entry.entry_id]

    def index_entry(self, entry: MemoryEntry) -> None:
        text = entry.object_value
        if entry.visibility == "L4":
            rows = self.db.query(
                (
                    "SELECT summary FROM published_items WHERE entry_id=? AND level='L4' AND "
                    "review_status='published' ORDER BY published_at DESC LIMIT 1"
                ),
                (entry.entry_id,),
            )
            text = rows[0]["summary"] if rows else ""
        self.db.fulltext_store().index("entries", entry.entry_id, text)

    @atomic
    def add_edge(self, edge: AssociationEdge) -> AssociationEdge:
        edge.edge_id = "edge_" + uuid5(NAMESPACE_URL, f"{edge.src_id}:{edge.dst_id}:{edge.edge_type}").hex
        src = self.entries.get(edge.src_id)
        self.db.execute(
            (
                "INSERT INTO association_edges(edge_id, tenant_id, edge_type, src_id, dst_id, weight, "
                "confidence, evidence, valid_from, created_at) VALUES(?,?,?,?,?,?,?,?,?,?) ON "
                "CONFLICT(src_id, dst_id, edge_type) DO UPDATE SET tenant_id=excluded.tenant_id, "
                "edge_type=excluded.edge_type, src_id=excluded.src_id, dst_id=excluded.dst_id, "
                "weight=excluded.weight, confidence=excluded.confidence, evidence=excluded.evidence, "
                "valid_from=excluded.valid_from"
            ),
            (
                edge.edge_id,
                src.tenant_id if src else "",
                edge.edge_type,
                edge.src_id,
                edge.dst_id,
                edge.weight,
                edge.confidence,
                _dump(edge.evidence),
                _NOW(),
                _NOW(),
            ),
        )
        return edge

    @atomic
    def supersede(self, old: MemoryEntry, new: MemoryEntry) -> MemoryEntry:
        with self.db.transaction():
            old.valid_to = new.valid_from
            new.supersedes = old.entry_id
            self.db.execute(
                "UPDATE memory_entries SET valid_to=? WHERE entry_id=?",
                (old.valid_to, old.entry_id),
            )
            self.db.execute("UPDATE memory_access SET revision=revision+1 WHERE entry_id=?", (old.entry_id,))
            self.add_entry(new)
            self.add_edge(
                AssociationEdge(
                    edge_id=self.next_id("edge"),
                    edge_type="supersedes",
                    src_id=new.entry_id,
                    dst_id=old.entry_id,
                    evidence={"rule": "same_subject_predicate"},
                )
            )
        return new

    # ---- 治理动作（S2 manage 动词的存储面；调用方负责审计留痕）----

    def touch_entry(self, entry: MemoryEntry) -> None:
        """检索命中：重置再巩固窗口锚点（约束 11），写穿。"""
        self.db.execute(
            "UPDATE memory_entries SET last_recall_at=? WHERE entry_id=?",
            (entry.last_recall_at, entry.entry_id),
        )

    @atomic
    def set_entry_visibility(self, entry: MemoryEntry) -> None:
        self.db.execute(
            "UPDATE memory_entries SET visibility=? WHERE entry_id=?",
            (entry.visibility, entry.entry_id),
        )
        self.db.execute(
            "UPDATE published_items SET review_status='withdrawn' WHERE entry_id=? AND level!=?",
            (entry.entry_id, entry.visibility),
        )
        self.index_entry(entry)
        self.db.execute("DELETE FROM vectors WHERE ns='entries' AND doc_id=?", (entry.entry_id,))

    @atomic
    def set_entry_embedding(self, entry: MemoryEntry) -> None:

        cur = self.db.execute(
            (
                "UPDATE memory_entries SET embedding=?, embedding_model=? WHERE entry_id=? AND "
                "object_value=? AND visibility!='L4'"
            ),
            (
                vec_to_blob(entry.embedding) if entry.embedding is not None else None,
                entry.embedding_model,
                entry.entry_id,
                entry.object_value,
            ),
        )
        if not cur.rowcount:
            return
        vectors = self.db.vector_store()
        if entry.embedding is None:
            vectors.remove("entries", entry.entry_id)
        else:
            vectors.upsert("entries", [(entry.entry_id, entry.embedding)])

    def set_entry_stale(self, entry: MemoryEntry) -> None:
        """血缘回溯标记写穿（recompute 管道 collect/clear 消费）。"""
        self.db.execute(
            "UPDATE memory_entries SET stale=? WHERE entry_id=?",
            (int(entry.stale), entry.entry_id),
        )

    def set_entry_strength(self, entry: MemoryEntry) -> None:
        """强度写穿（consolidate.strength_refresh 衰减重算）。"""
        self.db.execute(
            "UPDATE memory_entries SET strength=? WHERE entry_id=?",
            (entry.strength, entry.entry_id),
        )

    def gray_forget(self, entry_id: str) -> bool:
        """灰色遗忘：降权可恢复（strength=0 + 标记；检索路排除）。"""
        entry = self.entries.get(entry_id)
        if entry is None:
            return False
        entry.gray_forgotten = True
        entry.strength = 0.0
        self.db.execute(
            "UPDATE memory_entries SET gray_forgotten=1, strength=0 WHERE entry_id=?",
            (entry_id,),
        )
        self.db.execute("UPDATE memory_access SET revision=revision+1 WHERE entry_id=?", (entry_id,))
        return True

    def restore_gray(self, entry_id: str) -> bool:
        entry = self.entries.get(entry_id)
        if entry is None or not entry.gray_forgotten:
            return False
        entry.gray_forgotten = False
        entry.strength = 1.0
        self.db.execute(
            "UPDATE memory_entries SET gray_forgotten=0, strength=1 WHERE entry_id=?",
            (entry_id,),
        )
        return True

    @atomic
    def hard_forget(self, entry_id: str) -> dict:
        """硬遗忘（唯一真删除）：条目 + 双向边 + 指向它的 supersedes 引用级联清除。"""
        removed = {"edges": 0, "supersedes_refs": 0}
        with self.db.transaction() as conn:
            removed["supersedes_refs"] = conn.execute(
                "UPDATE memory_entries SET supersedes=NULL WHERE supersedes=?",
                (entry_id,),
            ).rowcount
            # 派生条目的证据已删除：立即退出所有检索面，交由 recompute 决定是否能重建。
            conn.execute(
                (
                    "WITH RECURSIVE affected(id) AS (SELECT ? UNION SELECT a.src_id FROM association_edges a "
                    "JOIN affected d ON a.dst_id=d.id WHERE a.edge_type IN ('derived','causal','semantic')) "
                    "UPDATE memory_entries SET stale=1 WHERE entry_id IN (SELECT id FROM affected)"
                ),
                (entry_id,),
            )
            removed["edges"] = conn.execute(
                "DELETE FROM association_edges WHERE src_id=? OR dst_id=?",
                (entry_id, entry_id),
            ).rowcount
            conn.execute("DELETE FROM fts_docs WHERE ns='entries' AND doc_id=?", (entry_id,))
            conn.execute("DELETE FROM vectors WHERE ns='entries' AND doc_id=?", (entry_id,))
            conn.execute("DELETE FROM graph_edges WHERE src=? OR dst=?", (entry_id, entry_id))
            conn.execute("DELETE FROM authorization_records WHERE object_ref=?", (entry_id,))
            conn.execute(
                "DELETE FROM conflict_queue WHERE src_entry=? OR dst_entry=?",
                (entry_id, entry_id),
            )
            conn.execute("DELETE FROM memory_entries WHERE entry_id=?", (entry_id,))
        return removed

    def add_visibility_event(
        self,
        entry_id: str,
        domain_id: str,
        from_level: str | None,
        to_level: str,
        confirm_ref: str | None,
    ) -> int:
        cur = self.db.execute(
            (
                "INSERT INTO visibility_events(entry_id, domain_id, from_level, to_level, confirm_ref, "
                "created_at) VALUES(?,?,?,?,?,?)"
            ),
            (entry_id, domain_id, from_level, to_level, confirm_ref, _NOW()),
        )
        return int(cur.lastrowid or 0)

    # ---- 授权 / 发布 / 意图 ----

    @atomic
    def save_authz(self, record: AuthorizationRecord) -> AuthorizationRecord:
        self.db.execute(
            (
                "INSERT INTO authorization_records(auth_id, tenant_id, domain_id, grantee, object_ref, "
                "level, purpose, allowed_purposes, expires_at, status, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(auth_id) DO UPDATE SET "
                "tenant_id=excluded.tenant_id, domain_id=excluded.domain_id, grantee=excluded.grantee, "
                "object_ref=excluded.object_ref, level=excluded.level, purpose=excluded.purpose, "
                "allowed_purposes=excluded.allowed_purposes, expires_at=excluded.expires_at, "
                "status=excluded.status"
            ),
            (
                record.auth_id,
                record.tenant_id,
                record.domain_id,
                record.grantee,
                record.object_ref,
                record.level,
                record.purpose,
                _dump(record.allowed_purposes),
                record.expires_at,
                record.status,
                _NOW(),
            ),
        )
        return record

    @atomic
    def save_published(self, item: PublishedItem) -> PublishedItem:
        self.db.execute(
            (
                "INSERT INTO published_items(item_id, entry_id, level, allowed_purposes, review_status, "
                "summary, published_at, withdraw_deadline) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(item_id) "
                "DO UPDATE SET entry_id=excluded.entry_id, level=excluded.level, "
                "allowed_purposes=excluded.allowed_purposes, review_status=excluded.review_status, "
                "summary=excluded.summary, published_at=excluded.published_at, "
                "withdraw_deadline=excluded.withdraw_deadline"
            ),
            (
                item.item_id,
                item.entry_id,
                item.level,
                _dump(item.allowed_purposes),
                item.review_status,
                item.summary,
                item.published_at,
                item.withdraw_deadline,
            ),
        )
        entry = self.entries.get(item.entry_id)
        if entry is not None:
            self.index_entry(entry)
        return item

    @intent_atomic
    def save_intent(self, intent: IntentRecord) -> IntentRecord:
        if not intent.intent_id:
            intent.intent_id = f"intent_{intent.entry_id}"
        self.db.execute(
            (
                "INSERT INTO intent_details(entry_id, state, ttl_expires_at, visibility, "
                "expected_response, origin, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?) ON "
                "CONFLICT(entry_id) DO UPDATE SET state=excluded.state, "
                "ttl_expires_at=excluded.ttl_expires_at, visibility=excluded.visibility, "
                "expected_response=excluded.expected_response, origin=excluded.origin, "
                "updated_at=excluded.updated_at"
            ),
            (
                intent.entry_id,
                intent.state,
                intent.ttl_expires_at,
                intent.visibility,
                intent.expected_response,
                intent.origin,
                time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(intent.created_at)),
                time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(intent.updated_at)),
            ),
        )
        # A changed declaration needs an explicit new contact share; do not retain stale intent permissions.
        # social_authorizations 属 social 包（ADR-007）：包缺席（直连仓储单测）时无联系授权可撤，
        # 级联跳过——R5 以 intent.updated 领域事件承载该级联后移除本守卫。
        try:
            self.db.execute(
                "UPDATE authorization_records SET status='revoked' WHERE auth_id IN "
                "(SELECT auth_id FROM social_authorizations WHERE entry_id=?)",
                (intent.entry_id,),
            )
        except Exception:
            try:
                self.db.query("SELECT 1 FROM social_authorizations LIMIT 1")
            except Exception:
                return intent  # 表不存在 = social 包未装配
            raise
        return intent

    @atomic
    def save_entity(self, entity: Entity) -> Entity:
        self.db.execute(
            (
                "INSERT INTO entities(id, tenant_id, canonical_name, entity_type, mention_count, "
                "created_at) VALUES(?,?,?,?,?,COALESCE((SELECT created_at FROM entities WHERE id=?), ?)) "
                "ON CONFLICT(id) DO UPDATE SET tenant_id=excluded.tenant_id, "
                "canonical_name=excluded.canonical_name, entity_type=excluded.entity_type, "
                "mention_count=excluded.mention_count"
            ),
            (
                entity.entity_id,
                entity.tenant_id,
                entity.canonical_name,
                entity.entity_type,
                entity.mention_count,
                entity.entity_id,
                _NOW(),
            ),
        )
        return entity

    @atomic
    def link_alias(self, entity: Entity, alias: str) -> None:
        key = self.normalize_alias(alias)
        self.db.execute(
            "INSERT INTO entity_aliases(entity_id, alias) VALUES(?,?) ON CONFLICT(entity_id,alias) DO NOTHING",
            (entity.entity_id, key),
        )

    def set_entry_entity(self, entry: MemoryEntry) -> None:
        self.db.execute(
            "UPDATE memory_entries SET entity_id=? WHERE entry_id=?",
            (entry.entity_id, entry.entry_id),
        )
