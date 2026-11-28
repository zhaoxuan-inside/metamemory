"""组合根（豁免五段签名）：装配框架 → 注册容器 → 装载流程 → serve。

lite 档：SQLite 持久化数据面（三分离·数据侧，var/ 目录）+ 内嵌执行器；
full 档替换槽位实现（PG 派发/RLS），接口不变。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

# 注册核心层步骤（import 即注册：unified_method 装饰器副作用）
from metamemory.capabilities import PACKS  # noqa: E402  能力包登记处（schema 归属+服务构造）
from metamemory.config import MetaMemoryConfig, load_config, validate_data_dir  # noqa: E402
from metamemory.kernel import Kernel, install_packs  # noqa: E402
from metamemory.memory.ingest import (  # noqa: F401,E402
    consolidate,
    embedding,
    entity,
    extract,
    fastpath,
    nlp,
    organize,
    steps,
)
from metamemory.memory.protocol import actions as _protocol_actions  # noqa: F401,E402  动作表+layers/social 步骤注册
from metamemory.memory.protocol import arbiter, facade, governance, intents  # noqa: F401,E402
from metamemory.memory.protocol.audit import AuditLog  # noqa: E402
from metamemory.memory.protocol.authorization import AuthzRegistry  # noqa: E402
from metamemory.memory.protocol.facade import protocol_add, protocol_search  # noqa: E402
from metamemory.memory.protocol.metering import MeteringLedger  # noqa: E402
from metamemory.memory.query import express, fusion, recall  # noqa: F401,E402
from metamemory_framework.adapters.inference import load_provider
from metamemory_framework.container.types import Evolution
from metamemory_framework.engine.executor import GraphExecutor
from metamemory_framework.engine.graph import pipeline_from_dict, validate_graph
from metamemory_framework.observe.metrics import MetricsImpl
from metamemory_framework.registry.registry import REGISTRY
from metamemory_framework.resources import asset_path
from metamemory_framework.routing import TenantDirectory
from metamemory_framework.stores.fallbacks import cosine_top_k  # noqa: F401  注册算法步骤

FLOWS_DIR = asset_path("flows/core")


def load_flows() -> dict:
    flows = {}
    for path in sorted(FLOWS_DIR.glob("*.json")):
        flows[path.stem] = pipeline_from_dict(json.loads(path.read_text(encoding="utf-8")))
    return flows


def build_composition(
    profile: str | None = None, config: MetaMemoryConfig | None = None, db_path: str | None = None
) -> dict:
    """装配组合根：lite 档单进程全闭环（US-8）。

    三分离接线：数据落 SQLite（db_path 可覆盖，测试传 ':memory:'）；框架槽位
    （journal/queue/call_cache/fts/graph/vector/objects）与核心仓储共享同一 SqliteDb；
    通知三路扇出（advance 落库 / progress 进程内 / webhook 按配置）。
    """
    cfg = config or load_config()
    if profile is not None:
        cfg.profile = profile
    cfg.validate()
    from metamemory.memory.domain.persist import PersistentMemoryStore
    from metamemory_framework.notify.notify import (
        NotifyFanout,
        OutboxNotifier,
        ProgressBus,
        WebhookDispatcher,
    )
    from metamemory_framework.queue.dispatch import SqliteTaskJournal
    from metamemory_framework.stores.sqlite_impl import (
        SqliteCallCache,
        SqliteDb,
        SqliteGraphStore,
        SqliteLockStore,
        SqliteTaskQueue,
    )

    if cfg.storage.backend == "postgres":
        if db_path is not None:
            raise ValueError("PostgreSQL 后端只通过 storage.postgres_dsn 配置，不允许 db_path 降级覆盖")
        from metamemory_framework.stores.postgres import PostgresDb

        data_dir = cfg.storage.resolve_data_dir()
        db = PostgresDb(cfg.storage.postgres_dsn, data_dir, cfg.storage.vector_dimensions, cfg.storage.pool_max_size)
        db_path = str(db.db_path)
        object_root, temp_data = data_dir / "objects", None
    else:
        if db_path is None:
            db_path = str(cfg.storage.resolve_data_dir() / cfg.storage.db_filename)
        if str(db_path) != ":memory:":
            validate_data_dir(Path(db_path).resolve().parent)
        if str(db_path) == ":memory:":
            import tempfile

            temp_data = tempfile.TemporaryDirectory(prefix="metamemory-memory-")
            object_root = Path(temp_data.name) / "objects"
        else:
            temp_data = None
            object_root = Path(db_path).parent / "objects"
        db = SqliteDb(db_path)
    # ADR-013：对象槽位——S3 兼容（MinIO/SeaweedFS）或本地分片 FS（ADR-004 槽位选择）
    from metamemory_framework.stores.sharded_object import ShardedFsObjectStore

    if cfg.storage.s3_endpoint:
        from metamemory_framework.stores.s3_impl import S3ObjectStore

        object_store = S3ObjectStore(
            object_root,
            cfg.storage.s3_endpoint,
            cfg.storage.s3_access_key,
            cfg.storage.s3_secret_key,
            cfg.storage.s3_bucket,
            secure=cfg.storage.s3_secure,
        )
    else:
        object_store = ShardedFsObjectStore(object_root)
    store = PersistentMemoryStore(
        db,
        object_store=object_store,
        episodes_in_object_store=cfg.storage.episodes_in_object_store,
    )
    progress_bus = ProgressBus()
    notify_cfg = cfg.to_dict().get("notify", {})
    webhook = WebhookDispatcher(
        db,
        url=notify_cfg.get("webhook_url", ""),
        secret=notify_cfg.get("webhook_secret", ""),
        max_attempts=int(notify_cfg.get("webhook_max_attempts", 5)),
        timeout_seconds=int(notify_cfg.get("webhook_timeout_seconds", 10)),
    )
    from metamemory.memory.protocol.governance import ConfirmationSigner

    outbox = OutboxNotifier(db)
    engine = GraphExecutor(
        REGISTRY,
        journal=SqliteTaskJournal(db),
        notify=NotifyFanout(progress_bus, outbox, webhook),
        flow_provider=_flow_provider(),
    )
    from metamemory_framework.queue.worker import TaskWorker
    from metamemory_framework.security.keys import ApiKeyStore

    def _worker_context(record: dict):
        from metamemory.memory.protocol.context import bind_inference_scope
        from metamemory.memory.protocol.context import build_context as _build_api_context
        from metamemory_framework.security.context import make_tenant as _mk

        identity = record.get("params", {}).get("_identity", {})
        credential = identity.get("credential_id")
        current = (
            _composition_ref[0]["keys"].identity_by_id(
                credential, purpose="task" if identity.get("credential_kind") == "task" else "api"
            )
            if credential
            else None
        )
        if current is None:
            raise PermissionError("Task credential is missing or revoked; explicit owner resubmission is required")
        if identity.get("org_tenant"):
            # 组织上下文任务（chg-011）：凭证=个人身份，租户轴为组织——比对个人轴，
            # 并以当前成员资格实时重导出组织切换（成员被移除/退出 → 任务拒绝，fail-closed）
            if any(current.get(k) != identity.get(k) for k in ("actor", "owner_actor", "principal_kind")):
                raise PermissionError("Task identity no longer matches its credential")
            org_row = composition["db"].query(
                "SELECT tenant_id, org_domain FROM orgs WHERE tenant_id=?", (identity["org_tenant"],)
            )
            member = composition["db"].query(
                "SELECT role FROM org_members WHERE tenant_id=? AND personal_actor=? AND state='accepted'",
                (identity["org_tenant"], current["actor"]),
            )
            if not org_row or not member:
                raise PermissionError("Task org membership no longer valid; explicit owner resubmission is required")
            identity = {
                **current,
                "tenant_id": identity["org_tenant"],
                "domain_id": org_row[0]["org_domain"],
                "org_tenant": identity["org_tenant"],
                "org_role": member[0]["role"],
            }
        else:
            if any(
                current.get(k) != identity.get(k)
                for k in ("tenant_id", "domain_id", "actor", "owner_actor", "principal_kind")
            ):
                raise PermissionError("Task identity no longer matches its credential")
            identity = current
        tenant_id = identity["tenant_id"]
        tenant = _mk(tenant_id, identity.get("domain_id", tenant_id), identity.get("actor", "worker"))
        from metamemory_framework.security.context import set_tenant

        set_tenant(tenant)
        context = _build_api_context(_composition_ref[0], tenant)
        context.session.update(identity)
        if record.get("config_snapshot"):
            from copy import deepcopy

            context.config = deepcopy(record["config_snapshot"])
            context.config["inference"]["api_key"] = cfg.inference.api_key
            context.deps["inference"] = load_provider(context.config["inference"])
            context.deps["call_cache"] = composition["call_cache"].scoped(tenant_id, context.config["inference"])
        episode_id = record.get("params", {}).get("episode_id")
        if identity.get("credential_kind") == "task":
            composition["jobs"].validate(record)

            def guard(task, input_map=None, locked=False):
                return composition["jobs"].validate(
                    {**task, "config_snapshot": context.config},
                    pipeline=task.get("pipeline") if not isinstance(task.get("pipeline"), str) else None,
                    input_map=input_map if input_map is not None else context.session.get("task_input"),
                    locked=locked,
                )

            context.session["task_authorization"] = guard
        elif episode_id:
            from metamemory.memory.protocol.access import may_read_raw

            if not may_read_raw(context, tenant, episode_id):
                raise PermissionError("Task source is outside the current credential's permitted memory layer")
            context.session["model_episode_id"] = episode_id
        if identity.get("credential_kind") != "task":
            # Existing API tasks retain their exact original principal; no promotion to a browser job.
            def live_guard(task, input_map=None, locked=False):
                if locked:
                    # Password changes lock the account before revoking Agent keys; keep that order.
                    if identity.get("account_id"):
                        db.query(
                            db.for_update("SELECT account_id FROM accounts WHERE account_id=?"),
                            (identity["account_id"],),
                        )
                    db.query(db.for_update("SELECT key_hash FROM api_keys WHERE key_hash=?"), (credential,))
                    if episode_id:
                        db.query(
                            db.for_update("SELECT episode_id FROM memory_episodes WHERE episode_id=?"), (episode_id,)
                        )
                        db.query(
                            db.for_update("SELECT episode_id FROM episode_access WHERE episode_id=?"), (episode_id,)
                        )
                current = composition["keys"].identity_by_id(credential)
                if identity.get("org_tenant"):
                    # 组织上下文任务（chg-011）：凭证=个人身份，租户轴为组织——比对个人轴，
                    # 成员资格实时复检（被移除/退出 → 任务拒绝）
                    if current is None or any(
                        current.get(k) != identity.get(k) for k in ("actor", "owner_actor", "principal_kind")
                    ):
                        raise PermissionError("TASK_AUTHORITY_INVALID")
                    member = composition["db"].query(
                        "SELECT 1 FROM org_members WHERE tenant_id=? AND personal_actor=? AND state='accepted'",
                        (identity["org_tenant"], current["actor"]),
                    )
                    if not member:
                        raise PermissionError("TASK_AUTHORITY_INVALID")
                elif current is None or any(
                    current.get(k) != identity.get(k)
                    for k in ("tenant_id", "domain_id", "actor", "owner_actor", "principal_kind")
                ):
                    raise PermissionError("TASK_AUTHORITY_INVALID")
                if episode_id:
                    from metamemory.memory.protocol.access import may_read_raw

                    if not may_read_raw(context, tenant, episode_id):
                        raise PermissionError("TASK_SOURCE_INVALID")

            context.session["task_authorization"] = live_guard
        bind_inference_scope(_composition_ref[0], context, tenant, context.deps["inference"])
        return context, tenant

    otel_cfg = cfg.to_dict().get("otel", {})
    exporter = None
    if otel_cfg.get("endpoint"):
        from metamemory_framework.observe.otel import OtlpSpanExporter

        exporter = OtlpSpanExporter(otel_cfg["endpoint"], service_name=otel_cfg.get("service_name", "metamemory"))
    sched_cfg = cfg.to_dict().get("scheduler", {})
    _composition_ref: list = [None]
    from metamemory.memory.domain.policies import PolicyRegistry

    composition = Kernel(
        config=cfg.to_dict(),
        profile=cfg.profile,
        db_path=db_path,
        db=db,
        store=store,
        engine=engine,
        registry=REGISTRY,
        journal=engine.journal,
        audit=AuditLog(db),
        metering=MeteringLedger(db),
        confirm_signer=ConfirmationSigner(db),
        authz=AuthzRegistry(store),
        keys=ApiKeyStore(db),
        inference=load_provider(cfg.to_dict()["inference"]),
        call_cache=SqliteCallCache(db),
        read_policies=PolicyRegistry(),
        notify={"bus": progress_bus, "outbox": outbox, "webhook": webhook},
        queue=SqliteTaskQueue(db),
        fts=db.fulltext_store(),
        graph_store=SqliteGraphStore(db),
        vector_store=db.vector_store(),
        lock_store=SqliteLockStore(db),
        object_store=object_store,
        flows=load_flows(),
        console_metrics=MetricsImpl(),
        otel_exporter=exporter,
        temporary_data=temp_data,
        protocol={"add": protocol_add, "search": protocol_search},
    )
    # 能力包拓扑安装（ADR-007）：identity→layering→social→intent→opportunity→followup
    install_packs(composition, PACKS)
    # PG 行级安全（chg-011 R4）：包表装载后应用——to_regclass 守卫才不会静默漏表
    if cfg.storage.backend == "postgres" and hasattr(db, "apply_rls"):
        db.apply_rls()
    # Cell 路由（ADR-012）：single 模式不装配（恒等零开销）；cell 模式挂租户目录
    if cfg.to_dict()["cell"]["mode"] == "cell":
        composition["directory"] = TenantDirectory(cfg.to_dict()["cell"])
    # Redis 槽位（chg-017，ADR-004）：url 配置才装配；业务经槽位接口访问（防腐层纪律）
    redis_cfg = cfg.to_dict().get("redis") or {}
    if redis_cfg.get("url"):
        from metamemory_framework.stores.redis_impl import RedisCacheStore, RedisPubSub, RedisStreamsQueue

        if redis_cfg.get("cache", True):
            composition["cache"] = RedisCacheStore(redis_cfg["url"])
        if redis_cfg.get("bus", True):
            composition["bus_redis"] = RedisPubSub(redis_cfg["url"])
        if redis_cfg.get("mq_stream"):
            composition["mq"] = RedisStreamsQueue(redis_cfg["url"], stream=redis_cfg["mq_stream"])
    _composition_ref[0] = composition

    def maintenance():
        # Expiry is owner-scoped deterministic maintenance. No system identity inherits private data.
        rows = db.query(
            "SELECT k.key_hash FROM api_keys k JOIN credential_owners c ON c.credential_id=k.key_hash "
            "WHERE c.principal_kind='human' AND k.role='admin'"
        )
        seen = set()
        for row in rows:
            identity = composition["keys"].identity_by_id(row["key_hash"])
            if identity is None:
                continue
            key = (identity["tenant_id"], identity["domain_id"], identity["owner_actor"])
            if key in seen:
                continue
            seen.add(key)
            context, tenant = _worker_context({"params": {"_identity": identity}})
            intents.intent_sweep_expiry({}, {}, context, tenant, composition["console_metrics"], Evolution())

    composition["worker"] = TaskWorker(
        engine,
        engine.journal,
        context_factory=_worker_context,
        identity_provider=composition["keys"].identity_by_id,
        outbox=outbox,
        exporter=exporter,
        schedules=sched_cfg.get("jobs", []) if sched_cfg.get("enabled") else [],
        flows=composition["flows"],
        audit=composition.get("audit"),
        progress=progress_bus,
        webhook=webhook,
        maintenance=maintenance,
        metrics=composition["console_metrics"],
        export_interval_seconds=cfg.otel.export_interval_seconds,
    )
    invalid = {name: result["errors"] for name, result in validate_flows(composition).items() if not result["ok"]}
    if invalid:
        raise ValueError(f"流程校验失败: {invalid}")
    return composition


def _flow_provider():
    """(name, version) → Pipeline：崩溃恢复时按日志记录重建流程对象。"""
    flows = load_flows()

    def provider(name: str, version: int):
        pipeline = flows.get(name)
        if pipeline is not None and pipeline.version == version:
            return pipeline
        return None  # 已绑定的版本缺失时拒绝恢复，禁止换版本伪装续跑。

    return provider


def validate_flows(composition: dict) -> dict:
    """编译期校验（ingest 随注册步骤过注册检查；S1/S2 流程仅结构校验）。"""
    results = {}
    for name, pipeline in composition["flows"].items():
        out: dict = {}
        validate_graph({"pipeline": pipeline}, out, None, None, composition["console_metrics"], Evolution())
        for node in pipeline.nodes.values():
            names = ([node.step_name] if node.step_name else []) + node.config.get("body", [])
            for step_name in names:
                if composition["registry"].lookup(step_name, node.step_version) is None:
                    out["errors"].append(f"步骤未注册: {step_name}")
        out["ok"] = not out["errors"]
        results[name] = out
    return results


def close_composition(composition: dict) -> None:
    """停止后台线程并关闭真实资源；测试/评测也遵循相同生命周期。"""
    worker = composition.get("worker")
    if worker is not None:
        worker.stop()
        if worker.is_alive():
            worker.join(timeout=max(10, composition["config"]["inference"]["timeout_seconds"] * 3 + 5))
            if worker.is_alive():
                raise RuntimeError("worker 尚未停止，拒绝关闭在用数据库")
    composition["db"].close()
    temporary = composition.get("temporary_data")
    if temporary is not None:
        temporary.cleanup()


def backup_database(composition: dict, target_dir: str | None = None) -> Path:
    """备份（安全基线·备份演练）：SQLite backup API 生成在线一致快照，落数据目录 backups/。

    密钥与数据分离（KEK 在 var/keys/）——备份含密文不含 KEK；恢复需同一 KEK。
    """
    import sqlite3
    import time as _time

    if composition["config"]["storage"].get("backend") == "postgres":
        backup_root = Path(target_dir) if target_dir else Path(composition["db"].db_path).parent / "backups"
        backup_root.mkdir(parents=True, exist_ok=True)
        target = backup_root / f"metamemory-{_time.strftime('%Y%m%d-%H%M%S')}.dump"
        return composition["db"].backup(target)
    db_path = Path(composition["db_path"])
    if str(db_path) == ":memory:":
        raise ValueError(":memory: 实例无落盘可备份")
    backup_root = Path(target_dir) if target_dir else db_path.parent / "backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    target = backup_root / f"metamemory-{_time.strftime('%Y%m%d-%H%M%S')}.db"
    source: sqlite3.Connection = composition["db"].conn()
    with sqlite3.connect(target) as destination:
        source.backup(destination)
    composition.get("audit") and composition["audit"].append(
        "system", "backup.created", str(target), detail={"source": str(db_path)}
    )
    return target


def main() -> None:  # pragma: no cover
    import argparse
    import signal

    parser = argparse.ArgumentParser(description="MetaMemory 服务入口")
    parser.add_argument("--config", help="显式运行配置路径")
    parser.add_argument("--role", choices=("api", "worker", "all"), default="all")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--migrate", action="store_true", help="应用数据库迁移后退出")
    parser.add_argument("--backup", action="store_true")
    parser.add_argument("--create-key", action="store_true", help="本机创建初始管理员 API Key")
    parser.add_argument("--operator", action="store_true", help="显式授予所创建本机Key平台运维权限")
    parser.add_argument("--tenant", default="t_default")
    parser.add_argument("--domain", default="d_default")
    parser.add_argument("--actor", default="admin")
    # 租户迁移（chg-019，ADR-012 运维面）：export→import→switch 三动词
    parser.add_argument("--tenant-export", metavar="TENANT_ID", help="导出租户全部域行为 JSONL")
    parser.add_argument("--tenant-import", action="store_true", help="从 --export-file 回放租户行（幂等）")
    parser.add_argument("--tenant-switch", metavar="TENANT_ID", help="目录行切流到 --cell-id")
    parser.add_argument("--cell-id", help="switch 目标 cell")
    parser.add_argument("--directory-dsn", help="目录库 DSN（switch 用；缺省取配置 cell.directory_dsn）")
    parser.add_argument("--export-file", default="tenant-migration.jsonl", help="迁移 JSONL 路径")
    args = parser.parse_args()
    run_cfg = load_config(args.config)
    composition = build_composition(config=run_cfg)
    try:
        from metamemory.tools.tenant_migration import export_tenant, import_tenant, switch_directory

        if args.tenant_export:
            counts = export_tenant(composition["db"], args.tenant_export, args.export_file)
            print(json.dumps({"exported": counts, "file": args.export_file}, ensure_ascii=False))
            return
        if args.tenant_import:
            counts = import_tenant(composition["db"], args.export_file)
            print(json.dumps({"imported": counts}, ensure_ascii=False))
            return
        if args.tenant_switch:
            dsn = args.directory_dsn or (composition["config"].get("cell") or {}).get("directory_dsn", "")
            if not dsn:
                raise SystemExit("switch 需要 --directory-dsn 或配置 cell.directory_dsn")
            if not args.cell_id:
                raise SystemExit("switch 需要 --cell-id")
            switch_directory(dsn, args.tenant_switch, args.cell_id)
            print(json.dumps({"switched": args.tenant_switch, "cell": args.cell_id}))
            return
        if args.create_key:
            key = composition["keys"].create(args.tenant, args.domain, args.actor, role="admin")
            # chg-019 R9：lite 档（单容器本地全闭环）自动授予运维权限——消除多余凭证步骤；
            # production 档显式 --operator 才授予（职责最小化）
            lite_profile = getattr(run_cfg, "profile", "") == "lite"
            if args.operator or lite_profile:
                from metamemory_framework.security.keys import _hash

                composition["keys"].grant_operator(_hash(key))
            print(key)
            return
        if args.backup:
            print(backup_database(composition))
            return
        if args.check or args.migrate:
            print(json.dumps(validate_flows(composition), ensure_ascii=False))
            return
        worker = composition["worker"]
        if args.role in ("worker", "all"):
            worker.start()
        else:  # api/all：API 进程无 worker 周期 flush，独立导出线程（chg-014，span 不再静默丢弃）
            from metamemory_framework.observe.otel import start_flusher

            if composition.get("otel_exporter") is not None:
                start_flusher(composition["otel_exporter"], composition["config"]["otel"]["export_interval_seconds"])
        if args.role == "worker":

            def stop(_signal, _frame):
                worker.stop()

            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
            while worker.is_alive():
                worker.join(timeout=1)
            return
        import uvicorn

        from api.app import create_app
        from api.runtime import ServiceServer

        app = create_app(composition)
        if app is None:
            raise RuntimeError("API 服务需要 fastapi 和 uvicorn 依赖")
        ServiceServer(uvicorn.Config(app, host=args.host, port=args.port, timeout_graceful_shutdown=185)).run()
    finally:
        close_composition(composition)


if __name__ == "__main__":
    main()
