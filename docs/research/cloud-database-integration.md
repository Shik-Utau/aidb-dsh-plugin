# AIDB 云端数据库接入、本地承载与联动调研

本报告对应 Wayfinder [Issue #2] 的第二张 Research Ticket [Issue #4]，承接 [Issue #3] 的 [云端现状报告](cloud-database-landscape.md)。以插件本地 `dev` 源码 `929e99d718366121efef551670608b66ad793182`、官方 DSH 发行标签 `v0.1.3`（`b83b9466e8c2bad598af6c8fac067c2abb021df7`）及该 pack 版本为基线。本文相对源码链接的行号对应插件取证提交，上游链接固定到各自提交。AIDB 与部分 OAW 平台引用需要相应仓库访问权限。部署结论以可核验源码、包内容和离线复查为限，真实远端的凭据、schema、网络延迟与并发能力尚未验证。 [发行标签][release-tag] · [AIDB 固定运行时][i4-aidb] · [OAW 平台][H-oaw-platform] · [MatCreator 功能分支][i4-mat]

1. **接入。** Python 直连可复用 Reforging 目录查询的窄接口，canonical 分路需要独立数据契约。HTTP/gRPC/MCP 代理可以集中连接、授权和版本转换，需要先定义服务端协议。可信配置、绑定及就绪检查贯穿两种路径。 [目录查询][i4-query] · [canonical DDL][i4-sql] · [MCP 注册][i4-mcp] · [OAW readiness][H-oaw-readiness]
2. **承载。** 云绑定、独立云源和统一 Source 接口的差别在于写入目标、历史结果归属及跨源能力。独立目录可保留现有本地归档绑定；统一接口可支持更多来源，但要处理离线缓存及不同能力的契约。 [现有绑定][H-session] · [本地工作区][I4-A-Local] · [上游拉取][i4-sync]
3. **维护。** 当前锁文件及复核环境缺少 PostgreSQL 驱动。接入需验证两个发行路径的依赖，单独管理凭据、schema 版本及远端 deadline。宿主的进程组回收负责本机进程，远端写入是否提交由权威回执确认。 [发行与清单][release] · [科学锁](../../release/requirements-science.lock) · [DSH 回收][H-dsh-close] · [OAW 取消][H-oaw-cancel]
4. **联动。** 目录结果可按需物化到隔离缓存。上云应从已核验归档出发，定义来源防回流、冲突、幂等与远端回执。结构可见、带标签导出与 DPA 各有证据门槛。具体组合由 [Issue #5] 决定。 [上传策略][i4-upload-policy] · [本地归档](../../python/aidb_plugin/archive.py) · [导出](../../python/aidb_plugin/exports.py) · [DPA 准备](../../python/aidb_plugin/finetune.py)

## 1. 本地接入链路

### 1.1 双宿主边界

两个宿主共用 `scripts/operate.py` 的 JSON 请求，字段为 `operation`、`args`、`trusted_context` 和 `runtime`。脚本从 stdin 有界读取 JSON，加载运行时源码后调用同一个 Python 分发入口。新增数据源如在 Python 注册，可以让两边共用来源识别、筛选、记录转换、结果持久化和错误契约。若把云客户端放进 Node 网关，OAW 没有这层，需另接同一个服务或另做适配。 [共用入口][H-operate] · [DSH 进程调用][H-dsh-spawn] · [OAW 进程调用][H-oaw-spawn]

| 宿主 | 可信身份和授权 | 配置和界面 |
| --- | --- | --- |
| DSH | 工具从派发 Agent 的 session header 取得会话 ID、工作目录和父会话。工作目录服务可为该 Agent 确认实际目录。Web `aidb/read` 由 Typert 将 wire `sessionId` 作为 `session` 资源授权并解析 Host scope，活动会话用宿主目录或 header，持久会话用投影恢复工作目录。Remote 白名单为 `result`、`detail`、`content`、`export`、`export_receipt`、`export_file`、`archive_receipt` 和 `archive_batch_receipt`，其中 `export` 会生成本地制品。已有真实 Remote 测试覆盖拒绝无权调用和跨会话找不到内容、归档及批次回执。 | profile/全局 `cordis.patch.yml` 按整块替换配置。Gateway 使用包内固定 AIDB 源码，检验解释器可执行、工作区可读、配置路径为可读的绝对路径。Gateway 在缺少 `default_config_path` 时有 `AI_READY_DB_CONFIG` 回退，但插件 Zod schema 对该字段及三个微调配置字段声明了非空字符串。依赖宿主配置验证的回退路径应按正常挂载入口核实。 [工具 scope][H-dsh-tools] · [Config][H-dsh-config] · [Remote scope][H-dsh-scope] · [Remote 白名单][H-dsh-contract] · [DSH Typert 0.2.3-alpha.2][H-dsh-typert] · [Remote 测试][H-dsh-remote-test] · [配置文档][H-dsh-doc] |
| OAW | `science.aidb` 卡片的能力经 `context.node_resource_action` 调用。平台为已解析节点构建 `NodeResourceContext`，对能力调用核对连接和能力，提供节点存储、取消事件和节点限域密钥解析接口。runner 由 `resource.node_id` 生成 `oaw:<node_id>`，由节点存储里的配置选择工作区。多张卡片可以通过 `workspace_root` 指向同一工作区，节点会话目录仍按不同 ID 隔离。卡片的查询、写入、管理连线分别授予工具能力，管理连线需要确认。 | 卡片配置字段保存到节点 `runtime.json`，配置优先于 OAW worker 环境变量，配置路径另可回退到 `AI_READY_DB_CONFIG`，没有工作区覆盖时用卡片管理的存储。解释器须明确配置，源码优先使用 `OAW_AIDB_ROOT` 覆盖或打包副本。卡片 `status` 资源动作返回绑定摘要与 `read`、`archive`、`finetune` 三组 readiness，画布及工作区展示绑定状态、记录量及能力状态。 [OAW 卡片注册][H-oaw-register] · [卡片配置生命周期][H-oaw-lifecycle] · [OAW runner 配置][H-oaw-config] · [OAW 平台节点作用域][H-oaw-platform] · [OAW 卡片前端][H-oaw-frontend] |

当前核心将结果和绑定置于工作区 `.aidb-sessions/<SHA256(session_id)>`，绑定检验会话、工作区、期望的绑定 ID 及配置内容哈希。云端租户授权还需由宿主选定的来源/凭据与云端 ACL 联合验证。若同工作区缓存多个远端来源，结果、收据、游标与云端制品引用需保留宿主作用域、来源 ID、远端记录标识和绑定版本，读取时沿用当前会话与绑定校验。 [本地绑定及结果隔离][H-session]

DSH 的 `bind.config_path` 经绝对路径与可读性检查。OAW 的 `bind.config_path` schema 接受非空路径，核心以宿主进程工作目录解析。YAML 中 SQLite 与 sidecar 的位置需明确配置，绝对位置可以独立于会话工作区。宿主会话作用域隔离 AIDB 会话元数据、结果及制品权限，同一份数据库可以被多个会话使用。远端来源按管理员批准的来源配置解析，并保留具体路径与凭据边界。现有文件分页复核导出归属、当前绑定、文件指纹及偏移，每页至多 64 KiB。可沿用该接口交付已物化、已验真的远端制品。 [DSH 配置路径检查][H-dsh-spawn] · [OAW bind schema][H-oaw-bind] · [SQLite 配置解析][H-sqlite-config] · [制品分页][H-export]

- DSH 每次调用以工作区为 cwd 启动 detached Python，Linux x86-64 上向进程组发送 TERM/KILL，并在关闭、AbortSignal、运行超时或 stdout 超过 3 MiB 时清理进程组。非批次宿主期限为 `max(30, query_timeout + 30)` 秒，批次为 `batch_timeout`（默认 600 秒）。中断会产生 `cancelled` 或 `write_unverified`，批次可自动尝试读回持久回执。Python 核心另有 30 秒预检和 query adapter 的子进程超时。 [DSH 网关][H-dsh-spawn] · [网关回执与卸载][H-dsh-close] · [Python 预检][H-preflight] · [查询适配器][H-query-adapter]
- OAW 通过节点取消事件和 `start_new_session` 的子进程组取消调用。宿主期限直接使用 `query_timeout` 或 `batch_timeout`，后者还覆盖归档、任务登记、导出和微调。stdout 和 stderr 单独限制 16 MiB。取消或到期的写操作返回 `write_unverified`，提示查询或读回批次回执。OAW 平台取消时通知 handler 并等待运行任务收敛；runner 的 TERM/KILL 在取消/超时/超体积路径执行，正常退出没有 DSH 同款的额外进程组存活检查。 [OAW runner][H-oaw-spawn] · [OAW 取消和结果][H-oaw-cancel] · [OAW 平台取消][H-oaw-platform]

### 1.2 Python 直连 PostgreSQL（路径 A）

Python 层接入可让两个宿主共用客户端、字段转换和现有会话流程。下表比较可调用的固定上游实现。 [共享入口][H-operate] · [上游依赖][i4-deps]

| 上游入口 | 可以复用的能力 | 接入前必须补齐的契约 |
| --- | --- | --- |
| Reforging `materials_records` + Renaissance DSN Python 函数 | `query_relevant_cloud_records` / `fetch_cloud_records` 返回行字典，按目录内 `id` 排序，可设 `limit`，可另行计数。SQL 只接受 `software`、`xc_functional`、`spin_state`、`system_type` 四个等值条件。 | 未知键会静默忽略。将现有结构、元素、性质、U 值或 `record_id` 条件原样转发会扩大结果范围。适配器需明确支持项、限制结果量，拒绝不支持的条件，并约定 ID、分页、排序和必要字段投影。当前代码每次建 engine 并执行事务，`SELECT *` 可获取完整 JSONB，须按服务授权和数据体积限制投影。 [查询实现][i4-query] · [目录 DDL 与写入][i4-writer] |
| canonical PostgreSQL `postgres.url` | SQL DDL 按 clean PBE、DFT+U、PBE+D3、特殊设置和 workflow 分 schema，结构和计算以 UUID 连接。CleanBase 与 DFT+U 仓储支持按计算 `record_id` 读取。管理员 `route-to-cloud` 可分类、筛选后分路写入。 | 两个 `get_by_record_id` 的投影均不含力、应力、维里，导出须另有版本化行契约。目录与 canonical 使用不同表、列名和去重键，接入应识别目标布局。canonical 的 `status` 查询多个表的行数与任务状态，轻量 readiness 宜单独进行有界的连接、读取权限及 schema 检查。 `init-db` 返回原始 `postgres.url` 字符串，CLI 错误日志也输出原异常文本，均不宜直传到宿主。 [DDL][i4-sql] · [CleanBase 读取][i4-clean-read] · [DFT+U 读取][i4-u-read] · [路由写入][i4-route] · [状态计数][i4-counts] · [CLI 初始化][i4-init] · [CLI 输出][i4-cli-out] |
| Renaissance 的 DSN workflow、TargetProfile 与 FastMCP | DSN workflow 可统计缺口，接受时取回目录行并输出取回数量与本地查询生成的 `training_local.h5`。TargetProfile 入口提供进程内查询 hook，返回 `MaterialRecord` 后可拉取到 ASE。FastMCP 注册工作流动作、VASP 输入与 OMAT 入库。 | 两条 workflow 入口没有默认接线。TargetProfile 还带元素、化学式、标签、原型、DFT+U 等条件，超过目录的查询能力；空 hook 返回空列表。MCP 源码以默认 transport 启动，没有定义托管 CloudDB 的网络地址或查询/制品协议。若用 SDK 封装，适合复用已证实的窄接口并自行补齐端点、权限与错误约定。 [DSN workflow][i4-entries] · [TargetProfile][i4-profile] · [hook 与同步][i4-sync] · [MCP 注册与启动][i4-mcp] |
| 新建版本化只读视图或仓储 | 可在已有数据库上投影结构、计算、来源、单位与允许查询的字段，并提供稳定身份和可索引的过滤/分页。 | 需要数据库或服务维护方提供 DDL、索引、授权、回归测试与升级兼容承诺。视图可统一读模型；写入时仍要遵守目标存储的分路、去重和 provenance 策略。实现成本取决于实际运行的是目录表还是 canonical 分路。 [目录 DDL][i4-writer] · [canonical DDL][i4-sql] · [仓储读方法][i4-clean-read] |

Reforging 直连的初始适配范围是四个条件和限量读取，canonical 可读详情与更多科学字段的潜力较大，完整检索或联邦查询需要补齐仓储。直连需要实际服务端网络可达的 PostgreSQL、明确方言与已授权的 schema，并安装驱动。当前 Python 支持打包的上游模块导入，连接所需驱动见 §3.3。目录归档、canonical 管理命令及查询可使用权限不同的账户。 [目录查询][i4-query] · [canonical 仓储][i4-u-read] · [可用驱动声明][i4-deps] · [SQL 连接参数][pg-connect]

### 1.3 外部网关或服务代理（路径 B）

| 方案 | 改造成本和责任边界 |
| --- | --- |
| Node Gateway 访问代理 | DSH 已有会话和取消信号，可在 Node 注入源授权/Token、调用代理并传递 deadline。查询持久化、详情/文件回执由共同 Python 层维护，故需把规范化记录或可验证引用交给 Python；OAW 仍需经自己的 runner 接同一服务或另设宿主适配。若只在 DSH 试验可少改调用侧，双宿主需额外保持一致。 [DSH Gateway][H-dsh-spawn] · [共享分派][H-operations] · [OAW runner][H-oaw-spawn] |
| Python HTTP 客户端 | 可在共同 Python 进程封装请求及结果映射，复用两宿主的会话、导出与卡片逻辑。服务需要给出源/租户访问控制、可支持条件、分页、详情和版本化制品引用；当前短进程会付 HTTP 建连成本，可由服务侧池化数据库连接。依赖可选标准库或在两种发行方式声明同一客户端。 [共享入口][H-operate] · [本地查询/详情分派][H-operations] · [MatCreator 会话路由][i4-mat-api] · [两套依赖](../../adapters/oaw/requirements-base.txt) |
| Python 或 Node 的 gRPC / 远程 MCP 客户端 | gRPC 可定义类型化记录和错误合同，需服务、proto/生成产物、运行时依赖及 deadline。MCP 可承载按权限发布的工具与资源，需定义部署 transport、网络授权、查询与制品工具；上游 FastMCP 入口仅展示本地动作注册和默认启动。两者均需要具体部署和协议的实证。 [gRPC deadline][grpc-deadlines] · [MCP transport][mcp-transport] · [上游 MCP][i4-mcp] |

AIDB 的分支桥接是 Unix socket JSON argv 服务，串行处理白名单内的本地命令；MatCreator 功能分支用 FastAPI 按 user/session 查找本地 `SessionAIDB`，校验制品的工作区归属，主分支另有 nginx 控制平面与每用户 Docker worker 部署说明。这些实现分别给出本机常驻进程和宿主服务路由参考。当前取证范围未找到可配置即调用的 AIDB CloudDB HTTP/gRPC 地址或网络 MCP 查询服务。 [桥接服务][i4-bridge-srv] · [MatCreator 路由][i4-mat-api] · [导出路由][i4-mat-export] · [MatCreator 查询服务][i4-mat-query] · [部署文档][i4-mat-deploy] · [Issue #3 API 取证](cloud-database-landscape.md)

### 1.4 扩展配置、绑定与 readiness（路径 C）

- **配置注入。** DSH 的 `cordis.patch.yml` 注册插件；宿主 profile/homeroot 提供完整 `config`。DSH schema 要求 `python`、默认库路径、微调输出路径、检查点和分支等项，Gateway 对部分运行配置还实现了环境回退。OAW 的节点模型 `AidbConfig` 声明解释器、默认 YAML、工作区、时限和微调设置；runner 从节点 `runtime.json` 及 worker 环境导出本地 runtime。云扩展可在两边的可信配置中声明源别名、能力与凭据引用，使 `args` 只携带业务输入。 [Patch](../../cordis.patch.yml#L1-L3) · [DSH 插件 schema][H-dsh-config] · [DSH Gateway][H-dsh-spawn] · [OAW 模型](../../adapters/oaw/src/oaw_aidb/__init__.py#L30-L58) · [OAW runtime][H-oaw-config]
- **绑定与验证。** 可扩展 `AidbConfig` / `aidb_bind` 接受带类型的目标，也可保留既有本地绑定并注册独立来源。需为旧 YAML、持久 `binding_id`、只读缺省选择与缓存结果定义兼容，避免配置轮换后旧结果路由到另一个库。读取来源权限和写入绑定权限应分别计算；readiness 可复用卡片状态机制并增加每个源及其能力探测。路径 A、B 担任传输层，C 提供宿主配置、授权与状态入口。 [本地 YAML 校验][H-sqlite-config] · [绑定及哈希][H-session] · [OAW 就绪][H-oaw-readiness]

## 2. 本地承载形态及接口影响

当前会话服务保存 YAML 规范化路径及内容哈希，每次显式绑定生成新的 UUID，并对缺省绑定标记只读。SQLite 与 JSON sidecar 路径由 YAML 明确指定。查询结果、任务归档和微调计划都引用绑定；切换后，原绑定结果受当前绑定 ID 校验。候选形态需显式规定云目录与本地写入目的地的关系，以及旧 `binding_id` 和历史结果的可读性。 [配置与工作区](../../skills/ai-ready-db/scripts/aidb_ops.py#L36) · [绑定与历史解析](../../python/aidb_plugin/service.py) · [结果与计划契约](../../skills/ai-ready-db/references/interface-contract.md)

| 候选形态 | 可沿用的语义 | 改造及取舍 |
| --- | --- | --- |
| 扩展 YAML 和 Binding 为可切换目标 | `aidb_bind` 显式选源，只读属性与默认绑定可表达只读目标；单源使用路径直观。 | 现有 YAML 加载、绑定 ID、子进程命令和本地路径预检都需要分类型。远端绑定生效时，本地归档与 DPA 需要独立写入目的地或明确不可用，历史结果需保留原绑定和稳定云源标识。共享 YAML 可只存别名和非敏感策略。 [绑定](../../python/aidb_plugin/service.py) · [ASE 工厂](../../skills/ai-ready-db/scripts/aidb_ops.py#L36) |
| 独立 Cloud/Catalog Source，与本地 Binding 并存 | 本地绑定继续承载归档和 DPA；云目录有独立只读权限、状态和命名空间。 | 需要在查询及结果中引入源选择，为详情、导出和卡片解析源。可以采用每次选单源，也可由编排层组合结果；后者需要协商谓词、总数、排序与分页。 [查询与绑定处理](../../python/aidb_plugin/operations.py#L89) · [结果和权限契约](../../skills/ai-ready-db/references/interface-contract.md) · [目录查询][i4-query] |
| 统一 Workspace/Source 接口，支持只读目录和独立缓存 | 查询、详情、导出可共享源标识与能力描述；按需拉取后可离线读取查得的记录。 | 需设计类型化 capability，如检索、张量导出、已验证原件、写入，避免要求目录实现 ASE 写入方法。缓存需有身份、版本、过期/删除规则以及引用保留机制；本地权威库与缓存分别管理。适合确有多源和离线需求时评估。 [本地工作区][I4-A-Local] · [上游拉取][i4-sync] · [本地制品校验](../../python/aidb_plugin/exports.py) |

下表按已注册的 12 个工具逐项列出候选改动。当前调用及权限见 DSH 注册、Python 分派与 skill 契约。 [工具注册](../../src/index.ts#L35) · [分派](../../python/aidb_plugin/operations.py#L50) · [接口契约](../../skills/ai-ready-db/references/interface-contract.md)

| 工具 | 现行为与云端影响 |
| --- | --- |
| `aidb_bind` | 绑定本地 YAML。可扩为选择云目标或维持本地绑定另选云源。会话只保存公开源标识与能力。 [绑定](../../python/aidb_plugin/service.py) |
| `aidb_query` | 本地按结构与计算证据筛选后存快照。云端须声明可支持的谓词，无法保证条件时返回明确状态；多源时定义合并、排序、部分失败。 [查询](../../python/aidb_plugin/operations.py#L89) · [目录谓词][i4-query] |
| `aidb_result` | 分页重读已保存结果，按会话检查归属。可在快照记录云源、版本、获取时间及是否部分成功；服务端游标需要额外契约。 [快照分页](../../python/aidb_plugin/operations.py#L146) |
| `aidb_detail` | 从结果序号或 ID 定位记录，再按原绑定查询。云记录需凭源+ID 路由，约定快照版本与实时详情不一致时的表现。 [详情](../../python/aidb_plugin/operations.py#L146) |
| `aidb_export` | 重读记录并生成可核验制品，逐格式返回成功或失败；云支持按结构、张量、轨迹等实际能力开放。 [导出](../../python/aidb_plugin/exports.py) |
| `aidb_archive_vasp` | 在本地绑定归档工作区双文件，独立回读核验。若开放上云，可将已核验归档作为上传输入并单列回执。 [归档](../../python/aidb_plugin/archive.py) · [回读](../../python/aidb_plugin/archive_database.py) |
| `aidb_archive_batch` | 处理 1–100 个显式目录。上传若允许异步运行，沿用批次关联，每项独立记录远端状态。 [批次](../../python/aidb_plugin/batch_archive.py) |
| `aidb_archive_batch_receipt` | 分页持久本地回执，读中断进度和未确定项；云进度需有独立范围和权威远端写入证据。 [回执](../../python/aidb_plugin/batch_archive.py) |
| `aidb_archive_batch_retry` | 显式重试本地未成功项；云重试按云源和幂等键先查远端回执，再重试相应项目。 [重试](../../python/aidb_plugin/batch_archive.py) |
| `aidb_record_vasp_task` | 消费已成功上游任务的可信快照，锁定绑定和领域，附双文件来源。推送需要独立授权和目标映射。 [任务快照](../../python/aidb_plugin/task_archive.py) · [来源字段](../../python/aidb_plugin/archive.py#L60) |
| `aidb_prepare_finetune` | 依领域用本地双文件构造训练/验证集。新增云数据须通过同等的源文件或版本化训练制品验证。 [微调准备](../../python/aidb_plugin/finetune.py#L31) |
| `aidb_confirm_finetune` | 校验当前会话最新方案、绑定与产物哈希。若纳入云训练数据，方案必须固定可核验版本及制品摘要。 [微调确认](../../python/aidb_plugin/finetune.py#L197) |

- **DSH Remote 与 Web 3D。** `aidb/read` 沿用已授权 Typert session，卡片通过 Remote 请求结果、详情与制品。详情页给 `StructureViewer` 分别传入末帧与有证据的初始结构；组件按晶格、分数坐标和原子元素生成场景，资料不足时显示缺失提示或保留结构字段。接入云源可在结果与详情加来源和版本，维持会话/绑定校验；校验后的结构载荷可复用 3D，缺失初帧、应力等字段分别展示。云端制品可在物化后复用绑定、指纹和每页 64 KiB 的 `export_file` 交付。 [Typert Host][H-dsh-scope] · [Web 工具视图](../../src/client.tsx#L180) · [详情卡](../../src/detail.tsx#L17) · [3D 场景](../../src/structure-viewer.tsx#L59) · [制品交付][H-export]
- **OAW 授权组。** `read` 包括 bind、query、result、detail、export；`write` 加本地单项/批次归档、回执、重试、任务登记；`manage` 再加微调准备与确认，连线需确认。读取云目录可沿用 `read` 的查询操作并做源 ACL 校验；上云和训练制品导入需单独决定是否复用现有能力分组或增加明确授权。 [OAW 能力表](../../adapters/oaw/src/oaw_aidb/__init__.py#L148-L156) · [关系授权](../../adapters/oaw/src/oaw_aidb/__init__.py#L246-L270) · [OAW 节点作用域][H-oaw-platform]
- **OAW 状态组。** 卡片调用 `status` 显示绑定访问模式、记录数和 `read/archive/finetune` 就绪。当前只检查本地依赖、配置、库、检查点及输出目录；探针以 SQLite `mode=ro` 查库并校验 sidecar。数据库探测上限 3 秒，依赖探测每项 15 秒并按 30 秒时间桶缓存。扩展时可保留三组用户动作，并用来源状态补充云读取/拉取/上传权限及离线新鲜度，保留未知计数。权限已授予与运行环境就绪分别判断。 [readiness][H-oaw-readiness] · [探针][H-oaw-probes] · [卡片预览与 Workspace][H-oaw-frontend]

## 3. 维护与运行保障

### 3.1 配置、凭据和可观测性

- **配置分层。** 候选设计中，宿主维护云源的别名、协议、授予范围、断网策略和凭据引用。用户或模型的调用参数最多传已授权的源别名、业务筛选和记录标识。服务地址和 CA/客户端证书由管理员或受信 Pack 配置；密钥由服务端进程按凭据引用解析，私钥文件仅对运行账户可读。DSH 可扩展原有 profile 插入的完整 `id: aidb` 配置，OAW 可沿 Pack worker 配置注入凭据引用。OAW 平台提供节点范围的 `resolve_secret`，当前 AIDB runner 尚未接入。现有 `cordis.patch.yml` 只有插件注册，`AidbConfig`/OAW runtime 的本地配置选择是可借用的入口。绑定文件、对话、会话结果和制品清单只需存源 ID、版本和可公开的来源元数据。由 Issue #5 决定宿主是否共用凭据源、如何签发与轮换。 [DSH Patch](../../cordis.patch.yml#L1-L3) · [DSH Gateway 配置](../../src/gateway.ts#L12-L26) · [OAW runtime `resolve_runtime`](../../adapters/oaw/src/oaw_aidb/runner.py) · [OAW 密钥接口][H-oaw-secret] · [libpq 连接参数][pg-connect] · [libpq TLS 校验][pg-tls]
- **公开结果边界。** OAW `public_result` 按字段和文本模式处理文件路径，`_PATH_IN_TEXT` 是路径匹配器。DSH Remote 的 session 资源校验限制会话读取。DSH 子进程继承宿主环境，Gateway 成功时解析 stdout，故障路径能返回 stderr 尾部。OAW runner 清理 `AI_READY_DB_*`、`PYTHONPATH` 与 `PYTHONHOME` 并重设导入路径。路径脱敏不会处理 URL userinfo 或通用 Token。上游 `init-db` 的 `location` 可直接携带 `postgres.url`，CLI 会记录异常字符串。候选云能力应在离开后端前生成字段白名单响应和稳定错误码，例如 `auth_failed`、`timeout`、`schema_mismatch`；将完整 DSN、口令、认证头、证书私钥路径和远端对象签名链接挡在日志、stdout/stderr、readiness、快照及卡片数据之外。只有源别名、耗时、结果计数和关联 ID 进入宿主诊断。Node 或 Python 直接持有凭据时均适用，集中代理可减少接触数据库账户的宿主数量。 [OAW `_PATH_IN_TEXT` / `public_result`](../../adapters/oaw/src/oaw_aidb/readiness.py#L20-L109) · [DSH Remote](../../src/remote-host.ts) · [DSH Gateway](../../src/gateway.ts#L81-L129) · [OAW runner 环境][H-oaw-spawn] · [上游初始化][i4-init] · [CLI 错误输出][i4-cli-out]
- **就绪与运行态。** 现有 OAW readiness 预检本地配置、依赖、数据库和微调资源。若启用云源，候选做法是分别探测驱动/客户端可加载、鉴权与 TLS、最小读取权限、预期 schema 或 API 版本，再给云能力独立的状态与短期有效期。将连接失败、限流、配置缺失和版本不兼容区分为稳定状态，并在本地仍可用时继续报告本地能力状态。读探测可执行最小查询，写就绪可根据权限与协议能力声明判断，避免用真实写入做健康探测。缓存结果应携带来源、数据版本和取得时间，部分失败时标识缺失的数据源。 [OAW `inspect` 与探测](../../adapters/oaw/src/oaw_aidb/readiness.py#L151-L325) · [上游 canonical 状态][i4-counts] · [上游目录条件查询][i4-query]

### 3.2 连接生命周期与故障

| 运行形态 | 已有机制与接入条件 |
| --- | --- |
| 每次 `operate.py` 子进程 | DSH 和 OAW 均已有一次调用一次进程的边界。Renaissance 目录还会按函数调用创建 SQLAlchemy engine。保留短进程便于沿用超时和进程组回收；每次可能重付进程启动、TLS、鉴权和建连成本，无法靠进程内连接池实现跨调用复用。短进程依然能使用服务端连接池。 [DSH Gateway](../../src/gateway.ts#L57-L126) · [OAW runner `execute_operation`](../../adapters/oaw/src/oaw_aidb/runner.py) · [CLI 入口](../../scripts/operate.py#L10-L25) · [目录查询][i4-query] |
| 常驻桥接或池化服务 | 上游 AIDB 的 Unix socket 桥接证明可复用已启动的 Python 进程和导入结果。它串行接收请求并按 CLI 白名单分派，参考压测使用空的本地 ASE 库。现有实现未提供可直接复用的 PostgreSQL 池、跨租户网络鉴权或云端限流契约。候选池需要连接数与排队上限、失效连接剔除、每请求 scope、取消传播、凭据轮换和宿主停机回收；Node 持有池、另启 Python worker 或由外部服务持有池，分别把运行职责交给对应进程。 [AIDB 桥接服务][i4-bridge-srv] · [桥接客户端][i4-bridge-client] · [桥接验收][i4-bridge-test] · [DSH Gateway 生命周期](../../src/gateway.ts) |
| 断网与慢请求 | 现有 SIGTERM/SIGKILL 处理的是本机子进程。若请求已到数据库或外部服务，需单独约束连接、语句/请求和端到端 deadline，预留宿主取消与清理时间，并传递取消或请求 ID。SQL 可组合 `connect_timeout` 与会话级 `statement_timeout`；gRPC 需设置 deadline，HTTP/MCP 代理同样需要入口与下游超时。读操作允许有上限的重试及可标识的缓存降级。写请求响应丢失只能记录为结果未确认，查权威回执后再用同一幂等键重试。 [DSH 停机与批次回执](../../src/gateway.ts#L81-L139) · [OAW runner](../../adapters/oaw/src/oaw_aidb/runner.py) · [PostgreSQL 连接][pg-connect] · [PostgreSQL 语句超时][pg-runtime] · [gRPC deadline][grpc-deadlines] |

### 3.3 依赖、发行与 schema 演进

| 基线 | 影响 |
| --- | --- |
| DSH v0.1.3 | `package.json` 定义 DSH `0.2.3-alpha.2` peer、运行时文件、客户端产物和 lock。便携包面向 Linux/WSL x86-64 的 CPython 3.12 ABI；`package-tgz.py` 用固定文件与预构建客户端生成 tar、`PROVENANCE.json` 和 `PAYLOAD.sha256.json`，依赖由外部解释器安装。单独的 `scripts/package.py::package` 可从已有科学环境打包依赖，两种产物的依赖承载方式各有边界。 [package.json](../../package.json#L2-L44) · [便携打包](../../scripts/package-tgz.py#L13-L45) · [托管打包](../../scripts/package.py#L58-L109) · [发行说明](../../release/README.md#L3) |
| OAW Pack 0.1.3 | backend project 声明 Pack 版本 `0.1.3`、宿主 Python `>=3.11` 与 Pydantic；manifest schema 3 声明 Pack API `1.27`、`host-adapter`、前端 `pack-build`、科学 worker Python `>=3.12,<3.13`，按需管理环境并按 imports 验证。stage 将当前 adapter、共享 Python/skill/`operate.py` 和当前仓库 full lock 拷入，再从固定上游 checkout 取源码，或从经调用方校验的 tgz 复制 runtime 和 provenance。`_copy_runtime_from_tgz` 自身只选择成员，未比对发行资产摘要。OAW 日常科学环境以 `requirements-base.txt` 声明 base 依赖；完整 lock 随包提供给 DPA 依赖配置。只修改 full lock 无法保证 Pack 基础云驱动就绪，反之亦然。 [Pack backend](../../adapters/oaw/pyproject.toml#L1-L9) · [Pack manifest](../../adapters/oaw/oaw.pack.toml#L1-L54) · [OAW Pack 平台语义][H-oaw-pack-platform] · [stage](../../adapters/oaw/scripts/stage-oaw-pack.py#L25-L112) · [base 依赖](../../adapters/oaw/requirements-base.txt#L1-L9) |
| 现有依赖与离线复核 | full lock 含 `SQLAlchemy==2.1.9`、`requests==2.34.2`，base 含 `SQLAlchemy>=2.0`；两者均未声明 `psycopg`、`psycopg2`、`fastmcp` 或 `grpcio`。复核 SHA-256 为 `c2b394179e68b833ed711d4c245c955b26ba307f3958b3dc1bc2b79dcea6c8a9` 的官方 tgz，共 127 个成员，有目录查询和 MCP 源码，wheel、`site-packages` 与 canonical SQL 均为 0。用该 tgz 在临时目录 stage 成功，产物同样无 wheel 和 canonical SQL。本机 OAW 安装的 Pack 0.1.3 搭配 `aidb-daily/science/bin/python`（3.12.16）可导入目录模块和 `LocalASEWorkspace`，有 ASE 3.30.0、SQLAlchemy 2.1.9、Requests 2.34.2，未发现上述四种依赖和 `httpx`。离线构造 `postgresql+psycopg://` engine 即报缺少 `psycopg`，尚未发出连接。HTTP 可用标准库，或在两个发行路径都声明选定第三方客户端。SQL 需明确 driver 方言、锁版本和 Linux/cp312 安装检查。 [full lock](../../release/requirements-science.lock) · [base 依赖](../../adapters/oaw/requirements-base.txt) · [已校验发行资产][release] · [本机定位](cloud-database-landscape.md#L51) · [上游依赖][i4-deps] |
| 上游代码与 schema | `aidb_source` 通过 `git archive` 取 `a4876461835d127a29a7e5dd712d28402cc91164` 的 `ai_ready_db/`、`pyproject.toml` 和 `README.md`，再以精确匹配给 normalization 补上 `has_hubbard_u` 参数；顶层 `sql/` 未纳入。以包内 `portable_runtime.aidb_revision` 为部署基线。仓库指纹清单的历史 `aidb_commit` 另有用途，Issue #3 记录了该旧提交的可解析性。候选维护方式是由服务侧负责迁移，插件/Pack 记支持的 schema 或 API 版本与字段 capability，并分别回归目录和 canonical 的查询、空值/单位、冲突及旧工作区兼容。若直连数据库，客户端对 DDL 变更更敏感；经版本化视图或 API 可把一部分适配留在服务侧。 [源码打包与补丁](../../scripts/package.py#L15-L54) · [源码指纹](../source-fingerprints.json) · [Issue #3 取证范围](cloud-database-landscape.md) · [canonical DDL][i4-sql] |

## 4. 云端与本地数据库联动

### 4.1 查询、结果与缓存

- **数据库与 sidecar。** 绑定配置要求 `ase_sqlite.path`、`ase_sqlite.json_sidecar_path` 两个明确位置，相对路径以 YAML 文件为基准；读库要求两文件存在，写预检允许两文件均为新文件。ASE SQLite 存结构、标签和行元数据；额外记录字段由 JSON sidecar 按 `sidecar_id` 合并为 `MaterialRecord`。上游先写 sidecar，再在 SQLite 中替换同 `record_id` 行。这两个文件不共享原子事务；当前操作用 sidecar 相邻的 `.aidb_ops.lock` 协调本插件读写。旧行读取时只按已记录的证据恢复单位和符号，Hubbard U 可为未知。 [配置和数据库锁](../../skills/ai-ready-db/scripts/aidb_ops.py#L36) · [上游工作区固定提交][I4-A-Local] · [跨文件一致性契约](../../skills/ai-ready-db/references/interface-contract.md#L15)
- **查询和分页。** `record_id` 直接取单条，其余在本地库读取各命名空间记录，应用约化化学式、元素全包含、领域精确匹配、已知 U 等条件；标签和原型合并求交集。Python 校验完整 JSONL、报告、行数、记录 ID 及产物路径，再按有证据的起始/末帧空间群与恒定设定温度后过滤，按成对运行指纹+帧号去重（历史回退可用 XML 摘要+已记录帧号），最后执行 `limit`。数据库全量匹配与本地快照分页是两个阶段；后端只返回一页时，现有全局去重和匹配总数不能直接沿用。 [本地过滤及查询](../../skills/ai-ready-db/scripts/aidb_ops.py#L129) · [完整性核对与后过滤](../../python/aidb_plugin/service.py#L176) · [结果生成](../../python/aidb_plugin/service.py#L91)
- **持久身份与读取。** 工作区 `.aidb-sessions/<SHA256(session_id)>` 下以原子文件替换存绑定和结果；单次绑定 UUID、本地 YAML SHA-256、宿主 Session 和工作区共同界定访问。缺省绑定只读，归档要求显式选择；重绑或改变原 YAML 会令旧引用失效。模型查询预览至多 20 行和 32 KiB，结果页最多 50 行及 2 MiB；详情先按 ID 新读并生成完整快照，Remote `content` 每页至多 65,536 字符，逐页复核绑定/归属。DSH `aidb/read` 按已授权的宿主 Session 资源解析工作区，父会话字段用于归属。Remote 允许 `result`、`detail`、`content`、`export`、`export_receipt`、`export_file`、`archive_receipt`、`archive_batch_receipt`，其中详情及导出会生成本地制品。候选的远端缓存若沿用这一交付机制，可在详情和内容之间保留新读与历史快照的区别，并为缓存另记远端版本及新鲜度。 [会话与结果归属](../../python/aidb_plugin/service.py#L22) · [分页和选中记录](../../python/aidb_plugin/operations.py#L146) · [宿主 Remote](../../src/remote-host.ts) · [Remote 方法白名单](../../src/remote.ts#L18) · [结果/权限契约](../../skills/ai-ready-db/references/interface-contract.md#L11)

| 候选模式 | 适用场景与前提 |
| --- | --- |
| 显式切换主/辅源，或有条件的回退 | 云端覆盖外部构型，本地覆盖用户计算历史。显式切换有利于用户辨别查询范围；回退需约定哪些错误/零命中触发，并在结果标注实际来源与条件覆盖。云端不支持的谓词应得到明确反馈，避免把目录少量返回误当成本地查询的等价结果。 [本地过滤](../../skills/ai-ready-db/scripts/aidb_ops.py) · [目录谓词][i4-query] |
| 联合检索 | 适合需要跨库比较且源间能约定谓词、稳定排序、分页和总数的场景。可按来源分组，或在有限候选集内归并；全局 Top-K 和总数要求两个源能交付足够的有序结果，并定义查重和快照一致性。慢源失败时，将结果显式标为部分可用。 [本地结果处理](../../python/aidb_plugin/operations.py#L89) · [目录分页限制][i4-query] |
| 云端只读目录 + 按需拉取 | 适合先查目录再选中复用或离线重读。上游 `pull_cloud_records_to_local` 要求输入 `MaterialRecord`，保留 `cloud_record_id`，写入 `cloud_retrieved` 与 `retrieved_from_cloud`，按 U 标记选本地表。上游本地工作区对同 `record_id` 替换 SQLite 行并先写 sidecar；直接接入当前绑定可能覆盖本地记录。候选做法是单独缓存库或独立命名空间，按云服务、库/表、上游 ID 和版本保存映射；缓存过期、撤回、清理与结果/导出引用的保留期限需一起定义。 [上游拉取][i4-sync] · [ASE 写入][i4-local-write] · [本地历史结果](../../python/aidb_plugin/service.py) |

### 4.2 归档、上云及冲突

- **科学验证。** 归档指定工作区内目录，接受 `vasprun.xml`/`OUTCAR`（可压缩）。读取时校验 XML 闭合、OUTCAR 正常结束统计、相同开始时间及版本，按同一末帧核对原子顺序、晶格、周期位置、总能和每原子力，有应力时也做独立核对。电荷固定 NSCF 无自洽应力标签；弛豫需终步离子收敛，MD 的两份帧计数必须与实际 `NSW` 一致。保存末个有电子标签的 `calculation` 帧；对于 MD，来源为该帧最后电子步的 `e_0_energy`，其他支持类型使用 pymatgen `final_energy` 并在记录标记 `e_0_energy`。总能为 eV/cell，力为 eV/Å；VASP 输入应力以压为正 kbar，归档取反后由归一化写为以拉伸为正的 eV/Å³，维里为 `−V × σ_tensile`，单位 eV。泛函、U、输入参数与收敛证据应随记录传递。 [双文件核验及能量](../../python/aidb_plugin/vasp_archive.py#L171) · [计算阶段及收敛](../../python/aidb_plugin/vasp_archive.py#L271) · [标签与来源字段](../../python/aidb_plugin/vasp_archive.py#L370) · [上游应力归一化][I4-A-Norm]
- **来源身份。** 手动 `source_id = vasp:<SHA256(xml_decoded_sha256 + ":" + outcar_decoded_sha256)>:<frame_index>`，保留两份解码内容的 SHA-256、原始文件字节 SHA-256、二者交叉核验结果与末帧编号。解码摘要用来识别文件副本或重新压缩，原始摘要用来核验被引用的原件。上游任务身份为 `provider:task_id`，首次已接收快照锁定绑定，首次非空领域锁定领域，成功时还保存 `source_ref`、`domain`、`binding_id`、两份源文件的路径及原始 SHA-256；同一运行的手动和任务归档可以共存，在查询阶段按帧去重。归档持久化的是解析数据与指纹；普通手动入口无任务路径和领域，DPA 使用原路径，不应将任意手动记录或目录数据行当作可用训练源。 [手动帧指纹](../../python/aidb_plugin/vasp_archive.py#L370) · [任务元数据注入](../../python/aidb_plugin/archive.py#L60) · [任务绑定锁](../../python/aidb_plugin/task_archive.py#L10) · [手动/任务兼容测试](../../tests/test_task_archive.py#L183)
- **写入与回读。** 写子进程先产生 `intended-record.json` 和待核实写入证据，再在库锁内查重并写入 `local_calculation / local_only`。已知无 U 的 PBE 进入内部 `bulk_base_pbe`，其余进入 `fine_tune_working`。历史候选只有 XML 摘要或缺帧号时无法完全认定，可能返回 `source_unverified`。成功或已存在均须经独立按 ID 读取，比较结构、参数、能量/应力/力/维里、来源及相关证据后才标 `readback_verified`。超时或半写入有 `write_unverified`、`readback_failed`、`readback_mismatch` 等状态。批次持久化原目录和逐次尝试，能用已完成的单项回执恢复；显式重试保留已核实项，若原已核实来源指纹变化则报告冲突。这些状态可作为本地联动参考，仍需要远端自有幂等键、确认语义和回执。 [库写入和历史记录判断](../../python/aidb_plugin/archive_database.py#L8) · [路由](../../skills/ai-ready-db/scripts/aidb_ops.py#L129) · [归档回读与回执](../../python/aidb_plugin/archive.py#L100) · [批次与恢复](../../python/aidb_plugin/batch_archive.py#L174) · [失败恢复覆盖](../../tests/test_batch_archive.py#L61)

- **云端上传边界。** 上游 `upload-new-records-to-cloud` 只评估候选，上传策略校验结构与来源；`source_provenance` 对 `retrieved_from_cloud` 和 cloud 来源拒绝作为新增本地 DFT 回流。`sync_local_record_to_cloud` 返回待确认且 `synced=False`。Reforging 写入将清洗记录放在一个事务中逐条执行 `ON CONFLICT (structure_hash) DO NOTHING`，返回插入和重复计数，签名中的 `batch_size` 未用于分批。canonical 有分路和批次实现。插件接入任一路径都需授权目标、写入和回执契约。 [上传入口][i4-upload-cli] · [上传策略][i4-upload-policy] · [来源校验][i4-provenance] · [同步函数][i4-sync] · [目录写入][i4-writer] · [canonical 分路写入][i4-route]
- **写入策略候选。** 可保持云目录只读，或由用户选择已 `readback_verified` 的本地记录显式推送，或在完成本地归档后登记可持久重试的上传任务。后两种需在请求中保留双文件指纹、帧号、科学标签和 provenance，并由远端提供幂等键、批次/单项回执、目标版本及冲突原因。将本地归档成功与云端接受分别记录。超时后标为写入未确认，通过远端回执查实再决定重试；异步任务还需确保本地已提交、上传任务漏登记时可重建，且遵守撤销和数据上传授权。 [本地单项证据](../../python/aidb_plugin/archive.py#L100) · [本地批次及恢复](../../python/aidb_plugin/batch_archive.py#L174) · [目录冲突语义][i4-writer]
- **身份和冲突。** 本地 `source_id` 表示成对文件的运行帧或任务身份；`record_id` 哈希包含数据源、来源 ID、结构摘要、12 位小数舍入能量、泛函、布尔 U 与计算类型。目录数字 `id` 是表内标识，唯一 `structure_hash` 会使同结构的不同计算竞争同一位置；canonical UUID 是内部连接键，文本 `record_id` 在各表范围内唯一。候选映射应保存 `(local binding_id, record_id, source_id)` 和 `(cloud source, namespace, remote_id, revision)`，并独立保存计算证据指纹。幂等确认要比较来源与科学结果，同结构而计算参数、能量定义或原件指纹不同应保存为独立计算、被目标拒绝或进入人工处理，具体取决于目标模型。直接将 `structure_hash` 用作上传幂等键会沿用目录的结构级冲突规则。 [上游哈希][i4-hash] · [目录写入][i4-writer] · [canonical DDL][i4-sql] · [插件帧指纹](../../python/aidb_plugin/vasp_archive.py#L370)

### 4.3 导出与 DPA 微调

- **按记录导出。** `aidb_export` 用绑定内 ID 新查记录，按格式产生成功与失败项；请求 `extxyz` 时也尝试 POSCAR 和 HTML。EXTXYZ 需要可用的末帧结构、有限的每胞能量及对齐的逐原子力，并要求明确的能量定义；标签明确给出的单位要与约定相符。输出保留实际能量定义；应力需已核实帧号、单位与符号，维里若存在还须满足 `−V × σ_tensile`。`temperature` 依赖有证据的 MD 温度序列。交付回执记录会话、记录、绑定和文件 SHA-256；下载逐页核对这些引用并核验字节。远端制品若不可用可按格式部分成功；结构或势能标签齐全也只证明对应的导出门槛。 [导出标签及张量验证](../../python/aidb_plugin/exports.py#L28) · [格式处理](../../python/aidb_plugin/exports.py#L200) · [交付回执与字节读取](../../python/aidb_plugin/export_delivery.py#L24)
- **DPA 数据集。** 准备按固定领域查询，默认 PBE 且已核实无 U，可用受支持过滤覆盖默认；读两份已归档源文件并逐一校验原始 SHA-256，跳过缺失、变更、重复来源或无合格帧的行。dpdata 依据 XML 提取通过逐帧电子步数、有限张量及正体积检查的数据，按化学式分组，至少两帧，保留末尾约 20% 的帧作为验证集且至少一帧，按检查点的 `type_map` 核对元素索引。这一输出明确使用 `e_fr_energy`、力 eV/Å 和维里 `+σ_VASP × V = −σ_tensile × V`（eV），与归档的 `e_0_energy` 分别标记。不可变清单锁定源文件摘要、导出帧索引、配置、检查点及全部产物；确认仅接受同会话和绑定最新计划，验证清单和制品的 SHA-256 及文件集合后原子更新确认状态。把云端末帧拉入查询缓存能支持部分展示或导出；要接入 DPA，须提供可核验、可重新访问的双文件，或另行定义版本化、科学约定完整且可验证的训练制品接口。 [源文件及抽帧](../../python/aidb_plugin/finetune.py#L31) · [分组、标签与产物](../../python/aidb_plugin/finetune.py#L120) · [最新方案确认](../../python/aidb_plugin/finetune.py#L197)

- **云端数值的准入。** Reforging 顶层 `energy` 缺少定义字段，能量、力在该层透传，应力只补缺失的默认单位；canonical DDL 可承载张量，已核实的详情读方法仍需要扩展投影。只有结构的记录可按验证后的晶格、坐标和元素生成结构展示/制品。带科学标签的导出需验证来源、帧、能量种类和 eV/cell、与原子顺序对齐的力、应力单位与符号及维里约定。目录未知能量定义应保持未知，`e_0_energy` 与 `e_fr_energy` 都按其实际定义使用。对于 DPA，候选一是提供有授权、摘要和不可变版本的双文件下载，落入工作区后走现有核验；候选二是新增独立的训练制品接口，明确张量约定、帧筛选和来源清单，并扩展准备和确认逻辑。 [Reforging 字段][i4-writer] · [Reforging 规范化][i4-rnorm] · [canonical 详情][i4-clean-read] · [应力转换][i4-stress] · [本地导出](../../python/aidb_plugin/exports.py#L28) · [本地 DPA](../../python/aidb_plugin/finetune.py)

**本地验证。** 使用本机 OAW 0.1.3 的科学 Python 和包内固定修补的 AIDB 运行时，在测试临时目录建立 SQLite/sidecar。3 项定向查询测试和 8 项导出测试均通过，覆盖会话结果归属、布尔未知、绑定配置改变、格式部分失败及下载完整性；VASP 归档和 DPA 段落依据所链接的源码与测试定义。 [查询测试](../../tests/test_query.py#L109) · [导出测试](../../tests/test_exports.py)

## 5. 待 Issue #5（grilling）拍板的决策项

| 决策 | 候选选项 | 主要权衡与依赖前提 |
| --- | --- | --- |
| **D1. 云端目标模型与契约** | Reforging 目录、canonical 分路、版本化只读视图/仓储。 | 目录接口窄且结构级去重；canonical 保留多计算语义但需要扩充检索与投影；视图/仓储须由数据方维护。先确认实际部署、表权限、命名空间和真实数据样本。 [目录 DDL][i4-writer] · [canonical DDL][i4-sql] · [仓储读取][i4-clean-read] |
| **D2. 传输与进程边界** | 共用 Python 直连 SQL、共用 Python HTTP/gRPC/MCP 客户端、DSH Node 代理并为 OAW 接入同一服务；短进程或池化。 | 短进程复用现有回收，池化减少重复建连并增加服务运维。直连面向 DB 凭据与 DDL，代理集中鉴权且要求有服务。依赖 D1、网络可达性、负载和双宿主验收。 [DSH Gateway][H-dsh-spawn] · [OAW runner][H-oaw-spawn] · [上游桥接][i4-bridge-srv] |
| **D3. 承载与旧会话兼容** | 云 YAML/Binding、独立 Cloud Source、带能力的统一 Workspace/Source。 | 切换简单性、双目标归属和扩展成本取舍；需固定旧 `binding_id`、结果及回执的校验行为，界定共享工作区内的源与缓存权限。 [会话服务][H-session] · [OAW 节点作用域][H-oaw-platform] |
| **D4. 凭据和运行责任** | 每宿主管凭据引用、托管代理代持 DB 账户；角色可按源、节点或租户授权。 | 确定密钥托管与轮换、TLS/CA、ACL、日志与公开字段、断网/限流策略及超时。依赖 D2 和可用的宿主/服务密钥接口，需验证错误结果不泄漏。 [OAW 密钥接口][H-oaw-secret] · [公开结果][H-oaw-redaction] · [TLS][pg-tls] |
| **D5. 查询范围与缓存** | 显式切源、主辅回退、联合检索、只读目录按需缓存。 | 确定支持的谓词、排序、部分结果、快照与线上详情一致性、缓存新鲜度及保留期。全局分页依赖稳定身份和后端分页，缓存依赖可复核的 `MaterialRecord` 映射。 [目录查询][i4-query] · [上游拉取][i4-sync] · [会话结果][H-session] |
| **D6. 上传权限、归档时机和回执** | 只读、显式推送、持久任务异步上云。 | 决定数据上传授权、权威写入端、幂等键、冲突与终态、丢失应答后的确认、来源拒绝和本地重试。依赖 D1/D4，且要有真实远端批次回执与查询。 [上游上传入口][i4-upload-cli] · [来源校验][i4-provenance] · [本地批次回执](../../python/aidb_plugin/batch_archive.py) |
| **D7. 身份与科学兼容** | 保留所有计算、结构级去重、只接受满足数据方验证规则的计算；在映射中区分本地/远端版本。 | 同构型可能有不同泛函、U、能量标签和运行帧。依赖 D1 的唯一键、规范化规则、现有历史映射与真实样本。 [哈希][i4-hash] · [目录唯一键][i4-writer] · [canonical 唯一键][i4-sql] |
| **D8. 导出与 DPA 准入** | 仅展示/结构导出、开放已标注张量导出、提供可验证双文件、提供不可变训练制品。 | 明确能量种类、应力和维里、原件访问与摘要、训练帧、数据授权以及准备/确认是否扩展。依赖 D1/D5/D7 的映射和样本，以及可核验的交付协议。 [本地导出](../../python/aidb_plugin/exports.py) · [微调](../../python/aidb_plugin/finetune.py) · [Reforging 字段][i4-writer] |
| **D9. 发行与升级** | 两宿主都配云依赖、按使用安装云功能依赖、代理侧集中驱动。 | 确定 DSH full lock、OAW base 环境和 Pack capability 验证的变更；确定 AIDB 钉住提交及补丁维护者、服务 schema 迁移和兼容范围。验收需要两宿主安装、断网与恢复、权限边界及 schema 升级样例。 [DSH 打包](../../scripts/package-tgz.py) · [OAW manifest][H-oaw-manifest] · [源码钉住][H-aidb-pin] |

[Issue #2]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/2
[Issue #3]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/3
[Issue #4]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/4
[Issue #5]: https://github.com/Shik-Utau/aidb-dsh-plugin/issues/5
[release-tag]: https://github.com/Shik-Utau/aidb-dsh-plugin/tree/b83b9466e8c2bad598af6c8fac067c2abb021df7
[release]: https://github.com/Shik-Utau/aidb-dsh-plugin/releases/tag/v0.1.3
[pg-connect]: https://www.postgresql.org/docs/18/libpq-connect.html#LIBPQ-PARAMKEYWORDS
[pg-tls]: https://www.postgresql.org/docs/18/libpq-ssl.html#LIBPQ-SSL-CERTIFICATES
[pg-runtime]: https://www.postgresql.org/docs/18/runtime-config-client.html#GUC-STATEMENT-TIMEOUT
[grpc-deadlines]: https://grpc.io/docs/guides/deadlines/
[mcp-transport]: https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
[H-operate]: ../../scripts/operate.py#L10-L22
[H-dsh-config]: ../../src/index.ts#L14-L24
[H-dsh-tools]: ../../src/index.ts#L19-L75
[H-dsh-doc]: ../../README.md#L67-L94
[H-dsh-scope]: ../../src/remote-host.ts#L13-L46
[H-dsh-contract]: ../../src/remote.ts#L17-L26
[H-dsh-typert]: https://github.com/deepseek-ai/deepseek-harness/blob/4b399c39a6d1479cd84ca591b4d7c88e24d38a96/docs/subsystems/typert.md#L287-L343
[H-dsh-remote-test]: ../../tests/remote-smoke.ts#L43-L105
[H-dsh-spawn]: ../../src/gateway.ts#L57-L105
[H-dsh-close]: ../../src/gateway.ts#L100-L142
[H-session]: ../../python/aidb_plugin/service.py#L39-L175
[H-operations]: ../../python/aidb_plugin/operations.py#L95-L203
[H-preflight]: ../../python/aidb_plugin/operations.py#L26-L72
[H-query-adapter]: ../../python/aidb_plugin/service.py#L176-L228
[H-export]: ../../python/aidb_plugin/export_delivery.py#L17-L129
[H-aidb-pin]: ../../scripts/package.py#L14-L55
[H-oaw-register]: ../../adapters/oaw/src/oaw_aidb/__init__.py#L195-L272
[H-oaw-lifecycle]: ../../adapters/oaw/src/oaw_aidb/lifecycle.py#L17-L121
[H-oaw-config]: ../../adapters/oaw/src/oaw_aidb/runner.py#L67-L162
[H-oaw-spawn]: ../../adapters/oaw/src/oaw_aidb/runner.py#L245-L285
[H-oaw-cancel]: ../../adapters/oaw/src/oaw_aidb/runner.py#L265-L327
[H-oaw-readiness]: ../../adapters/oaw/src/oaw_aidb/readiness.py#L127-L263
[H-oaw-probes]: ../../adapters/oaw/src/oaw_aidb/readiness.py#L265-L324
[H-oaw-redaction]: ../../adapters/oaw/src/oaw_aidb/readiness.py#L61-L108
[H-oaw-frontend]: ../../adapters/oaw/frontend/index.tsx#L11-L167
[H-oaw-manifest]: ../../adapters/oaw/oaw.pack.toml#L1-L54
[H-oaw-platform]: https://github.com/AI4MS/oaw-poc/blob/be09376c34a538cb0ddd9fc9b46d86e7bf80f09d/backend/node_resources.py#L24-L103
[H-oaw-secret]: https://github.com/AI4MS/oaw-poc/blob/be09376c34a538cb0ddd9fc9b46d86e7bf80f09d/backend/security/resource_credentials.py#L7-L28
[H-oaw-pack-platform]: https://github.com/AI4MS/oaw-poc/blob/be09376c34a538cb0ddd9fc9b46d86e7bf80f09d/docs/reference/pack-manifest.md#L266-L309
[H-oaw-bind]: ../../adapters/oaw/src/oaw_aidb/schemas.py#L13-L20
[H-sqlite-config]: ../../skills/ai-ready-db/scripts/aidb_ops.py#L36-L56
[i4-aidb]: https://github.com/Zikkying/Ai-ready_Database/commit/a4876461835d127a29a7e5dd712d28402cc91164
[i4-mat]: https://github.com/AI4MS/MatCreator/commit/46737212860c53ca739c28ee02ac8db2a2fab7fc
[i4-mat-deploy]: https://github.com/AI4MS/MatCreator/blob/436eec78f4f51b2619197d7f4732b38f274eab33/docs/deployment/server.md#L1-L20
[i4-query]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/cloud/cloud_query.py#L8-L42
[i4-writer]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Reforging/postgres_writer.py#L10-L88
[i4-sql]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/sql/001_create_ai_ready_materials_schema.sql#L3-L270
[i4-clean-read]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/database/repositories.py#L168-L183
[i4-u-read]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/database/repositories.py#L248-L264
[i4-route]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/database/repositories.py#L383-L415
[i4-counts]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/database/factory.py#L65-L88
[i4-init]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/cli.py#L46-L52
[i4-cli-out]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/cli.py#L440-L449
[i4-entries]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/skills/entrypoints.py#L36-L48
[i4-profile]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/fine_tune_planer/target_profile.py#L8-L18
[i4-sync]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/cloud/cloud_sync.py#L9-L41
[i4-mcp]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/mcp_server.py#L147-L167
[i4-hash]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/hashing.py#L8-L49
[i4-rnorm]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Reforging/normalize.py#L6-L27
[i4-stress]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/stress.py#L29-L55
[i4-local-write]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/local/local_workspace.py#L35-L54
[i4-upload-cli]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/cli.py#L287-L310
[i4-upload-policy]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/cloud/cloud_upload_policy.py#L13-L36
[i4-provenance]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/provenance.py#L6-L13
[i4-bridge-srv]: https://github.com/Zikkying/Ai-ready_Database/blob/87148777fc9995a6d2e3bd85571ee8e20ff53181/skills/ai-ready-db/scripts/aidb_server.py#L139-L207
[i4-bridge-client]: https://github.com/Zikkying/Ai-ready_Database/blob/87148777fc9995a6d2e3bd85571ee8e20ff53181/skills/ai-ready-db/scripts/aidb_client.py#L212-L249
[i4-bridge-test]: https://github.com/Zikkying/Ai-ready_Database/blob/87148777fc9995a6d2e3bd85571ee8e20ff53181/docs/test-results/aidb-skill-acceptance-20261003.md#L3-L23
[i4-mat-api]: https://github.com/AI4MS/MatCreator/blob/46737212860c53ca739c28ee02ac8db2a2fab7fc/web/aidb_api.py#L21-L41
[i4-mat-export]: https://github.com/AI4MS/MatCreator/blob/46737212860c53ca739c28ee02ac8db2a2fab7fc/web/aidb_api.py#L115-L134
[i4-mat-query]: https://github.com/AI4MS/MatCreator/blob/46737212860c53ca739c28ee02ac8db2a2fab7fc/src/matcreator/aidb/service.py#L198-L238
[i4-deps]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/pyproject.toml#L6-L38
[I4-A-Local]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/ai_ready_db_Renaissance/local/local_workspace.py#L20-L95
[I4-A-Norm]: https://github.com/Zikkying/Ai-ready_Database/blob/a4876461835d127a29a7e5dd712d28402cc91164/ai_ready_db/core/normalization.py#L137-L183
