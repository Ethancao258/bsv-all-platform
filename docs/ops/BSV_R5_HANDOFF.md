# BSV ALL 商品管理中心二 · R5 接管索引

2026-12-21 · 独立候选，生产未变。遵守 #44。记录指向受控交付包，当前提交只有文档。

- 制品 `BSV_ALL_POS_PAY_R5_FINAL.zip`，SHA256 `c0b6dc29bf320eec35249f857dc81b23a7d44350dafb66225813b5c5797a14ad`。在项目私有文件区按文件名和摘要取回。禁止把 LIVE_DELTA、库备份或支付资料推入仓库。
- 基线 upm75-20261208，服务器报告 HEAD `0b1540ad4a381adfea61ad811717f83e9bd6e2cb`。仅认受控部署清单。仓库 main 与服务器工作目录不得互换。
- 入口在 `/opt/bsv-all-internal-stage/current/src`。上传目录 `/home/ubuntu/bsv-deploy/inbox/`。执行卡 `BSV_R5_腾讯云一次执行.md`。输出 `/root/bsv-pos-r5/stage-*/BSV_NEXT_BASELINE.zip`，取当次 receipt 精确路径，不猜最后一个目录。
- 代码登记 `/etc/bsv-hq-catalog/code-manifest.json`，策略 `/opt/bsv-all-internal-stage/config/catalog-release-policy.json`，商品发布执行器 `/usr/local/lib/bsv/catalog_release_executor.py`。共享锁、实际服务、DBPATH 见包内 engine.py 开头。审批和登记只通过受控流程更新。
- 原工作区 → L1 用 l1.json，原工作区 → L2 用 manifest.json，L1 → L2 用 promote.json。先比 request 和逐项 before_files。L1 不可交易。没有独立代码批准仅暂存。实机四店销售、PG、微信/收钱吧、媒体资产、真实客户端和浏览器未验收。

## 快速定位

|入口|相对实际 src 路径及数据来源|
|---|---|
|/staff、/#business|apps/staff-center/identity/workbench.html 与 workbench.js，services/api/identity/academy_api.py|
|/pos|apps/store-console/bsv1/，services/api/bsv1/app.py、r5_level.py、store_layouts/、fuse.py、sqb_dispatch.py|
|/hq/catalog|services/api/identity/hq_catalog_api.py，apps/hq-console/identity/catalog.js 与 r5-sale-check.js|
|/recipes/、/recipes/manage/|services/api/identity/knowledge_ui_api.py、guide_media.py，services/api/bsv1/knowledge_live_backend.py、r5_pinyin.py，apps/hq-console/identity/knowledge-ui.js|
|/cocktail/ 与网关|platform/lighthouse/internal-stage/ingress.py，公开菜单独立发布，不覆盖二维码|
|数据核验|PG catalog.sale_release → SQLite bsv_v9_sync 与 bsv_products。缺少 ACTIVE、版本错位或分价不一致禁止销售|

## 已测与恢复

10 个独立测试组，三条路径累计 28 组次通过。五个脱敏前像用替身，回退演练模拟系统服务及 PG。详见 evidence/isolated.json、INPUTS.md 和 TRACEABILITY.md。真实快照有 52 条审核记录，销售投影缺批次和就绪标志，BSVF 未列入同步，缺独立代码批准。下次先读真实回执，无回执不能更新为已部署。回退仅用原包 recover.py 和当次 backup，禁止覆盖后续交易。

## 后续 AI 工作约定

每完成一项可验证变更提交一次。执行中每 60 分钟至少更新一次进度，无代码变化时只记工单。停止前记录分支、基线、目标、测试、真实阻断、回退和下一条命令，更新 docs/ops/CURRENT_STATE.md。禁止直推 main、伪造标签、发布凭据或在无人值守时假称已自动同步。
