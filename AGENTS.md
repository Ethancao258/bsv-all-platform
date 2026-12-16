# BSV ALL｜全部 AI 共用的永久工程规则（V2.0）

1. **先业务，后技术。** 阅读 `docs/governance/BSV-GOV-ARCH-2026-005_V5.0_20261118.md`；BSV1 经营基础、BSV2 增长供应督查、BSV3 资本，BSV ALL 为共享数字底座，不可错分。
2. **一次定义，多处使用。** 先读 `config/` 注册表（含 `use-case-registry.json`）；一个合法主体/门店/员工/商品/订单/物料/会员/批次/投资对象只能有一个权威数据域。圈层分类、职级、界面、微服务不是第二主数据来源。
3. **冻结仓库一级目录。** `config/architecture-lock.json` 明确14根目录。新业务在现有目录下增加二三级模块，不能默默改根目录名；确有例外先写ADR。
4. **数据迁移必须可追溯。** 既有10张产品表暂只读核查；先 `queryPgDatabase` 查真实 schema、权限、迁移历史、备份/恢复，再生成候选迁移；仅 `cloudbase/migrations/` 保存官方正式版本文件，使用 `managePgDatabase.planMigration/applyMigration`。禁止第二迁移账本或通用 SQL 直接执行未经核准的 DDL。
5. **实际与设计分开。** 所有云端状态以只读工具输出为准，`DESIGN_ONLY`/`REPORTED` 不等于 `VERIFIED`/`DEPLOYED`。每次操作更新 `docs/ops/CURRENT_STATE.md`、证据文件、Git SHA 和操作时间。
6. **数据安全。** 禁止将真实会员联系方式、员工合同、身份凭据、交易明细、原始未经脱敏订单、密钥或数据库备份提交 Git。真实原件保存在受控对象存储/私有文件区，仓库只存索引、哈希与脱敏样例。
7. **认证与授权分离。** CloudBase `auth` 持有认证凭证；业务域持有员工/岗位/门店资格和权限，服务端每次验证实际身份+门店+操作+有效资格+业务状态。考试可激活获批准的基础资格，不自动给退款/资本/跨店管理高权限。
8. **跨圈层复用域对象。** 门店自制和中央配送都引用 `batch_id`；门店采购/中央统采都引用供应商、物料、采购事实；线上/线下订单都引用 `order_id`。跨子系统只经受控 API/事件。
9. **存活与回退。** BSV1最低可运行且合规的路径独立于BSV2；门店断网只能使用已验证的本地订单和出品快照，支付未核验不等于资金到账；有安全问题必须停用。
10. **三套代码/运行环境不要混淆。** Git 源码位置≠Lighthouse实际目录≠CloudBase schema≠EdgeOne发布空间；修改前核对 `config/resource-registry.json`、`docs/architecture/DEPLOYMENT_BOUNDARY.md`。
11. **测试与发布。** 默认只做静态检查、PR和只读盘点；生产数据写入、支付接口启用、权限扩大、服务器覆盖、产生费用的资源、实际发布均需要专项审批及恢复证明。不依赖 GitHub 私有仓库可能不可用的环境保护功能。
12. **外部资料。** 记录作者/来源/权利/时效；无许可只保存URL元数据，不能抓取再上传第三方有版权课程；训练及考试记录不等于合规健康证。
13. **交付格式固定。** 每次报告：本次变更内容、关联域/圈层、Git SHA、真实资源ID、验证结果、数据库迁移版本、未解决阻断、回退方法；没有证据的事情写未知。
14. **工作量原则。** 不造空微服务、空数据库或大量臆测表；先建立可持续的模块边界与数据字典，只有真实业务需要时才实现。

15. **统一网页发布门禁（WEB-GATE 1.0）。** 所有员工端、顾客端、管理端、HR、学院及AR网页改动必须遵守 `contracts/web-release/WEB_RELEASE_STANDARD.md`，使用 `scripts/web-release/web_release_gate.py` 核验实际 HTTPS 入口及资源响应，提供项目专属 Chromium/WebKit 业务和失败路径回归，以及五类真实终端（含微信）的验收证据。正式工作只发布 HTTPS 链接/二维码，不发源码或HTML附件；不得绕过浏览器安全策略。按 `contracts/web-release/acceptance.template.json` 提交实际证据，使用 `scripts/web-release/verify_release_evidence.py` 阻断缺失项。自动检查不代替设备或独立审查。未经授权不得改生产；未验收不得标记发布完成。现有HR及学院须分别复现修复，不假设同一原因。将 `.github/workflows/web-gate.yml` 的发布验收纳入部署流程；分支保护/必需检查尚需实际配置与验证，不能宣称已强制执行。
