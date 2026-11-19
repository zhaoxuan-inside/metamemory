"""路由（ADR-012）：租户目录与 cell 路由强制。框架层，零业务。"""

from .directory import TenantDirectory

__all__ = ["TenantDirectory"]
