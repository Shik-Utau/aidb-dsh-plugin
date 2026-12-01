---
name: ai-ready-db
description: 查询已有材料计算记录，按记录ID、化学式、元素、泛函、研究领域、来源及力/应力标签定位候选记录。用于独立AIDB插件的数据库绑定、查询、新鲜详情、上游VASP任务自动归档、明确请求的已有VASP结果单项/批量保存、原目录重试和导出下载；匹配记录的科学适用性仍需核验。
---

# AIDB 主动数据库操作

使用当前宿主注册的 AIDB 工具。加载 skill 只读取指引和资源，不执行脚本。
工作区和会话身份由宿主提供，工具参数中不填写 session_id、workspace 或身份字段。

1. 用户明确指定库时，用其配置路径调用 `aidb_bind({"config_path":"/absolute/config.yaml"})`。用户只说「查 NaCl」时，直接调用 `aidb_query({"conditions":{"formula":"NaCl"}})`，由工具选择宿主的默认库。查询回执要求选库时，再请用户提供配置路径。环境有缺项时按回执处理。
2. 合并用户已有定位条件，调用 `aidb_query({"conditions":{...}})`。至少一个有效条件即可，支持 `domain`、`formulas`、`tags`、`prototypes`、`allow_dft_u` 与 `limit`（在 `domain` 等筛选后再截断）。禁止传入或暴露 `logical_namespace`。缺少必要条件时澄清。没有指定的条件省略或设 null，不默认 PBE、无 U 或弛豫。
3. 仅 `status=complete` 表示完整查询。展示 matched_count、duplicates、coverage 和真实记录 ID；outcome=zero_hits 才可报告零命中。unsupported、needs_clarification、timeout、failed、incomplete 分别说明，不能当零命中。
4. 工具只返回有界预览；完整记录保存在会话快照中。用 `aidb_result({"result_id":"<返回的32位引用>","offset":0,"limit":20})` 逐页读取，跟随 next_offset，避免把全库灌入上下文。切库或配置变化后重新绑定并查询。

示例：`aidb_query({"conditions":{"elements":["Fe","O"],"has_stress":true}})`。
筛选定义见 [接口与科学含义](references/interface-contract.md)。结果是候选记录；标签存在不表示收敛、末帧对齐或训练适用性已核实。字段缺失写“未知／未保存”。

## 按 ID 查看详情

用户明确 ID 时调用 `aidb_detail({"record_id":"<ID>"})`。从当前结果选记录时调用 `aidb_detail({"result_id":"<查询引用>","index":1})`，index 从 1 开始，按该完整结果的顺序计数；也可用 result_id 与 record_id。ID 和序号同时给出时必须一致。含混的“那个”“第二个”没有明确当前结果时先澄清，不猜另一轮查询。

详情操作按 ID 从当前绑定库重新唯一读取。列表与历史完整字段只用于选记录和回看，不能声称其是当前读回；旧引用、切库、配置变化、查无记录或不完整回执按原状态报告，不用先前快照兜底。客户端可打开、关闭、重开和刷新；每次打开详情重新读取，重开会话从持久引用恢复同次历史结果。

工具 facts 是有界事实摘要：数组被省略或标注 truncated，完整数据仍在授权客户端的完整字段中；未列出字段不等于缺失。null 为未知或未保存，not_provided 为本次记录未提供且未检查原始输出，not_applicable 为不适用，not_assessed/unverified 为尚未核实，false 仍为明确否定，不改写成未知。标签存在不表示已核实训练适用性。能量采用 eV/cell，力为 eV/Å；应力和维里沿用记录中的单位、符号与证据，不补零、不自行换约定。初始与末帧结构角色分别保留。

读取与看详情不发起归档、计算、云端上传或导出。主动保存与导出使用各自公开操作，不以独立 XML insert 代替配对归档。

## 上游 VASP 任务自动归档

对于外部/上游工作流同步的 VASP 计算任务，使用单一幂等入口 `aidb_record_vasp_task({"task_snapshot": {...}})`：

