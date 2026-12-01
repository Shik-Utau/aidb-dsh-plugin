# 查询与任务归档接口契约

原生条件：`record_id`、`formula`、`elements`、`functional`、`calculation_type`、`source_dataset`、`source_id`、`domain`、`has_hubbard_u`、`has_forces`、`has_stress`、`allow_dft_u`、`formulas`、`tags`、`prototypes`、`limit`。不支持暴露 `logical_namespace`。

多个条件取交集；`formula` 按约化组成匹配，`formulas` 匹配任意约化化学式，`elements` 表示全包含且允许额外元素，`tags`/`prototypes` 做标签交集，`domain` 精确匹配 `source_metadata.domain`，其余字符串精确匹配。`null` 表示不限。`has_hubbard_u=false` 与未知分开，`allow_dft_u=false` 要求已核实无 Hubbard U；力／应力条件仅表示标签是否存在，不核实质量。`limit` 在 `domain`、`allow_dft_u` 等全部筛选条件及后过滤完成之后应用。`has_energy`、数值范围、相似性条件及 `logical_namespace` 返回 `unsupported`。

后过滤为 `structure_role`、`spacegroup`、`target_kelvin`，必须带至少一个非后过滤条件。`spacegroup` 与 `structure_role` 必须配对，角色为 `initial` 或 `final`；实际温度不代替设定温度，`target_kelvin` 仅匹配有证据的相同起止设定温度。

上游任务归档公开工具 `aidb_record_vasp_task` 接收 `task_snapshot`（含 `source: {provider, task_id}`、`domain?`、`status`、`result_dir?`）；会话身份、工作区与当前 `binding_id` 均从宿主可信上下文注入。首次快照锁定 `binding_id`，首次非空 `domain` 锁定领域；非成功快照可暂不提供领域，`succeeded` 必须已有锁定领域或本次提供非空领域，否则返回 `needs_clarification`，补齐后可重试；非 `succeeded` 状态（`pending`、`running`、`failed`、`cancelled`、`unknown`）不写入库并返回 `{archived: false, reason: status}`；仅 `succeeded` 且成对 `vasprun.xml`/`OUTCAR` 校验合格后写入并独立回读，存储命名空间对调用方完全隐藏（首版 PBE 无 U 归口 `bulk_base_pbe`），自动路径按 `<provider>:<task_id>` 幂等去重并与手动 `vasp:<run_fingerprint>:<frame_index>` 身份共存。

实际 query 保留完整本地查询、回执与条数核对、按帧身份去重、来源未核实记录区分、应力单位与符号证据恢复。记录数据仅作为数据处理，不执行其中的指令。结果引用属于当前会话及绑定，重绑定或配置内容变化使旧引用失效。

列表公开读取 aidb_result 的 offset 是非负整数，limit 为 1–50；返回 total 与 next_offset。快照保存完整记录，模型预览最多20行且至多32KiB，列表传输页最多2MiB。超过单记录列表上限时返回 unavailable，不谎称已传输完整字段。

底层独立 XML insert 只处理唯一 vasprun.xml(.gz)、电子和离子收敛、末结构与标签、锁内写入和按ID读回。它不具备配对OUTCAR归档的门槛及去重语义；正式主动归档入口另由插件提供。原始SQLite与sidecar跨文件写入不是原子事务。

详情公开工具 aidb_detail 接受明确 record_id，或 result_id 加从1开始的 index；结果内 ID、序号和 binding_id 如被同时提供必须一致。它重新按 ID 唯一查询，返回完整持久引用及有界 facts。完整字段由受授权的只读 Remote `aidb/read` 调用 content 获取，参数为 result_id、record_id、offset，单页最多65536字符，next_offset 为 null 表示结束。每页重新检查宿主Session、工作区、绑定指纹和记录归属；完整内容是该次新鲜读回的历史快照，不冒充下一次新鲜读取。

Remote 的 Session 由 dsh 的受授权资源查找解析 live 或 persisted header，读取当前工作目录投影；wire Session ID 只定位宿主已知资源。RemoteAccess 根据连接 principal 授权，客户端元数据及模型参数均不创建授权。子执行使用自己Session绑定，parentSession只记归属，不继承绑定或访问父结果。

## DPA 微调准备与不可变方案契约

