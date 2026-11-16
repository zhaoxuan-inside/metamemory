# 调查来源与限制

观察日期采用任务上下文：2026-11-14。外部资料为实际读取，不代表产品实现。

- [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)：核对Argon2id优先、scrypt备选及参数组；方案选scrypt候选参数为本项目依赖兼容取舍。
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)：核对HttpOnly/Secure/SameSite、服务端期限与注销；12h/30min是本项目待确认候选，不是该来源保证。
- [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)：核对统一失败与登录节流的主题；未声称本产品已达到规范。
- [cryptography 50.0.0 KDF文档](https://cryptography.io/en/50.0.0/hazmat/primitives/key-derivation-functions/#scrypt)：Scrypt API与Argon2id版本要求。只读导入确认本地cryptography 50.0.2提供Scrypt；未执行哈希负载实验，项目当前最低依赖41仍需兼容。

搜索执行：先读byted-web-search Skill并实际调用；第一请求因查询长度拒绝，缩短后返回invalid_api_key且脚本异常AGENT_PLAN_URL未定义。随后使用原生web读取上述主来源，未索要或更改凭证，未安装依赖。

本轮产品源只读，设计文件仅写工程外accounts-design目录。没有注册账户、创建Key、连接模型、调用生产数据库、改配置、运行Ruff或构建，因此不应产生产品缓存。