- **输入字段**：`source`（`{provider, task_id}`，均不可含 `:`）、可选 `domain`、`status`（`pending` / `running` / `succeeded` / `failed` / `cancelled` / `unknown`）、可选 `result_dir`（位于当前工作区内）。`session_id`、工作区与 `binding_id` 由宿主注入，禁止在参数中伪造。
- **领域与绑定锁定**：同一任务的首次快照锁定当前 `binding_id`。非成功快照可省略 `domain`，首次提供的非空 `domain` 随即锁定；`succeeded` 归档前必须已有锁定领域或在本次提供非空领域，否则返回 `needs_clarification`，补齐后可重试。后续快照若更改已锁定的 `domain` 或切库导致绑定不一致，一律拒绝并返回 `metadata_conflict` 或 `stale_binding`。
- **状态与冲突处理**：`pending`/`running`/`failed`/`cancelled`/`unknown` 均不写入 ASE 库并安全返回 `{archived: false, reason: status}`；仅 `succeeded` 且 `result_dir` 内成对 `vasprun.xml` 与 `OUTCAR` 校验合格后才写入并独立回读（`readback_verified: true`）。文件暂缺或未收敛会保持未归档并返回对应原因；完全一致的重复成功通知幂等返回 `existing`，同任务双文件 `sha256` 变化时返回 `source_conflict` 并保留原记录。自动归档采用 `<provider>:<task_id>` 身份，与手动 `aidb_archive_vasp` 互不冲突；`logical_namespace` 对外部完全隐藏，首版 PBE 无 U 样本统一归口至可被 `aidb_query` 与微调筛选查回的同一集合。

## 主动保存已有 VASP 结果

归档前用 `aidb_bind` 明确选择写入的库，这也适用于批量归档。用户明确要求保存时，用其指定的当前工作区已有结果目录调用 `aidb_archive_vasp({"directory":"results/completed-run"})`；一次传一个目录。目录含唯一的 vasprun.xml（或 .gz）与 OUTCAR（或 .gz），不得以 XML 单文件 insert 代替。缺少目录时澄清，不自动查找托管作业，不发起计算、远程调度或云端上传。

工具核对版本、运行开始时间、原子顺序、末帧结构与标签、完成和收敛证据、读取前后文件指纹，再加锁查重和写入，按 ID 独立读回并逐项核验。保留末帧、来源身份及原有能量、力、应力和维里约定；相同标签不代表同一运行，来源歧义需要检查原记录。原始计算文件保持原样。

仅当 status 为 saved 或 existing 且 readback_verified 为 true 时，报告“新增且核验完成”或“已有且核验完成”，展示实际 record_id、source_id 和 result 引用。客户端按持久 receipt_id 恢复回执，并从该 result 打开新鲜详情。source_unverified、write_unverified、readback_failed、readback_mismatch、lookup_failed、write_failed 和输出/收敛错误分别报告原因，不把数据库接受写入等同于归档成功。

取消、超时或坏回执可能留下尚未核实的写入。说明不确定性；用户明确重试相同目录时重新核验文件、查重并按 ID 读回，避免宣称前次必定未写入。切库或配置变化使旧回执及记录引用失效，重新绑定后再操作。批量保存与恢复使用下述批次入口。

## 批量保存、部分成功和明确重试

用户明确提供多个目录时调用 `aidb_archive_batch({"directories":["results/run-a","results/run-b"]})`，仅传用户指定的 1–100 个目录，不递归搜索或扩大集合。缺少明确目录集合时先澄清。每个目录复用单条配对核验、身份查重、写入和按 ID 独立读回，重复目录和同帧副本可能指向同一记录，独立运行保持独立。

展示实际 batch_id、各 index/directory/status、readback_verified、可用 record_id 和错误原因。summary 的 saved/existing/failed/unverified/not_executed 按输入目录当前回执计数；只有 saved/existing 且 readback_verified=true 计入核实成功。unique_verified_record_count 是已核实 ID 去重数；目录成功数不是新增数据库记录数。partial 或中断不得总结成全部成功，source_unverified、write_unverified、readback_failed 和 readback_mismatch 不计入成功。写入过程中出错可能已经产生数据库或 sidecar 副作用，两者没有跨文件原子事务保证。