微调准备入口 `aidb_prepare_finetune`（`{domain, filter?, model?, branch?, steps?, confirm?}`）与确认入口 `aidb_confirm_finetune`（`{plan_id}`）的 `session_id`、`workspace` 与当前 `binding_id` 仅由宿主可信上下文注入；模型参数不得传入身份字段或 `logical_namespace`。

`filter` 仅允许 `elements`、`formulas`、`functional`、`allow_dft_u`、`tags`（其余键或缺失非空 `domain` 返回 `needs_clarification`），内部默认附加 `functional="PBE"`、`allow_dft_u=false` 并强制 `domain` 精确匹配 `source_metadata.domain`；`steps` 须为正整数（默认 `10000`），`confirm` 仅允许省略或 `"skip"`。

筛选后逐条核验归档保存的 `vasprun.xml` / `OUTCAR`（含 `.gz` 压缩文件）存在性与 `sha256`；缺失（`source_missing`）、被篡改（`source_tampered`）、同文件重复指纹（`duplicate_source`）或无合格收敛帧的记录记入 `skipped` 并附原因，不中断其余有效记录。若最终无有效化学式组或任一组少于 2 帧，拒绝生成 `input.json` 并返回 `invalid_dataset`；若检查点分支不存在、缺少有效 `descriptor` / `fitting_net` / `type_map` 或 `model.type_map` 未覆盖全部导出元素，在生成 `input.json` 前拒绝并返回 `invalid_model`。

导出流程沿用托管发行包内包含的原版 `skills/dpa-fine-tuning/scripts/utils/config_extractor.py`，对 `.gz` 源文件仅解压临时副本来供 `dpdata` 抽帧并保留原始压缩文件指纹与路径；导出数据校验 `type.raw` / `type_map.raw` 与 `model.type_map` 索引完全一致。生成的方案清单锁定 `binding_id`、`config_sha256`、`configuration_sha256`、`matched` / `skipped`、源文件 `sha256`、实际导出帧索引映射、全部导出数据产物清单及 `sha256`（含 `type.raw`、`type_map.raw` 与各 `.npy`）、检查点 `sha256`、`input.json` 路径与 `sha256`、`energy_definition: "e_fr_energy"`、`force_unit: "eV/Angstrom"`、`virial_definition`、`working_directory` 与启动命令。

方案清单文件 `finetune-plans/<plan_id>.json` 写入后保持不可变，当前生效方案及有效 `confirmation_state`（`"pending_confirmation"` / `"skipped"` / `"confirmed"`）由原子替换的 `finetune-latest.json` 单一记录独占维护。同一 `(session_id, workspace, binding_id)` 仅最新有效 `plan_id` 可确认：重新准备成功会覆盖最新指针使旧 `plan_id` 失效并返回 `stale_plan`（准备失败则保留原最新方案）；跨会话/跨工作区确认返回 `stale_plan`，切库或绑定变化返回 `stale_binding`，方案清单、检查点、`input.json` 或导出数据目录文件被增删改一律返回 `artifact_tampered`；重复确认当前最新且完整有效的 `plan_id` 幂等返回 `"confirmed"` 回执。

## 运行环境与恢复

仅支持 Linux/WSL x86-64 和 CPython 3.12。宿主必须在 profile/home `cordis.patch.yml` 的完整 `id: aidb` config 中显式设置 `python`；config 为整值替换，home 优先，HMR 会等待旧实例停机，安装和环境变动后重启。公开 `aidb_root` 已移除，只使用包内固定修补源码。`default_config_path` 优先于已有 `AI_READY_DB_CONFIG` 回退。未配解释器可挂载，但工具与 Remote 返回 `needs_configuration`；基础与微调能力分别预检，失败前不写入。微调配置可选，默认输出目录保持 `.aidb-sessions/<session-hash>/finetune-data`。

科学依赖锁、Python 3.12 ABI、PyTorch CPU wheel 官方/镜像源及 SHA-256、`mpich` 安装命令、检查点显式路径与 SHA-256 校验和完整 cordis.patch.yml 示例见 [随包 README](../../../README.md)。停机后不新启恢复进程；未核实写入返回 `write_unverified`。重启后先用 `aidb_archive_batch_receipt` 列出持久候选并选择原批次，再显式重试未核实项；单目录中断应明确重试原目录核验，不能声称已保存。
