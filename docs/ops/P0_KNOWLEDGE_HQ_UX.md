# R2 supersedes this earlier UI-only handoff
For the current employee/HQ UI and exact host integration, use [KNOWLEDGE_UI_ADAPTER_R2.md](KNOWLEDGE_UI_ADAPTER_R2.md) and [P0_KNOWLEDGE_ONE_PASS_R2.md](P0_KNOWLEDGE_ONE_PASS_R2.md). Historical R1 content follows; its statements about absent UI routes are superseded.

# P0-KNOWLEDGE-LIVE / HQ 商品交互增量接入（2026-12-03）
关联 #58 顶部P0、#63、#64、#65。基线 6610d8493697591a40b62d4e1827b9305214a6c6。仅在唯一C的实际运行源码上增量合并，不开独立站、不改顾客页面或二维码。
## 此提交的实际变化
- 在现有 /hq/catalog 原路由及原API内，把商品/套餐、上下架、审批发布、批量导入分为四个操作视图；数据版本置后。
- 商品首屏搜索、分类、分页、选中反馈；字段按基本信息、制作标准、套餐组成、销售供应、图片等分组。只读资料仍能查看；可编辑能力来自原API，不新增授予。
- R出品关联按现有C/P、投入M选择，Q商品按C/K/M、门店按T中的实际门店ID选择（不是T记录编号）；以真实已授权 records API 查找并传原固定ID。内部编号不必手填；服务端原校验仍生效。
- 销售清单点击选择、撤销选择、搜索和状态；明确现有C统一AJ售价契约，K参考价不等于销售价格。销售状态错误不应阻断资料搜索。
- 仍通过现有草稿、审核、prepare和release-request管线；没有修改原数据库写入权限、PG迁移、POS或公开JSON；没有开放新员工权限。
- 统一身份新增受控门店动作 `store.knowledge.read`，独立于POS_SERVICE、当班及设备；仍须有效EMP、任职、有效授权及真实门店归属。HQ授权界面可发起该动作，现有独立审批/撤销不变。不自动授予任何真实人员。员工知识路由接入时使用该动作及实际法人门店映射；若C已注册等价动作，统一成一个动作，勿重复授权。
- 员工知识/双方法/位置源包（knowledge_core.py、pg_adapter.py、001_knowledge.sql、knowledge.js、knowledge.css）在本轮环境未取得原始文件；不伪造它们已接入。本提交包含一个保留的 knowledgeMount 容器用于接管既有源码，默认隐藏，不能把它当成功能。原始交接包存在于其他聊天历史的下载记录；若C已有私有文件，直接复用。
## 与知识中心合流（C按实际已取得的源码完成，不重写）
1. 以真实systemd/PID/current及完整SHA定位C现用identity、ingress和商品页。合并本提交的三份前端及一处搜索差异，保留C实际身份/路由/业务补丁。
2. 原交接包先核验实际源码和测试，不按文件名臆造接口。将已存在的knowledge core/adapter/migration/JS/CSS接入同一identity进程及原catalog主库；重复功能只保留一个。知识编辑挂入 #knowledgeMount，只有服务端能力及真实路由核验通过后显示。若原包没有实际host回调，按 #58 契约最小接入，先核实审批和角色映射；员工端不得借用POS会话。
3. 员工侧固定入口（建议 /staff/knowledge，实际与C现有统一路由协调），需有效EMP和已授权门店读取，不要求POS设备/当班。只显示已核准标准；替代做法全局关闭不展示，开启但本店批次/瓶签/效期未确认只提示暂未开放。位置按法人、店、物品类型、永久ID查询，本店缺记录显示“本店暂无数据”，不跨店复制。非公开字段、供应商、成本不下发。
4. 管理侧：原C/K目录与销售账本仍为权威；知识版本/方法及位置关系只作同库扩展，非第二商品主库。C/K新增、停用、套餐槽位、K销售审批必须匹配真实源/正式价契约。现有 #64 的 retire 只是申请，不得宣称停用已完成；原K销售没有正式价格契约，不能凭参考价实现。K组合结构改动需沿既有bundle_slot/规范包验证，不以覆盖文本冒充结构维护。图片仅复用经核实媒体路径；禁止上传内部配方图到顾客公开资源。
5. 公开菜单HTML/CSS/JS/网址/二维码不改。仅获准的销售版本发布走原投影；内部知识、位置保存不触发公开刷新。
6. 一次集中实机验收：有效员工HTTPS登录、查实际获准商品、标准/替代状态、展开本店物品位置；管理者在现有网页改配方/位置，审核生效后员工读同一版本；本店改位置不影响他店，撤权拒绝，重启持久化；获批准C/K销售走既有合法契约，菜单外观不变。固定SHA、实际范围集中确认，真实使用通过才标 P0_KNOWLEDGE_LIVE。禁止因为缺旧包重写整个架构，明确缺失文件及唯一获取方式。
