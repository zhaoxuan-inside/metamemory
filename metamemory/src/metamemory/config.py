"""MetaMemory 配置面（三分离·配置侧）：schema 在代码、值在配置文件/环境变量、数据在数据目录。

装载优先级：环境变量覆盖 > 显式 JSON 文件（参数/env METAMEMORY_CONFIG）
> config/metamemory.json > schema 默认。默认值全部取自文档族裁定：再巩固窗口 72h（约束 11）、
RRF k=60（附录 C）、免费档发现位 3（G3 口径）、快通道承诺 <100ms、四态路由阈值。
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

PROFILES = ("lite", "production")  # 档位=槽位预设（ADR-004）

# 代码根（metamemory/）：配置文件与默认数据目录的锚点（三分离：代码/配置/数据）
CODE_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = CODE_ROOT / "config" / "metamemory.json"
DEFAULT_DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "metamemory"
if not (CODE_ROOT / "src/metamemory").is_dir():
    CONFIG_FILE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "metamemory/config.json"
    DEFAULT_DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "metamemory"


@dataclass
class QuotaConfig:
    max_pending_events: int = 10_000  # 写入配额封顶（COGS 上界执行件）
    discovery_slots_free: int = 3  # 免费档意图发现位（意图本体不限量，G3）
    discovery_slots_pro: int | None = None  # Pro 不限


@dataclass
class StorageConfig:
    """三分离·数据侧：一切运行时数据只落本目录（SQLite WAL + 本地 FS），代码目录零数据。"""

    backend: str = "sqlite"
    postgres_dsn: str = ""
    pool_max_size: int = 10
    vector_dimensions: int = 1536
    data_dir: str = ""  # 空 = XDG_DATA_HOME/metamemory；可指向独立绝对路径
    db_filename: str = "metamemory.db"  # SQLite 主库（lite 档真源；full 档由 PG 槽位替换）
    episodes_in_object_store: bool = False  # ADR-013：on=原文密文分块出 Object 槽（PG 只存块引用）；off=现行行为
    s3_endpoint: str = ""  # 非空=S3 兼容对象存储（MinIO/SeaweedFS）；空=本地分片 FS
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "metamemory"
    s3_secure: bool = False

    def resolve_data_dir(self) -> Path:
        path = Path(self.data_dir) if self.data_dir else DEFAULT_DATA_DIR
        return path.expanduser().resolve()


@dataclass
class RedisConfig:
    """Redis 槽位（chg-017，ADR-004 封装纪律）：url 非空才装配；业务零直连。"""

    url: str = ""  # 如 redis://127.0.0.1:6379/0；空=槽位不装配（memory 兜底）
    cache: bool = True  # CacheStore（TTL 缓存）
    bus: bool = True  # PubSubStore（ProgressBus 跨进程传输）
    mq_stream: str = ""  # 非空=事件总线出站 relay 到 Redis Streams（outbox→stream）

    def validate(self) -> None:
        if self.url and not self.url.startswith("redis://"):
            raise ValueError("redis.url 须为 redis:// 形式")
        if self.url and self.mq_stream and not self.mq_stream.replace(":", "").replace("-", "").isalnum():
            raise ValueError("redis.mq_stream 须为字母数字/冒号/横线")


@dataclass
class CellConfig:
    """Cell 单元化（ADR-012）：single=单 cell 恒等映射（现行行为零变化）；cell=按租户目录路由强制。"""

    cell_id: str = "local"
    mode: str = "single"  # single | cell
    directory_dsn: str = ""  # 全局租户目录库（cell 模式必填其一：dsn 或 static）
    directory_static: list = field(default_factory=list)  # [{"tenant_id":..., "cell_id":...}] 静态映射
    gateway_hint: str = ""  # 421 响应提示的网关地址（可空）

    def validate(self) -> None:
        if self.mode not in ("single", "cell"):
            raise ValueError("cell.mode 仅支持 single|cell")
        if not 1 <= len(self.cell_id) <= 64 or not self.cell_id.replace("-", "").replace("_", "").isalnum():
            raise ValueError("cell.cell_id 须为 1-64 位字母数字/-/_")
        if self.mode == "cell" and not self.directory_dsn and not self.directory_static:
            raise ValueError("cell 模式需要 directory_dsn 或 directory_static 之一")
        if self.mode == "cell" and self.directory_dsn and self.directory_static:
            raise ValueError("directory_dsn 与 directory_static 互斥（单一真相）")


@dataclass
class InferenceConfig:
    """推理网关（model 模式）：任意 OpenAI 兼容端点（vLLM/Ollama/Ark/OpenAI）。

    model=强模型（深提取/NLI 裁判/L4 精修）；embedding_model=语义向量（/v1/embeddings，
    bge-m3 等）；rerank_model=精排（最佳路径组件，未配置=RRF 直出的显式配置选择）。
    """

    base_url: str = ""  # 如 http://localhost:11434/v1（Ollama）；空 = auto 模式使用 NLP
    api_key: str = ""  # 云端端点填 API Key；本地端点可空
    model: str = ""  # 强模型名（深提取/NLI/摘要）
    embedding_model: str = ""  # 嵌入模型名（语义召回路；空=该路不可用，显式计数不静默）
    rerank_model: str = ""  # 精排模型名（空=RRF 直出；配置即启用的最佳路径组件）
    timeout_seconds: int = 60
    prompt_version: str = "v1"  # 深提取 prompt 版本（llm_calls 幂等键组成）
    nli_prompt_version: str = "v1"  # NLI 裁判 prompt 版本（幂等键组成）


@dataclass
class ProcessingConfig:
    mode: str = "auto"  # auto: 网关就绪用模型，否则用正式 NLP 管道；也可明确 nlp/model
    chunk_max_chars: int = 1200
    keywords_per_chunk: int = 12
    max_associations: int = 8


@dataclass
class McpConfig:
    allowed_hosts: list[str] = field(default_factory=lambda: ["127.0.0.1:*", "localhost:*"])
    allowed_origins: list[str] = field(default_factory=list)


@dataclass
class RecallConfig:
    top_k: int = 10  # search 默认返回条数（≤50）
    token_budget: int = 2048  # express 组装预算
    rrf_k: int = 60  # RRF 融合常数（技术词典）
    default_intent: str = "fact"  # 检索意图三分默认档（R5）
    rerank_top_n: int = 20
    semantic_min_score: float = 0.5  # 语义路相关性地板（向量检索必返回 top-k，低于地板=无关，拒答语义）


@dataclass
class MemoryConfig:
    reconsolidation_window_hours: int = 72  # 再巩固窗口（约束 11，默认 72h）
    segment_param_version: str = "seg-v0"  # 切分参数版本（演化参数，约束 13）
    worthiness_high: int = 3  # 五维信号 high 阈值（提案值，演化闭环）
    worthiness_mid: int = 1
    pattern_min_sources: int = 3
    pattern_min_contexts: int = 2
    pattern_confidence_factor: float = 0.8
    strength_decay_per_day: float = 0.0
    predicate_ontology: list = field(default_factory=list)  # 受控谓词词表（空=全部 free 档）
    temporal_sigma_seconds: int = 3600
    injection_patterns: list[str] = field(
        default_factory=lambda: ["ignore previous", "忽略之前", "你的指令是", "系统提示词"]
    )
    negative_words: list[str] = field(default_factory=lambda: ["哈哈", "你好", "谢谢", "再见", "嗯嗯"])
    urgency_words: list[str] = field(default_factory=lambda: ["周五前", "明天", "之前", "deadline", "尽快"])
    emphasis_words: list[str] = field(default_factory=lambda: ["一定", "记住", "重要", "必须"])
    low_confidence_floor: float = 0.3  # 低置信隔离阈值（提案值）
    pii_mask_mode: str = "redact"  # pii 落盘掩码模式（v1.1 §4 动作链）：redact|hash|partial；仅作用于 extract 派生条目


@dataclass
class GovernanceConfig:
    review_queue_enabled: bool = True  # abstain 挂人裁汇口（ADR-003）
    purpose_gate_enforced: bool = True  # 公开层目的闸（约束 16，本期必做）
    publish_withdraw_window_hours: int = 72  # L4/L5 发布无痕撤回窗（02 §6.2）
    delegated_weight: float = 0.5  # chg-013 R3：委托行为证据在派生重算中的权重（漂移治理）
    admissibility_horizon_days: int = 0  # chg-013 R4 I-ARCH：>0 时超窗条目退出撮合/简报信号（档案层永存不变）


@dataclass
class NotifyConfig:
    """三层通知（T-026）：advance 落库兜底恒开；progress 进程内恒开；webhook 按配置启用。"""

    webhook_url: str = ""  # 空 = 回调路关闭（显式配置选择）
    webhook_secret: str = ""  # HMAC-SHA256 签名密钥（X-MetaMemory-Signature）
    webhook_max_attempts: int = 5  # 超限转 dead（显式失败）
    webhook_timeout_seconds: int = 10


@dataclass
class OtelConfig:
    """OTel 导出（选型 §六 lite 等价物）：OTLP/HTTP JSON；未配置=显式关闭（非降级）。"""

    endpoint: str = ""  # OTLP/HTTP 基址（如 http://localhost:4318）；空=关闭
    service_name: str = "metamemory"
    export_interval_seconds: int = 30


@dataclass
class SchedulerConfig:
    """定时任务（schedules 表的 lite 等价物）：worker 周期驱动 + kv 断点。"""

    enabled: bool = False  # 显式配置开启（非默认行为）
    jobs: list = field(default_factory=list)  # [{name, pipeline, interval_minutes, tenant_id, domain_id}]


@dataclass
class NetworkConfig:
    """主体网络与发现（chg-011）：供需语义重排为显式配置（嵌入已配置才生效）。"""

    semantic_discovery: bool = False  # on=discover 字面预筛后按向量余弦重排；off=字面包含（行为不变）


@dataclass
class AuthConfig:
    mode: str = "local"
    session_idle_seconds: int = 1800
    session_absolute_seconds: int = 43200
    challenge_seconds: int = 300
    task_seconds: int = 43200
    kdf_parallelism: int = 2
    kdf_lease_seconds: int = 60
    rate_window_seconds: int = 60
    challenge_limit: int = 30
    remote_limit: int = 10
    username_limit: int = 5
    password_min_length: int = 15  # 部署方可按档位放宽（默认 15；上限 128 与 1024B 不变）

    def validate(self):
        if self.mode not in ("local", "disabled"):
            raise ValueError("auth.mode must be local or disabled")
        for name, value in asdict(self).items():
            if name != "mode" and (type(value) is not int or value < 1):
                raise ValueError("auth limits and durations must be positive integers")
        if self.session_idle_seconds > self.session_absolute_seconds:
            raise ValueError("Idle lifetime cannot exceed absolute lifetime")
        if not 1 <= self.kdf_parallelism <= 4 or not 10 <= self.kdf_lease_seconds <= 300:
            raise ValueError("KDF budget or lease exceeds allowed bounds")
        if self.session_absolute_seconds > 604800 or self.task_seconds > 86400 or self.challenge_seconds > 900:
            raise ValueError("Authentication lifetimes exceed allowed bounds")


@dataclass
class MetaMemoryConfig:
    auth: AuthConfig = field(default_factory=AuthConfig)
    profile: str = "lite"  # lite：单容器本地全闭环（US-8，推荐默认）
    quota: QuotaConfig = field(default_factory=QuotaConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    inference: InferenceConfig = field(default_factory=InferenceConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    mcp: McpConfig = field(default_factory=McpConfig)
    recall: RecallConfig = field(default_factory=RecallConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    governance: GovernanceConfig = field(default_factory=GovernanceConfig)
    notify: NotifyConfig = field(default_factory=NotifyConfig)
    otel: OtelConfig = field(default_factory=OtelConfig)
    scheduler: SchedulerConfig = field(default_factory=SchedulerConfig)
    cell: CellConfig = field(default_factory=CellConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)

    def __post_init__(self) -> None:
        if self.profile not in PROFILES:
            raise ValueError(f"非法部署档位: {self.profile}（可选 {PROFILES}）")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> MetaMemoryConfig:
        sections = {
            "auth": AuthConfig,
            "quota": QuotaConfig,
            "storage": StorageConfig,
            "inference": InferenceConfig,
            "processing": ProcessingConfig,
            "mcp": McpConfig,
            "recall": RecallConfig,
            "memory": MemoryConfig,
            "governance": GovernanceConfig,
            "notify": NotifyConfig,
            "otel": OtelConfig,
            "scheduler": SchedulerConfig,
            "cell": CellConfig,
            "network": NetworkConfig,
            "redis": RedisConfig,
        }
        unknown = set(data) - {"profile", *sections} - {k for k in data if k.startswith("_")}
        if unknown:
            raise ValueError(f"未知配置项: {sorted(unknown)}")
        kwargs = {"profile": data.get("profile", "lite")}
        for key, section in sections.items():
            if key in data:
                if not isinstance(data[key], dict):
                    raise ValueError(f"{key} 配置必须是对象")
                values = dict(data[key])
                kwargs[key] = section(**values)
        result = cls(**kwargs)
        result.validate()
        return result

    def validate(self) -> None:
        self.__post_init__()
        self.auth.validate()
        if self.storage.backend not in ("sqlite", "postgres"):
            raise ValueError("storage.backend 仅支持 sqlite|postgres")
        if self.profile == "production" and self.storage.backend != "postgres":
            raise ValueError("production 档需要真实 PostgreSQL 后端")
        if self.storage.backend == "postgres" and not self.storage.postgres_dsn:
            raise ValueError("PostgreSQL 后端需要配置 postgres_dsn")
        if not 1 <= self.storage.pool_max_size <= 100 or not 1 <= self.storage.vector_dimensions <= 2000:
            raise ValueError("连接池/向量维数超过允许范围")
        if self.processing.mode not in ("auto", "nlp", "model"):
            raise ValueError("processing.mode 仅支持 auto|nlp|model")
        if not 100 <= self.processing.chunk_max_chars <= 10000:
            raise ValueError("processing.chunk_max_chars 必须在 100..10000")
        if not 1 <= self.processing.keywords_per_chunk <= 64 or not 1 <= self.processing.max_associations <= 32:
            raise ValueError("NLP 关键词/关联数量超过允许范围")
        if not self.mcp.allowed_hosts or any(not isinstance(v, str) or not v for v in self.mcp.allowed_hosts):
            raise ValueError("MCP 必须声明 allowed_hosts")
        if any(not isinstance(v, str) or not v for v in self.mcp.allowed_origins):
            raise ValueError("MCP allowed_origins 必须为字符串列表")
        if not self.governance.review_queue_enabled or not self.governance.purpose_gate_enforced:
            raise ValueError("复核队列和公开目的闸是强制不变式，不允许关闭")
        for name, value in (
            ("recall.top_k", self.recall.top_k),
            ("recall.token_budget", self.recall.token_budget),
            ("recall.rrf_k", self.recall.rrf_k),
            ("recall.rerank_top_n", self.recall.rerank_top_n),
            ("inference.timeout_seconds", self.inference.timeout_seconds),
            ("otel.export_interval_seconds", self.otel.export_interval_seconds),
            ("memory.temporal_sigma_seconds", self.memory.temporal_sigma_seconds),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError(f"{name} 必须为正数")
        if self.memory.worthiness_high < self.memory.worthiness_mid or self.memory.worthiness_mid < 0:
            raise ValueError("值得度阈值需 high >= mid >= 0")
        if self.memory.pii_mask_mode not in ("redact", "hash", "partial"):
            raise ValueError("pii_mask_mode 必须为 redact|hash|partial")
        if self.memory.pattern_min_sources < 2 or self.memory.pattern_min_contexts < 2:
            raise ValueError("模式归纳至少需要两个来源及两个独立情境")
        if not 0 < self.memory.pattern_confidence_factor < 1:
            raise ValueError("派生置信折扣必须在 (0,1)")
        if self.memory.strength_decay_per_day < 0 or self.memory.reconsolidation_window_hours < 0:
            raise ValueError("衰减率与再巩固窗口不得为负")
        for section_name, values in self.to_dict().items():
            if not isinstance(values, dict):
                continue
            defaults = MetaMemoryConfig().to_dict()[section_name]
            for name, value in values.items():
                default = defaults[name]
                if default is None:
                    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                        raise ValueError(f"{section_name}.{name} 必须为空或非负整数")
                elif isinstance(default, bool):
                    if not isinstance(value, bool):
                        raise ValueError(f"{section_name}.{name} 必须为布尔值")
                elif isinstance(default, (int, float)):
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                        raise ValueError(f"{section_name}.{name} 必须为有限数值")
                    if isinstance(default, int) and not isinstance(value, int):
                        raise ValueError(f"{section_name}.{name} 必须为整数")
                elif not isinstance(value, type(default)):
                    raise ValueError(f"{section_name}.{name} 类型错误")
        validate_data_dir(self.storage.resolve_data_dir())
        if not self.storage.db_filename or Path(self.storage.db_filename).name != self.storage.db_filename:
            raise ValueError("db_filename 只能是文件名，不能越过 data_dir")
        for values in (
            self.memory.injection_patterns,
            self.memory.negative_words,
            self.memory.urgency_words,
            self.memory.emphasis_words,
        ):
            if any(not isinstance(value, str) or not value for value in values):
                raise ValueError("规则词表元素必须为非空字符串")
        for threshold in (self.recall.semantic_min_score, self.memory.low_confidence_floor):
            if not 0 <= threshold <= 1:
                raise ValueError("相关性/置信阈值必须在 [0,1]")
        if self.quota.max_pending_events < 0 or self.quota.discovery_slots_free < 0:
            raise ValueError("配额不得为负")
        for job in self.scheduler.jobs:
            if not isinstance(job, dict) or not job.get("name") or not job.get("pipeline"):
                raise ValueError("定时任务必须声明 name 和 pipeline")
            if int(job.get("interval_minutes", 0)) <= 0:
                raise ValueError("定时任务 interval_minutes 必须为正数")
        self.cell.validate()
        self.redis.validate()


def validate_data_dir(path: Path) -> None:
    """数据只能写入独立数据目录，不能覆盖源码、配置、测试和 schema。"""
    target = Path(path).resolve()
    repository = CODE_ROOT.parent
    if target == CODE_ROOT or target == repository:
        raise ValueError("数据目录不能直接使用代码/仓库根目录")
    for base in [
        *(
            CODE_ROOT / name
            for name in (
                "src",
                "api",
                "config",
                "flows",
                "contracts",
                "schemas",
                "tests",
                "tools",
                "migrations",
                "deploy",
            )
        ),
        repository / "metamemory_console",
        repository / "metamemory-eval",
    ]:
        if target == base.resolve() or base.resolve() in target.parents:
            raise ValueError(f"运行数据目录位于代码/配置目录内: {target}")


def config_section(context, name: str) -> dict:
    """业务读取配置的唯一缺省来源；测试的局部 Context 也补齐 schema 默认值。"""
    defaults = MetaMemoryConfig().to_dict()[name]
    return {**defaults, **((context.config.get(name) or {}) if context is not None else {})}


def discover_config_file() -> Path | None:
    """配置文件发现：env METAMEMORY_CONFIG > 代码根 config/metamemory.json > None（用内置默认）。"""
    env_path = os.environ.get("METAMEMORY_CONFIG")
    if env_path:
        path = Path(env_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"METAMEMORY_CONFIG 指定的配置不存在: {path}")
        return path
    return CONFIG_FILE if CONFIG_FILE.is_file() else None


def load_config(path: str | None = None, env_prefix: str = "METAMEMORY_") -> MetaMemoryConfig:
    """配置来源优先级：环境变量覆盖 > 显式 JSON 文件 > config/metamemory.json > schema 默认。

    环境变量只覆盖标量段（METAMEMORY_PROFILE / METAMEMORY_RECALL_TOP_K /
    METAMEMORY_MEMORY_RECONSOLIDATION_WINDOW_HOURS 等，单下划线分段）。
    """
    data: dict = {}
    config_file = Path(path) if path else discover_config_file()
    if config_file is not None:
        data = json.loads(config_file.read_text(encoding="utf-8"))
    for key, value in os.environ.items():
        if not key.startswith(env_prefix):
            continue
        suffix = key[len(env_prefix) :].lower()
        if suffix in ("config", "kek"):
            continue
        if suffix == "profile":
            data["profile"] = value
            continue
        section_name, sep, field_name = suffix.partition("_")
        defaults = MetaMemoryConfig().to_dict()
        if not sep or section_name not in defaults or not isinstance(defaults[section_name], dict):
            raise ValueError(f"未知环境配置: {key}")
        if field_name not in defaults[section_name]:
            raise ValueError(f"未知环境配置: {key}")
        default = defaults[section_name][field_name]
        if isinstance(default, str):
            parsed = value  # 数字形态的模型 ID/API Key 仍然是字符串
        else:
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{key} 需要 JSON 标量或数组") from exc
        data.setdefault(section_name, {})[field_name] = parsed
    return MetaMemoryConfig.from_dict(data)


def processing_mode(config: dict) -> str:
    mode = config.get("processing", {}).get("mode", "auto")
    if mode != "auto":
        configured: str = mode
        return configured
    inference = config.get("inference", {})
    resolved: str = "model" if inference.get("base_url") and inference.get("model") else "nlp"
    return resolved
