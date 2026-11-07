"""核心层内存仓储（lite 档 infra）：episodes/segments/entries/edges/authz/published。

full 档由 DataStore/VectorStore/GraphStore 槽位实现替换，仓储接口不变。
本模块为 infra 技术动作（豁免五段，见 _00.conventions.signature_exemptions）。
"""
from __future__ import annotations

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


class MemoryStore:
    """核心层数据资产容器（进程内真源；接口与 full 档仓储对齐）。

    lite 运行档由 persist.PersistentMemoryStore（SQLite 写穿 + 内存索引）承载同一接口；
    本进程内实现供单测与纯内存场景——不是运行档数据面（三分离：数据只落数据目录）。
    """

    def __init__(self) -> None:
        self.episodes: dict[str, MemoryEpisode] = {}
        self.segments: dict[str, Segment] = {}
        self.entries: dict[str, MemoryEntry] = {}
        self.edges: list[AssociationEdge] = []
        self.authz: dict[str, AuthorizationRecord] = {}
        self.published: dict[str, PublishedItem] = {}
        self.intents: dict[str, IntentRecord] = {}
        self.entities: dict[str, Entity] = {}
        self.aliases: dict[str, list[str]] = {}  # 别名(归一) → [entity_id]；>1 = 歧义(abstain)
        self.by_uri: dict[str, str] = {}
        self.dedupe: dict[str, list[str]] = {}
        self.seq = 0

    def next_id(self, prefix: str) -> str:
        self.seq += 1
        return f"{prefix}_{self.seq:06d}"

    def add_episode(self, episode: MemoryEpisode) -> MemoryEpisode:
        self.episodes[episode.episode_id] = episode
        self.by_uri[episode.source_uri] = episode.episode_id
        self.dedupe.setdefault(episode.content_hash(), []).append(episode.episode_id)  # 查重短路索引
        return episode

    def add_segment(self, segment: Segment) -> Segment:
        self.segments[segment.segment_id] = segment
        return segment

    def add_entry(self, entry: MemoryEntry) -> MemoryEntry:
        self.entries[entry.entry_id] = entry
        return entry

    def add_edge(self, edge: AssociationEdge) -> AssociationEdge:
        self.edges.append(edge)
        return edge

    def find_entries(self, subject: str | None = None, predicate: str | None = None) -> list[MemoryEntry]:
        return [
            e for e in self.entries.values()
            if (subject is None or e.subject == subject) and (predicate is None or e.predicate == predicate)
        ]

    def supersede(self, old: MemoryEntry, new: MemoryEntry) -> MemoryEntry:
        """更新 = 关闭旧原子 + supersedes 指针，不删除（双时态模型）。"""
        old.valid_to = new.valid_from
        new.supersedes = old.entry_id
        self.add_edge(AssociationEdge(
            edge_id=self.next_id("edge"), edge_type="supersedes",
            src_id=new.entry_id, dst_id=old.entry_id, evidence={"rule": "same_subject_predicate"},
        ))
        return self.add_entry(new)

    def entries_of(self, episode_id: str) -> list[MemoryEntry]:
        return [e for e in self.entries.values() if e.anchor_episode == episode_id]

    # ---- 授权/发布/意图（写面统一走 save_*：内存实现就地落 dict，持久实现写穿 SQLite）----

    def save_authz(self, record: AuthorizationRecord) -> AuthorizationRecord:
        self.authz[record.auth_id] = record
        return record

    def save_published(self, item: PublishedItem) -> PublishedItem:
        self.published[item.item_id] = item
        return item

    def save_intent(self, intent: IntentRecord) -> IntentRecord:
        if not intent.intent_id:
            intent.intent_id = f"intent_{intent.entry_id}"
        self.intents[intent.entry_id] = intent
        return intent

    def get_intent(self, entry_id: str) -> IntentRecord | None:
        return self.intents.get(entry_id)

    # ---- 实体统一三态（ADR-003 #3：match / new / abstain，弃权=新建）----

    @staticmethod
    def normalize_alias(name: str) -> str:
        return name.strip().lower()

    def resolve_entity(self, name: str) -> tuple[str, list[Entity]]:
        """别名归一解析：0 命中=new 候选、1 命中=match、多命中=abstain（歧义）。"""
        key = self.normalize_alias(name)
        hits = [self.entities[eid] for eid in self.aliases.get(key, []) if eid in self.entities]
        if len(hits) == 1:
            return "match", hits
        if len(hits) > 1:
            return "abstain", hits
        return "new", []

    def create_entity(self, tenant_id: str, name: str, entity_type: str = "") -> Entity:
        entity = Entity(entity_id=self.next_id("ent"), tenant_id=tenant_id,
                        canonical_name=name.strip(), entity_type=entity_type, mention_count=1)
        self.save_entity(entity)
        return entity

    def save_entity(self, entity: Entity) -> Entity:
        self.entities[entity.entity_id] = entity
        return entity

    def link_alias(self, entity: Entity, alias: str) -> None:
        key = self.normalize_alias(alias)
        bucket = self.aliases.setdefault(key, [])
        if entity.entity_id not in bucket:
            bucket.append(entity.entity_id)
