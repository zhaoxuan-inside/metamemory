# 账号接入实施方案（独立于产品方案）

产品行为见account-behavior.md，异常见account-boundaries.md。本文件为计划，不是实现结果。

1. 增量增加账号、网页session、预登录challenge、速率/KDF预算、有限job receipt及显式operator结构；旧CLI身份不自动纳管，不改已应用DDL。
2. 使用现有cryptography的Scrypt；每口令随机salt16B、输出32B、保存参数。n=2**17/r8/p1为本地容量探针候选；受共享数据库预算控制并发、KDF前限流，不弱化算法或记录口令。
3. 注册/登录使用同源JSON+预登录challenge防登录CSRF，网页登录使用HttpOnly Cookie，mutations校验CSRF；session有限期且服务器可撤销。Cookie/Key混用拒绝，代理精确白名单、显式HTTP method、多Set-Cookie与cookie/CSRF转发。
4. 将活session/account检查贯穿ReadScope、ScopedInference、cache、SSE。Agent Key仍是独立客户委派；网页登录只可签发Agent，不可取得operator或他人数据。
5. 受理普通网页记忆时事务性签发有限task/source/input/pipeline/owner/版本/TTL receipt。HTTP硬拒绝task凭证；列表隐藏；仅本源NLP处理。退出不取消已受理job，取消/改密/停用/来源变更需在执行时阻止剩余效果。
6. 修复worker逐任务捕获身份失效，持久退出坏任务后继续其他用户与周期任务；不以system/human默认值兜底。
7. 本机显式operator授权与owner-admin分离；保护全服务指标/审计核验。先准备真实SQLite/PostgreSQL与HTTP/Chrome验收，再实现UI登录注册、Agent仅一次秘密与撤销。
8. 无邮箱/短信恢复、旧空间关联与公网部署保留未完成；不把它们从长期产品分母删除，也不以它们阻断独立本地开发。