用 `aidb_archive_batch_receipt({"batch_id":"<原批次引用>","offset":0,"limit":20})` 回看并跟随 next_offset；每页最多20项，默认展示各项最近5次尝试和 attempt_count。需要早期尝试时传 item_index 和 attempt_offset，最多20次一页，跟随项目的 attempt_next_offset。客户端从持久批次恢复逐项状态、汇总和核实成功记录的详情；刷新读取最新批次回执，打开详情仍重新按 ID 读取。

取消或超时后保留原批次与绑定。部分宿主会把取消后的工具回执覆盖为 ABORTED，丢失返回给用户的 batch_id；这不代表未写入。此时下一次明确操作调用 `aidb_archive_batch_receipt({})`，有界列出当前会话、工作区及当前绑定的候选批次，核对目录、创建时间、尝试次数和状态，再明确选择原 batch_id 读取回执。多个候选不得自动消歧或自行重试；省略 ID 只读候选，不启动归档。已核实项保持成功，运行中且无完整回执的项目为 write_unverified，尚未启动项目为 not_executed。操作启动前取消只报告 cancelled，不编造持久批次引用。用户明确同意重试时调用 `aidb_archive_batch_retry({"batch_id":"<原批次引用>","indices":[2]})`；indices 为原批次从1开始的未解决项目序号，省略则仅重试全部未解决项目。已核实成功项及其尝试保持原样。

重试继续使用原工作区、目录、绑定和已核实来源，重新查重并独立读回；前次已写但回执丢失时通常变为 existing。原目录里已核实的来源变更时报告 source_conflict 并等待检查，不自动选其他来源、换库、新造来源 ID 或覆盖冲突记录。切库和配置变更会使旧批次失效；先解释失效，不能以新绑定自动重放旧批次。

## 导出和交付

先确定记录。用户给出明确 ID 时调用 `aidb_export({"record_id":"<ID>","formats":["extxyz"]})`；沿用当前结果序号时调用 `aidb_export({"result_id":"<返回的查询引用>","index":1,"formats":["poscar"]})`，index 从 1 开始。含混指代先澄清，ID 与序号同时提供须一致。快照用于选择；导出始终按 ID 从同一绑定库重新读取。

格式为 `extxyz`、`poscar`、`html`、`temperature`。请求含 extxyz 时，工具同时尝试 POSCAR 和 HTML，重复格式只交付一份。不含 extxyz 时仅生成明确指定格式；温度曲线必须明确请求且记录已有完整、配对可核实的 OUTCAR 温度序列。外部作业原始文件或重启产物不属于此入口。

按回执逐格式报告：complete 表示全部格式生成；partial 表示部分成功，列出 files 与 issues；unavailable 表示没有可交付文件。EXTXYZ 缺少有效每胞总能量、能量定义或逐原子力时，仍交付能生成的 POSCAR、HTML，并解释 EXTXYZ 原因。保存的应力、维里张量和温度缺失时如实说明，不补零或造序列。EXTXYZ 通过标签门槛也不等于收敛、来源、训练适用性均已核实，不启动训练。

客户端从持久 export_id 恢复回执，通过会话、工作区、绑定、记录和文件范围校验读取原始字节。用户可下载各文件；浏览器只回报“已请求下载”，原生宿主确实返回 saved/path 时才报告保存完成和路径。工具中的 generated 表示文件已生成，不代表用户电脑已落盘。刷新可回看同次回执；切库或配置变化后旧导出失效，应重新查询和导出。每会话最多保留32份导出、共256MiB，单文件32MiB、单次64MiB；旧引用过期时重新导出。

## DPA 微调准备与方案确认

针对已归档样本准备 DPA 微调数据集与不可变方案时，依次使用 `aidb_prepare_finetune` 与 `aidb_confirm_finetune`：

