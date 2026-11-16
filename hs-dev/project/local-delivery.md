

<!-- hs-output:H2.O1:start -->
## 当前交付形态与使用条件

适用范围：metamemory 社交记忆首个可操作界面与认证代理

### 实际交付的是库、服务、客户端包还是资料，用户如何安装、配置和启动？

交付现有仓库中的服务源码与/social消费者页面，以及外部目录构建的metamemory 0.2.0核心wheel；wheel包含新增社交协议及SQLite/PostgreSQL DDL，不包含完整消费者服务安装包。按social-guide.md的真实--config/--role入口启动API，再启动原控制台代理，使用现有管理员签发的凭证。

状态：supported；依据时点：current；依据：platform-design, social-ui-current, social-api-current, development-resumption, social-implementation-current, social-page-current, delivered-ui-script, delivered-ui-page, delivered-social-code, local-social-guide, delivery-proof-client-compatibility, delivery-proof-mcp-compatibility, delivery-proof-security, delivery-proof-wheel-build, delivery-proof-wheel-assets, delivery-proof-static, delivery-proof-boundary, delivery-proof-final-browser

### 支持哪些环境、兼容或迁移条件，运行与恢复由谁负责？

本地Python3.12、真实SQLite、Docker PostgreSQL和Chrome/Node已验证。配置、密钥、运行数据与源码分离；没有更改用户生产配置。原内核tenant仍是共享工作区，Key不是自然人或企业认证。本地维护者负责配置、数据备份与正式部署；不能从本轮推导生产容量。

状态：supported；依据时点：current；依据：platform-design, social-ui-current, social-api-current, development-resumption, social-implementation-current, social-page-current, delivered-ui-script, delivered-ui-page, delivered-social-code, local-social-guide, delivery-proof-client-compatibility, delivery-proof-mcp-compatibility, delivery-proof-security, delivery-proof-wheel-build, delivery-proof-wheel-assets, delivery-proof-static, delivery-proof-boundary, delivery-proof-final-browser

### 只有开发启动或源码构建成功时，还缺哪些最终产物使用条件？

服务和消费者页面已实际启动使用，不止源码构建；生产注册、TLS部署、企业认证、普通记忆协作、公开网络默认许可与商业交易尚缺正式设计/验收。核心wheel已构建且检查资源，但消费者服务仍从源码运行，未声称完整服务已安装。

状态：supported；依据时点：current；依据：platform-design, social-ui-current, social-api-current, development-resumption, social-implementation-current, social-page-current, delivered-ui-script, delivered-ui-page, delivered-social-code, local-social-guide, delivery-proof-client-compatibility, delivery-proof-mcp-compatibility, delivery-proof-security, delivery-proof-wheel-build, delivery-proof-wheel-assets, delivery-proof-static, delivery-proof-boundary, delivery-proof-final-browser

### 达成判据

- 说明能对应实际产物而非仅开发源码。：supported；说明能对应实际产物而非仅开发源码。 说明与实际本地交付、真实检查及限制对应；最终提交仍受当前全计划验证约束。；依据时点：current；依据：platform-design, social-ui-current, social-api-current, development-resumption, social-implementation-current, social-page-current, delivered-ui-script, delivered-ui-page, delivered-social-code, local-social-guide, delivery-proof-client-compatibility, delivery-proof-mcp-compatibility, delivery-proof-security, delivery-proof-wheel-build, delivery-proof-wheel-assets, delivery-proof-static, delivery-proof-boundary, delivery-proof-final-browser
- 支持范围和不可逆限制明确。：supported；支持范围和不可逆限制明确。 说明与实际本地交付、真实检查及限制对应；最终提交仍受当前全计划验证约束。；依据时点：current；依据：platform-design, social-ui-current, social-api-current, development-resumption, social-implementation-current, social-page-current, delivered-ui-script, delivered-ui-page, delivered-social-code, local-social-guide, delivery-proof-client-compatibility, delivery-proof-mcp-compatibility, delivery-proof-security, delivery-proof-wheel-build, delivery-proof-wheel-assets, delivery-proof-static, delivery-proof-boundary, delivery-proof-final-browser

证据与结论边界：有限本地社交记忆首片交付，不代表公众平台、生产部署、商业模式或真实模型效果验收。

<!-- hs-output:H2.O1:end -->
