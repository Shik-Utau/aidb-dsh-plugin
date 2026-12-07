# AIDB 云端数据库现状、接口能力与部署形态

本报告对应 Wayfinder [Issue #2] 和 Research [Issue #3]。后续接入调研对应 [Issue #4]，产品与架构决策对应 [Issue #5]。

## 1. 云端数据库的定位、技术栈与数据模型

**CloudDB 已有 PostgreSQL 源码实现。** 上游将用户计算历史放入本地 ASE SQLite，将可复用的外部计算构型放入由后端整理的 PostgreSQL；Reforging 从 OMAT 等外部数据源清洗、分类并入库，Renaissance 计算数据缺口，再由用户选择是否复用云端记录。项目声明了 SQLAlchemy、`psycopg[binary]`、ASE 与可选 FastMCP 依赖。已查阅的数据库工厂、配置和包依赖中，未发现 MongoDB 后端或与 `LocalASEWorkspace` 对称的 `RemoteWorkspace` / `CloudWorkspace`。 [AIDB README][A-README] · [依赖][A-pyproject] · [数据库工厂][A-factory] · [本地工作区][A-local]

| 存储路径 | 已核实的模型和身份 |
| --- | --- |
| Reforging 目录 `materials_records` | `create_required_tables` 建立单表，`id BIGSERIAL` 是主键，`structure_hash` 唯一。单列保存组成、化学式、原子数、计算软件与泛函、DFT+U、分类标签、能量、力、应力及来源字段，完整清洗记录写入 `metadata JSONB`。Renaissance 的直接 SQL 查询读取这张表。 [建表与写入][A-writer] · [查询][A-query] |
| 上游 canonical PostgreSQL | `init-db` 默认加载版本化 SQL。DDL 将结构与计算拆表，按 `bulk_base_pbe`、`bulk_dft_u_archive`、`pbe_d3_archive`、`special_settings_archive` 分路，另有 `workflow` 保存重算任务、入库批次、拒绝记录和结构标签。结构/计算使用 UUID 内部主键与表内唯一的文本 `record_id`；计算表具有能量、力、应力、维里和来源元数据，干净 PBE 与 DFT+U 路径各有约束。上游未发现这套表与 `materials_records` 的统一查询或迁移契约。 [初始化][A-init] · [SQL DDL][A-sql] · [仓储][A-repos] · [目录查询][A-query] |
| 插件本地 AIDB | `LocalASEWorkspace` 保存 ASE SQLite 行和按记录取回的 JSON sidecar；`ase_sqlite.path` / `json_sidecar_path` 是插件模板的显式文件位置，配置中的相对路径以 YAML 所在目录为基准。当前查询以 `backend: local` 标识范围，读写操作通过 `scripts/operate.py` 和随包 Python 脚本进行。 [本地工作区][A-local] · [插件配置模板](../../skills/ai-ready-db/templates/renaissance_config.yaml) · [插件 `workspace_config`、`query_records`](../../skills/ai-ready-db/scripts/aidb_ops.py) · [统一入口](../../scripts/operate.py) |

上游 `generate_record_id` 对 `source_dataset`、`source_id`、结构哈希、按 12 位小数舍入的能量、泛函、Hubbard U 布尔值和计算类型生成截断到 32 个十六进制字符的 SHA-256 摘要；`compute_structure_hash` 对结构、约化化学式、排序后的元素和位点数生成 40 个十六进制字符的 SHA-256 摘要。目录的数字主键、目录按结构去重的键与本地/分路库的材料记录 ID 各有用途，目前未发现跨库身份或跨租户去重契约。 [哈希实现][A-hash] · [目录 DDL][A-writer] · [分路 DDL][A-sql]

## 2. 核心 API、协议与科学元数据

### 已实现的入口

| 入口 | 查询、读写与状态能力 |
| --- | --- |
| 目录 Python 接口 | `query_relevant_cloud_records` / `fetch_cloud_records` 通过 DSN 直连并返回行字典，按数字 `id` 排序，可传 `limit`。`count_relevant_cloud_records` 使用同一条件计数。四个等值过滤键为 `software`、`xc_functional`、`spin_state`、`system_type`，取交集；未知键被忽略。未发现目录按 `record_id` 查询、结构/元素近邻检索、分页游标或独立导出端点。canonical 仓储另有 CleanBase / DFT+U 的 `get_by_record_id`。 [目录查询][A-query] · [canonical 仓储][A-repos] |
| 后端入库与状态 | `reforge_omat_to_postgres` 接受数据路径与 PostgreSQL URI，建表、筛查并调用 `insert_cleaned_records`，返回插入和重复计数。写入函数先收集全部记录，再在一个事务内逐条执行 `INSERT … ON CONFLICT (structure_hash) DO NOTHING`；签名中的 `batch_size=500` 未用于分批。canonical CLI 有 `init-db`、`route-to-cloud`、`archive-recalc` 与 `status`；`status` 在 PostgreSQL 后端读取分路表计数及重算任务状态，属于 CLI 探测。 [Reforging][A-reforge] · [事务及去重][A-writer] · [CLI][A-cli] · [状态实现][A-factory] |
| Renaissance + MCP 的 DSN 工作流 | `ai_ready_db_finetune_plan` 统计本地记录及匹配的云端记录；`accept_cloud_plan` 查询云端行并返回取回数量和本地 `training_local.h5` 路径，该 HDF5 由本地 ASE 查询产生。拒绝动作返回按本地数据计算的缺口。FastMCP 注册四个工具，包括列动作、运行 Renaissance 动作、生成 VASP 输入和 OMAT Reforging；同时注册资源与提示。源码 `mcp.run()` 用默认 transport，README 给出本地启动命令；未发现 AIDB 自带的网络 CloudDB 地址、通用 HTTP/gRPC 数据 API、面向托管服务的客户端 SDK、流式下载或独立 health/readiness 路由。 [Renaissance 入口][A-entrypoints] · [缺口计算][A-gap] · [本地 HDF5][A-hdf] · [MCP 注册][A-mcp] · [启动文档][A-README] |
| Renaissance CLI 的 TargetProfile 工作流 | `plan-finetune`、`accept-cloud-reuse` 和 `pull-from-cloud` 所用的 `query_cloud_by_target_profile` 依赖进程级可注入 hook，默认返回空列表。在已传入 `MaterialRecord` 时，`pull_cloud_records_to_local` 会写入当前本地 ASE，记录 `cloud_record_id`、`cloud_retrieved` 和 `retrieved_from_cloud`。`sync-to-cloud` 仅返回未同步/需确认，`upload-new-records-to-cloud` 只评估写入资格并返回结果；后者通过来源校验禁止将已拉取的记录作为新的本地 DFT 重新上传。未发现把目录行映射到此 hook 的默认接线。 [CLI][A-cli] · [hook 与导入/同步][A-sync] · [接受复用][A-decision] · [上传策略][A-upload] · [来源校验][A-provenance] |
| DSH / OAW 插件 | 本地工具包含绑定、结构/属性条件查询、按记录详情、VASP 双文件归档、批量归档及回执/重试、`extxyz`/`poscar`/`html`/`temperature` 导出及 DPA 准备/确认。DSH Typert `aidb/read` 面向会话结果、详情、内容、回执和导出交付；OAW 通过卡片能力调用同一核心，通过本地文件和 SQLite 判断数据库就绪。已发布代码中的这些入口未发现 CloudDB DSN 绑定、云端查询或云端写入。 [插件工具清单](../../README.md) · [本地契约](../../skills/ai-ready-db/references/interface-contract.md) · [分发器](../../python/aidb_plugin/operations.py) · [DSH Remote 定义](../../src/remote.ts) · [OAW runner](../../adapters/oaw/src/oaw_aidb/runner.py) · [OAW `_probe_database`](../../adapters/oaw/src/oaw_aidb/readiness.py) |

### 科学字段的兼容性与缺口

- **能量、力、应力、维里。** 插件归档最后一帧，明确能量为 `e_0_energy`（eV/cell），力为 eV/Å；导出验证应力和维里，使用拉伸为正的应力约定与 `virial = -V × stress`。上游 `MaterialRecord` 和 canonical DDL 可承载这些张量；上游规范化代码有应力单位/符号处理。目录顶层只列出 `energy`、`forces`、`stress`，其它随整行进入 JSONB；Reforging 的 `normalize_energy` 和 `normalize_forces` 原样返回，缺少应力单位时才填默认标签。未发现目录跨来源保证 `e_0_energy` / `e_fr_energy` 语义、力单位、应力符号和维里完整性的接口契约。 [插件 `parse_vasp_result`](../../python/aidb_plugin/vasp_archive.py) · [插件 `_tensor_labels`](../../python/aidb_plugin/exports.py) · [材料模型][A-material] · [应力处理][A-stress] · [canonical DDL][A-sql] · [目录规范化][A-reforge-normalize] · [目录写入][A-writer]
- **Hubbard U。** canonical 计算表声明 `has_hubbard_u`，按路由区分可复用清洁 PBE 与 DFT+U；目录另有可空 `dft_u` 与 `u_values`，其写入值由输入 `hubbard_u` 推得，四个直连过滤键不含该字段。插件用 `known_hubbard_u` 保留证据不足时的未知状态，并显式用归一化布尔值计算记录 ID。固定上游提交的 `normalize_json_record` 调用漏传该必填参数，项目打包代码和已发布包均记录这项修补。 [canonical DDL][A-sql] · [目录写入][A-writer] · [目录查询][A-query] · [上游规范化][A-normalize] · [ID 签名][A-hash] · [插件辅助脚本](../../skills/ai-ready-db/scripts/aidb_ops.py) · [打包修补](../../scripts/package.py) · [v0.1.3 发行资产][release]
- **VASP 双文件来源。** 插件保留 `vasprun.xml` / `OUTCAR` 的解码内容与原始文件 SHA-256、两文件交叉核验信息及末帧索引；`source_id` 为 `vasp:{SHA256(xml_hash + ":" + outcar_hash)}:{frame_index}`。插件归档还用两份文件证据回读确认同一帧。目录的 `source_dataset`、`source_id`、`metadata` 和 canonical 的 `source_metadata` 可承载来源信息；未发现端到端验证双文件指纹、管理原件或用云端制品 ID 代替工作区路径的 API 契约。 [插件 `parse_vasp_result`](../../python/aidb_plugin/vasp_archive.py) · [归档回读](../../python/aidb_plugin/archive_database.py) · [目录写入][A-writer] · [canonical DDL][A-sql]
- **DPA 微调准备。** 插件从本地已核验源文件经 `dpdata` 提取帧、按化学式组织互斥训练/验证数据并生成 DeepMD 数据和可按哈希确认的方案。数据集记 `e_fr_energy`、力 eV/Å、维里 `+σ_VASP × V = -σ_tensile × V`（eV）；确认时重新核对方案和制品摘要。上游 DSN 动作有缺口统计和本地 HDF5 导出，TargetProfile 有可注入检索与本地拉取；CLI `run-finetune` 返回数据转换和训练命令方案（`status: planned`）。未发现现有云端行直接满足本插件所需的成对源文件可访问性、帧语义和不可变制品契约。 [插件 `_source_files`、`_frames`、`prepare_finetune`、`confirm_finetune`](../../python/aidb_plugin/finetune.py) · [插件 DPA 契约](../../skills/ai-ready-db/references/interface-contract.md) · [DSN 工作流][A-entrypoints] · [TargetProfile 工作流][A-decision] · [DPA CLI][A-dpa-cli]

## 3. 鉴权、隔离与运行约束

- **数据库访问。** canonical 用 `postgres.url`，Renaissance DSN 动作用 `cloud_postgres_uri`，OMAT Reforging 用 `postgres_uri`；示例连接串使用 `postgresql+psycopg`，源码把 URI 交给 SQLAlchemy。PostgreSQL 客户端可通过连接参数表达用户、口令、TLS 相关选项和连接超时；现有 AIDB 源码未给出生产使用的凭据签发方式、角色/GRANT、行级隔离策略、TLS 要求、租户键、配额或超时配置。未发现 CloudDB 应用层 token、API key、session 或 mTLS 接入契约。用户批准复用是数据流转的业务步骤。 [canonical 配置][A-config] · [Renaissance 配置][A-renaissance-config] · [Reforging][A-reforge] · [数据库连接][A-init] · [canonical DDL][A-sql] · [复用流程][A-README] · [PostgreSQL 连接参数][postgres]
- **并发与部署。** 源码证实 PostgreSQL 事务和唯一约束、可初始化的 SQL、可选 MCP 入口。目录查询每次建 engine 后在连接事务中执行；未发现服务级连接池调参、语句超时、速率限制、SLA、上线拓扑、备份/恢复约定或可用的生产地址。官方功能分支把 MatMaster 接入 Ali / SZLAB PostgreSQL 列为远期规划，两套 CloudDB 示例使用本机占位连接串。MatMaster 平台作者的论文证实平台在运行，未给出这个 AIDB 目录的部署信息；上游 GitHub API 查询到的 deployments、releases、environments 均为 0。没有执行实际云库连接、写入或负载测试。 [目录查询][A-query] · [目录写入][A-writer] · [仓储事务][A-repos] · [MCP 启动][A-README] · [MatMaster 规划][A-requirements] · [Renaissance 示例][A-renaissance-example] · [Reforging 示例][A-reforge-example] · [MatMaster 平台论文][matmaster] · [AIDB 仓库][A-repo]
- **本地运行边界。** DSH 的 `aidb/read` 将 wire `sessionId` 按 Typert `session` 资源鉴权解析成可信会话和工作区；Python 在工作区 `.aidb-sessions/<SHA256(session_id)>` 下持久化绑定和结果，并验证绑定 ID 与配置哈希，缺省绑定只读。`binding.lock` 与 sidecar 邻接的 `.aidb_ops.lock` 使用文件锁保护各自的本地操作；归档锁内核实和回读。DSH 查询/批次默认 60/600 秒，网关对非批次留有进程级余量；OAW runner 使用默认 60/600 秒并在取消/超时时终止子进程组。OAW 还按卡片能力区分 read/write/manage，对外脱敏路径。这些边界的作用域是宿主会话、卡片和本地文件。 [DSH 宿主](../../src/remote-host.ts) · [运行配置](../../README.md) · [进程网关](../../src/gateway.ts) · [会话绑定](../../python/aidb_plugin/service.py) · [数据库锁](../../skills/ai-ready-db/scripts/aidb_ops.py) · [归档回读](../../python/aidb_plugin/archive_database.py) · [OAW 能力](../../adapters/oaw/README.md) · [OAW runner](../../adapters/oaw/src/oaw_aidb/runner.py) · [OAW 脱敏](../../adapters/oaw/src/oaw_aidb/readiness.py)
- **可参考的桥接与平台。** AIDB 的 `codex/matcreator-ci-bridge` 分支含 `aidb_server.py` / `aidb_client.py`，通过权限为 `0600` 的 Unix socket 传 JSON argv，服务端按 CLI 白名单处理且串行接受连接，客户端可重试部分连接失败。分支验收文档报告一轮 100/100 并发发起的读请求成功、p95 3.3197 秒，测试库为空的合成 ASE 本地库。MatCreator 对应功能分支的 FastAPI 暴露按 user/session 路由的结果、详情、作业完成回执和导出，先检查会话存在，再进入本地 `SessionAIDB`；公共主分支另有 nginx/FastAPI 控制平面和按用户隔离的 Docker worker 部署文档。这些证据分别支持本机 IPC 与宿主部署参考，CloudDB 的端到端鉴权、租户数据隔离和容量仍待验证。 [桥接服务][A-bridge-server] · [桥接客户端][A-bridge-client] · [验收记录][A-bridge-test] · [MatCreator 路由][M-api] · [MatCreator 本地服务][M-service] · [MatCreator 主分支部署][M-deploy]

## 4. 可复用证据与后续空白

### 已证实的事实及取证范围

- **项目与发行基线。** 本仓库取证 HEAD 为 `929e99d718366121efef551670608b66ad793182`。项目 README 和 `scripts/package.py::AIDB_SOURCE_REVISION` 固定运行时代码为 `a4876461835d127a29a7e5dd712d28402cc91164`，与查阅时的上游 main 一致。本仓库 `docs/source-fingerprints.json` 同时保留 `aidb_commit=0f560ee3bf72d076aa438a04c0181f791458ab76` 和 MatCreator `46737212860c53ca739c28ee02ac8db2a2fab7fc`，其中前者通过已授权的 AIDB GitHub commit 接口查询返回 HTTP 422，无法从该仓库解析，不能据此认定源码内容。官方 `v0.1.3` 资产通过配套 SHA-256 校验，包内 `PROVENANCE.json::portable_runtime.aidb_revision`、`patches` 分别记录该固定提交和 Hubbard U 修补。资产有 PostgreSQL 查询、同步策略和写入模块及 MCP 源码，未打入 canonical SQL 文件或该分支的 IPC 服务端与客户端。 [项目 README](../../README.md) · [打包脚本](../../scripts/package.py) · [源码指纹](../source-fingerprints.json) · [运行时提交][A-commit] · [v0.1.3 发行资产][release]
- **本机实查。** 用 OAW 的 `aidb-daily/science/bin/python`（Python 3.12.16，ASE 3.30.0，pymatgen 2026.10.24，SQLAlchemy 2.1.9）和本机 OAW 0.1.3 pack 的 `core/runtime/aidb` 成功导入 `LocalASEWorkspace` 和云端查询模块；这个解释器未发现 `psycopg` 或 `fastmcp`。离线调用 `cloud_query._where_clause` 证实未知的 `record_id` 条件被忽略，`cloud_sync._CLOUD_QUERY_HOOK` 初值为 `None`。本机 pack、校验通过的发行资产和上游固定提交的 `cloud_query.py`、`cloud_sync.py`、`postgres_writer.py`、`factory.py`、`mcp_server.py` 内容逐一相同。安装副本定位见下方复查说明。 [本地工作区][A-local] · [目录查询][A-query] · [同步 hook][A-sync] · [上游依赖声明][A-pyproject] · [发行资产][release]
- **上游范围。** AIDB 官方仓库 `Zikkying/Ai-ready_Database` 为私有，本次经已授权 GitHub 访问，链接需有仓库权限。该账号查询到的四个分支为 main、`feature/matcreator-integration`（`95036636e9d1c07ad25cd5e7c82c4e720f00d1f3`）、`codex/matcreator-ci-bridge`（`87148777fc9995a6d2e3bd85571ee8e20ff53181`）和 `codex/fix-normalization-hubbard-u`（`db64160dabe4881aea27870ecd6655d3e2e0d392`）。MatCreator 对照了 `codex/aidb-vasp-pr` 的指纹提交和公共主分支 `436eec78f4f51b2619197d7f4732b38f274eab33` 的部署文档。用提交中的文件重新计算 SHA-256，MatCreator 清单 9/9 匹配；AIDB 桥接分支匹配历史 skill 清单的 11/17，含 server、client、loop adapter、基准脚本和 bridge 配置模板。项目关联的 `ai-ready-database-plans` README 将其内容定位为规划与讨论。有关未发现实现的结论限定于所列版本、可访问一手文档及本机安装副本。 [AIDB 仓库][A-repo] · [桥接分支提交][A-bridge-commit] · [源码指纹](../source-fingerprints.json) · [MatCreator 功能分支提交][M-commit] · [MatCreator 主分支提交][M-main] · [关联规划仓库][plans]

本机复查位置以 `../oaw-poc/.open-agent-world/` 为基准。解释器为 `aidb-daily/science/bin/python`，安装代码为 `development/preview/browser-preview/packs/installed/science.aidb/0.1.3/runtime/src/oaw_aidb/core/runtime/aidb/`，对应来源清单位于 `core/PROVENANCE.json`。

### 未发现既有实现／需后续决策

| 空白及证据 | 后续票据 |
| --- | --- |
| **目标服务与兼容面。** 未取得已部署目录的 URI、服务所有者、环境/数据版本、支持承诺及实际表布局。已有直接 PostgreSQL、canonical 仓储、MCP 与 MatCreator 本地 API 的源码，需确认接入目标和运维接口。 [目录查询][A-query] · [数据库工厂][A-factory] · [MatMaster 规划][A-requirements] · [MatCreator 路由][M-api] | [Issue #4] 核实可接入服务、维护方式及适配点；[Issue #5] 拍板场景和承载形态。 |
| **查询、制品与科学语义。** 未发现统一跨库过滤、分页、ID 映射、结构去重或数据制品契约；需确定行到本地 `MaterialRecord` 的映射、字段完备要求、能量/应力约定、VASP 原件与 DPA 数据集的交付凭证。 [目录查询][A-query] · [本地记录模型][A-material] · [插件微调准备](../../python/aidb_plugin/finetune.py) | [Issue #4] 比较数据映射与可验证性；[Issue #5] 决定查询、导出及 DPA 能力边界。 |
| **写入与一致性。** 未发现通用的云端归档、批次回执、双向同步、冲突解决或跨库幂等接口。目录入库与 canonical 批次处理属于后端；TargetProfile hook、来源标记、上传校验和插件本地批次回执可作为对照。 [目录写入][A-writer] · [canonical CLI][A-cli] · [同步 hook][A-sync] · [上传策略][A-upload] · [插件批次回执](../../python/aidb_plugin/batch_archive.py) | [Issue #4] 调研只读、按需缓存、显式推送等联动路径；[Issue #5] 决定写入权威、冲突和弱网重试规则。 |
| **身份及运行。** 未发现生产凭据签发、租户授权与敏感字段边界、连接/语句超时、配额、服务健康、备份恢复与故障降级契约。现有本地 readiness、会话隔离和网关超时可用作接入设计的参考。 [数据库连接][A-init] · [canonical DDL][A-sql] · [DSH 网关](../../src/gateway.ts) · [OAW readiness](../../adapters/oaw/src/oaw_aidb/readiness.py) | [Issue #4] 调研 DSN/代理等选择及运行成本；[Issue #5] 决定认证、授权、配置脱敏与运维责任。 |

[Issue #2]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/2
[Issue #3]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/3
[Issue #4]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/4
[Issue #5]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/5
[release]: https://github.com/Shik-Utau/aidb-dsh-plugin/releases/tag/v0.1.3
[A-repo]: https://github.com/Zikkying/Ai-ready_Database
[A-commit]: https://github.com/Zikkying/Ai-ready_Database/commit/a4876461835d127a29a7e5dd712d28402cc91164
[A-README]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/README.md
[A-pyproject]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/pyproject.toml#L5-L34
[A-factory]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/database/factory.py#L31-L88
[A-repos]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/database/repositories.py
[A-sql]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/sql/001_create_ai_ready_materials_schema.sql
[A-init]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/database/postgres.py
[A-config]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/config.py
[A-renaissance-config]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/config.py#L11-L38
[A-local]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/local/local_workspace.py#L20-L101
[A-hdf]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/local/local_ase_db.py#L52-L86
[A-hash]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/hashing.py#L10-L49
[A-material]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/material_record.py
[A-stress]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/stress.py#L29-L55
[A-normalize]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/normalization.py#L137-L185
[A-provenance]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/provenance.py#L6-L13
[A-writer]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Reforging/postgres_writer.py#L10-L88
[A-reforge]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Reforging/reforge_omat.py#L15-L61
[A-reforge-normalize]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Reforging/normalize.py#L6-L27
[A-query]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/cloud/cloud_query.py#L8-L42
[A-sync]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/cloud/cloud_sync.py#L9-L41
[A-upload]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/cloud/cloud_upload_policy.py#L13-L36
[A-entrypoints]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/skills/entrypoints.py#L24-L53
[A-gap]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/fine_tune_planer/gap_planner.py
[A-decision]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/fine_tune_planer/user_decision.py#L13-L43
[A-cli]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/cli.py
[A-mcp]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/mcp_server.py#L147-L167
[A-bridge-server]: https://github.com/Zikkying/Ai-ready_Database/blob/87148777fc9995a6d2e3bd85571ee8e20ff53181/skills/ai-ready-db/scripts/aidb_server.py#L139-L207
[A-bridge-client]: https://github.com/Zikkying/Ai-ready_Database/blob/87148777fc9995a6d2e3bd85571ee8e20ff53181/skills/ai-ready-db/scripts/aidb_client.py#L210-L249
[A-bridge-test]: https://github.com/Zikkying/Ai-ready_Database/blob/87148777fc9995a6d2e3bd85571ee8e20ff53181/docs/test-results/aidb-skill-acceptance-20261003.md
[A-requirements]: https://github.com/Zikkying/Ai-ready_Database/blob/95036636e9d1c07ad25cd5e7c82c4e720f00d1f3/docs/requirements.md#L57-L65
[M-commit]: https://github.com/AI4MS/MatCreator/commit/46737212860c53ca739c28ee02ac8db2a2fab7fc
[M-main]: https://github.com/AI4MS/MatCreator/commit/436eec78f4f51b2619197d7f4732b38f274eab33
[M-api]: https://github.com/AI4MS/MatCreator/blob/46737212860c53ca739c28ee02ac8db2a2fab7fc/web/aidb_api.py#L21-L133
[M-service]: https://github.com/AI4MS/MatCreator/blob/46737212860c53ca739c28ee02ac8db2a2fab7fc/src/matcreator/aidb/service.py
[M-deploy]: https://github.com/AI4MS/MatCreator/blob/436eec78f4f51b2619197d7f4732b38f274eab33/docs/deployment/server.md#L1-L20
[postgres]: https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-PARAMKEYWORDS
[A-dpa-cli]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/cli.py#L254-L277
[A-renaissance-example]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/examples/renaissance_config.yaml#L9-L17
[A-reforge-example]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Reforging/examples/omat_reforging_config.yaml#L1-L4
[A-bridge-commit]: https://github.com/Zikkying/Ai-ready_Database/commit/87148777fc9995a6d2e3bd85571ee8e20ff53181
[matmaster]: https://arxiv.org/html/2512.20469#S4
[plans]: https://github.com/Shik-Utau/ai-ready-database-plans/blob/6cd6becec7df2168bcfd483f544556eff166db0f/README.md#L1-L11