- **入口与必填配置**：`aidb_prepare_finetune({"domain":"...", "filter"?:{...}, "model"?:..., "branch"?:..., "steps"?:10000, "confirm"?:"skip"})` 默认读取宿主 `runtime` 配置的 `finetune_checkpoint` 与 `finetune_branch`（以及可选 `finetune_output_root`，省略时落盘在会话目录 `finetune-data/`）；未传入 `model` / `branch` 且缺少默认配置时返回 `needs_configuration`。`session_id`、工作区与当前 `binding_id` 由宿主注入，禁止在参数中提供或暴露 `logical_namespace`。
- **内部默认策略与划分**：默认按 `functional="PBE"`、`allow_dft_u=false`（可由 `filter` 显式覆盖）并精确匹配 `source_metadata.domain` 检索；核验每条记录成对 `vasprun.xml`（含 `.gz`）与 `OUTCAR`（含 `.gz`）的存在性与归档 `sha256`，缺失或被篡改记录记入 `skipped` 并附原因；显式调用 `dpdata.LabeledSystem(..., fmt="vasp/xml")` 保留电子收敛、晶胞体积 `> 0` 与维度/有限性校验合格的离子帧；按精确化学式分组导出到本次方案独立输出目录，每组至少 `2` 帧，取末尾 `max(1, floor(N * 0.2))` 帧作验证集（训练与验证路径严格互不重叠，不兜底）。
- **科学口径**：导出能量采用自由能 `e_fr_energy`（eV/cell），方案清单显式标注 `energy_definition: "e_fr_energy"` 以区分 ASE 归档摘要中的外推能 `e_0_energy`；原子力为 `eV/Å`；`virial` 严格遵循 `virial = +σ_VASP × V = -σ_tensile × V`（eV）。
- **方案状态与确认**：`aidb_prepare_finetune` 默认返回 `confirmation_state: "pending_confirmation"`（传入 `confirm: "skip"` 时为 `"skipped"`）。调用 `aidb_confirm_finetune({"plan_id":"<32位方案ID>"})` 核验当前最新有效方案、绑定与全部锁定文件 `sha256` 完整性后转为 `"confirmed"`（重复确认同一完整有效方案幂等返回同一回执）。回执包含 `working_directory` 与在该目录下使用的相对路径命令 `dp --pt train input.json --finetune <checkpoint> --model-branch <branch>`；本插件仅准备并确认方案，不自动启动训练循环。

## 维护入口

统一结构化入口是包根 `scripts/operate.py`，由可信宿主传入独立的 operation、args、trusted_context、runtime；模型只产生 args。宿主工具适配为包根 `lib/index.js`，客户端扩展为 `lib/client.js`。包内 Python 业务无需 MatCreator、ADK 或 VASP 插件。

`scripts/aidb_ops.py` 保留实际安装版 query 的科学读写实现和独立 XML insert 语义，供插件业务复用。它的原始回执与内部产物不代替会话工具的结果引用。XML insert 不是 XML+OUTCAR 配对主动归档，不作为本插件的主动归档工具使用。

## 运行环境与恢复

仅支持 Linux/WSL x86-64 和 CPython 3.12。宿主必须在 profile/home `cordis.patch.yml` 的完整 `id: aidb` config 中显式设置 `python`；config 为整值替换，home 优先，HMR 会等待旧实例停机，安装和环境变动后重启。公开 `aidb_root` 已移除，只使用包内固定修补源码。`default_config_path` 优先于已有 `AI_READY_DB_CONFIG` 回退。未配解释器可挂载，但工具与 Remote 返回 `needs_configuration`；基础与微调能力分别预检，失败前不写入。微调配置可选，默认输出目录保持 `.aidb-sessions/<session-hash>/finetune-data`。

科学依赖锁、Python 3.12 ABI、PyTorch CPU wheel 官方/镜像源及 SHA-256、`mpich` 安装命令、检查点显式路径与 SHA-256 校验和完整 cordis.patch.yml 示例见 [随包 README](../../README.md)。停机后不新启恢复进程；未核实写入返回 `write_unverified`。重启后先用 `aidb_archive_batch_receipt` 列出持久候选并选择原批次，再显式重试未核实项；单目录中断应明确重试原目录核验，不能声称已保存。
