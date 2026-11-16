"""核心仓储公共入口；内存数据库与文件数据库执行相同 SQL 实现。"""

from .persist import PersistentMemoryStore as MemoryStore

__all__ = ["MemoryStore"]
