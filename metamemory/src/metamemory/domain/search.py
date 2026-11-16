"""受身份约束的检索仓储；所有查询先限可读集合，再排序/截断。"""

from .repository import ReadScope

READABLE_CONTENT = (
    "CASE WHEN e.visibility='L4' THEN (SELECT p.summary FROM published_items p WHERE "
    "p.entry_id=e.entry_id AND p.review_status='published' ORDER BY p.published_at DESC LIMIT"
    " 1) ELSE e.object_value END"
)


class SearchRepository:
    def __init__(self, store, scope: ReadScope):
        self.store, self.db, self.scope = store, store.db, scope

    def entries(self, where="1=1", params=(), order="e.learned_at DESC", limit=100):
        predicate, identity = self.scope.predicate()
        return [
            self._project(self.store._decode_entry(row))
            for row in self.db.query(
                f"SELECT e.* FROM memory_entries e WHERE {predicate} AND ({where}) ORDER BY {order} LIMIT ?",
                (*identity, *params, limit),
            )
        ]

    def _project(self, entry):
        if entry.visibility == "L4":
            from dataclasses import replace

            rows = self.db.query(
                (
                    "SELECT summary FROM published_items WHERE entry_id=? AND review_status='published' AND "
                    "level='L4' ORDER BY published_at DESC LIMIT 1"
                ),
                (entry.entry_id,),
            )
            return replace(entry, object_value=rows[0]["summary"] if rows else "")
        return entry

    def lexical(self, tokens):
        if not tokens:
            return []
        # 直接使用 bound INSTR，避免 LIKE 中用户输入的 %/_ 变为通配符。
        where = " OR ".join(f"instr(lower({READABLE_CONTENT}), ?)>0" for _ in tokens)
        return self.entries(where, tuple(sorted(tokens)))

    def by_ids(self, ids):
        if not ids:
            return []
        return self.entries("e.entry_id IN (" + ",".join("?" for _ in ids) + ")", tuple(ids))

    def graph(self, direct):
        if not direct:
            return []
        marks = ",".join("?" for _ in direct)
        predicate, identity = self.scope.predicate("s")
        return self.entries(
            f"EXISTS (SELECT 1 FROM association_edges a WHERE a.src_id IN ({marks}) "
            "AND a.dst_id=e.entry_id AND a.edge_type IN ('contextual','temporal')) "
            f"OR (e.entity_id!='' AND e.entity_id IN (SELECT s.entity_id FROM memory_entries s "
            f"WHERE {predicate} AND s.entry_id IN ({marks})))",
            (*direct, *identity, *direct),
            limit=20,
        )

    def published_purposes(self, ids):
        if not ids:
            return {}
        import json

        rows = self.db.query(
            ("SELECT entry_id, allowed_purposes FROM published_items WHERE review_status='published' AND entry_id IN (")
            + ",".join("?" for _ in ids)
            + ")",
            tuple(ids),
        )
        index = {}
        for row in rows:
            index.setdefault(row["entry_id"], []).extend(json.loads(row["allowed_purposes"]))
        return index

    def raw_hits(self, query, tokens, fts):
        from ..protocol.access import raw_predicate

        raw_where, raw_args = raw_predicate(self.scope)
        eligible = (
            (
                "SELECT s.segment_id FROM segments s JOIN memory_episodes p ON p.episode_id=s.episode_id "
                f"WHERE {raw_where}"
            ),
            raw_args,
        )
        if fts is not None:
            ids = [hit["id"] for hit in fts.search("segments", query, k=20, eligible=eligible)]
            if not ids:
                return []
            where = "s.segment_id IN (" + ",".join("?" for _ in ids) + ")"
            params = tuple(ids)
        else:
            if not tokens:
                return []
            where = "(" + " OR ".join("instr(lower(s.text), ?)>0" for _ in tokens) + ")"
            params = tuple(sorted(tokens))
        return self.db.query(
            "SELECT s.*, p.source_uri FROM segments s JOIN memory_episodes p ON p.episode_id=s.episode_id "
            f"WHERE {raw_where} AND {where} LIMIT 20",
            (*raw_args, *params),
        )
