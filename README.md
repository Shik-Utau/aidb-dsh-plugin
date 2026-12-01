# @aidb/dsh-plugin

中文 | [English](README.en.md) | [发布包运行手册](release/README.md) | [测试与开发说明](tests/README.md)

面向 [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) 的材料计算数据库（AIDB）标准插件包。将 VASP 计算结果成对校验归档、结构与属性条件检索、多格式科学导出、Web 3D 晶体结构交互卡片，以及 DPA 微调数据集准备与不可变方案确认接入 DSH，**全程不自动发起 VASP 计算，也不启动 DPA 训练循环**。

## 特性一览

- **12 个原生工具**：覆盖数据库绑定、条件查询与分页、单目录/批量/上游任务快照 VASP 归档与中断恢复、记录详情、多格式导出、DPA 微调准备与方案确认。
- **内置技能**：启用插件期间自动注册 `ai-ready-db` 技能及参考文档，禁用或卸载后自动撤销本插件贡献，不影响用户自有技能。
- **Web 扩展与授权 Remote**：提供 Web 结果卡片、交互式 3D 晶体结构视图与受 DSH Session 资源鉴权保护的 `aidb/read` Remote 接口。
- **零源码树依赖的轻量 `.tgz` 发行物**：预构建 `lib/index.js`、`lib/client.js` 与固定修补版 `runtime/aidb/`（含 `has_hubbard_u` 归一补丁与 `config_extractor.py`），不捆绑 `site-packages`，安装期不执行构建脚本。
- **受控生命周期**：工具与 Remote 共用插件实例级进程网关；禁用、卸载或配置热重载时停止接单，对在途进程组执行 `SIGTERM` → 有界等待 → `SIGKILL` 并确认退出；未核实的写入只返回 `write_unverified`，绝不报成功。

## 支持环境

| 项目 | 要求 |
| --- | --- |
| DeepSeek Harness | `0.2.3-alpha.2`（`engines.dsh`） |
| 宿主平台 | Linux x86-64 / WSL x86-64（暂不支持 macOS 与原生 Windows） |
| 科学运行环境 | CPython `3.12`（glibc `>= 2.28`），需预先安装 `mpich` 与锁文件依赖 |

## 快速安装（推荐：从 GitHub Release 安装 `.tgz`）

普通用户无需克隆源码或配置 Node 编译工具链，直接安装 Release 中的预构建 `.tgz` 即可。

### 1. 下载并校验发行包

从本仓库的 GitHub Releases 下载 `aidb-dsh-plugin-0.1.3-linux-x64.tgz` 与对应的 `.sha256` 文件并核验：

```bash
sha256sum --check aidb-dsh-plugin-0.1.3-linux-x64.tgz.sha256
```

### 2. 创建干净 profile 并安装插件

先基于官方 `web`（需要 Web 界面与 3D 卡片）或 `headless` 模板初始化 profile，再通过 `dsh plugin add` 安装：

```bash
dsh --profile my-aidb --from-default-profile web --dump-config
dsh plugin --profile my-aidb add /absolute/path/aidb-dsh-plugin-0.1.3-linux-x64.tgz
```

卸载插件（移除依赖与 bundle 选择，保留用户自有技能与数据）：

```bash
dsh plugin --profile my-aidb remove @aidb/dsh-plugin
```

### 3. 准备独立的 Python 3.12 科学运行环境

在插件安装目录**之外**创建独立的 CPython 3.12 虚拟环境，使用随包附带的 [release/requirements-science.lock](release/requirements-science.lock) 安装全部科学依赖：

```bash
python3.12 -m venv "$HOME/aidb-science"
"$HOME/aidb-science/bin/python" -m pip install --upgrade pip
"$HOME/aidb-science/bin/python" -m pip install mpich==5.0.2
"$HOME/aidb-science/bin/python" -m pip install --index-url https://mirrors.aliyun.com/pypi/simple -r release/requirements-science.lock
"$HOME/aidb-science/bin/python" -m pip check
```

> **说明**：
> - DeePMD-kit 运行时依赖 `mpich` 共享库，请先安装 `mpich==5.0.2`（或确保系统 MPI 库对该解释器可见）。
> - 锁文件中的 PyTorch CPU wheel 为 `torch-2.11.0+cpu-cp312-cp312-manylinux_2_28_x86_64.whl`，[官方源](https://download.pytorch.org/whl/cpu/torch-2.11.0%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl) 与 [阿里云镜像](https://mirrors.aliyun.com/pytorch-wheels/cpu/torch-2.11.0%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl) 的 SHA-256 均为 `f82e2ae20c1545bb03997d1cc3143d94e14b800038669ee1aca45808a9acc338`。如直连官方源较慢，可替换为阿里云镜像 URL 后保持同一 `#sha256=...` 校验安装。
> - 如需使用 DPA 微调准备功能，请自行从可信来源获取预训练检查点（如 `DPA-3.1-3M.pt`）并用 `sha256sum` 校验后再配置；本插件不托管或下载模型权重。

### 4. 配置插件（`cordis.patch.yml`）

在 profile 的 `cordis.patch.yml`（或全局 `$DSH_HOME/cordis.patch.yml`）中写入**完整**的 `id: aidb` 配置覆盖（下列路径为示例，请替换为实际路径）：

```yaml
- id: aidb
  config:
    python: /opt/aidb-science/bin/python
    default_config_path: /data/materials/database.yaml
    query_timeout: 60
    batch_timeout: 600
    finetune_checkpoint: /data/models/DPA-3.1-3M.pt
    finetune_branch: Omat24
    finetune_output_root: /data/workspace/finetune-data
```

配置规则说明：

- **整值替换**：DSH patch 覆盖 `config` 时按整块替换而非深度合并，请列出所需的全部字段；`$DSH_HOME/cordis.patch.yml`（home 级）优先级高于 profile 级。
- **`python` 必填且无隐式回退**：必须是可执行文件的绝对路径（或 `~/...`）；不静默切换解释器，也不提供 `AIDB_PYTHON` 环境变量回退。未配置 `python` 时插件仍可正常挂载，调用工具或 Remote 时返回结构化 `needs_configuration` 与修复指引。
- **源码不可覆盖**：公开 `aidb_root` 配置已移除，始终使用包内固定修补版 `runtime/aidb/`。
- **数据库与微调配置按功能可选**：
  - `default_config_path` 优先于环境变量 `AI_READY_DB_CONFIG`；数据库配置模板见 [skills/ai-ready-db/templates/renaissance_config.yaml](skills/ai-ready-db/templates/renaissance_config.yaml)。写库操作必须先显式调用 `aidb_bind`，不会静默猜建数据库。
  - 省略 `finetune_checkpoint` / `finetune_branch` 不影响查询、归档与导出，准备微调时也可显式传入 `model` / `branch`；省略 `finetune_output_root` 时默认输出到当前会话目录 `.aidb-sessions/<session-hash>/finetune-data`。
- **生效方式**：修改受监听的 patch 文件会触发 HMR 并安全停机替换旧实例；安装、卸载或变更 Python 科学环境后请重启 profile。

## 12 个工具一览

| 分类 | 工具名 | 用途 |
| --- | --- | --- |
| 绑定与检索 | `aidb_bind` | 为当前会话显式绑定外部 AIDB YAML 数据库配置 |
| | `aidb_query` | 按化学式、元素、领域、泛函、标签等条件检索并返回持久化结果引用 |
| | `aidb_result` | 分页读取会话持久化查询结果摘要 |
| | `aidb_detail` | 按记录 ID 或当前结果序号从绑定库新鲜读取单条详情 |
| VASP 归档与恢复 | `aidb_archive_vasp` | 校验成对 `vasprun.xml` / `OUTCAR` 收敛性后单目录入库并独立回读 |
| | `aidb_archive_batch` | 对显式给定的 1–100 个工作区目录执行批量归档并返回逐项回执 |
| | `aidb_archive_batch_receipt` | 分页查看批次回执，或省略 `batch_id` 列出中断后的可恢复候选批次 |
| | `aidb_archive_batch_retry` | 对已有批次中未核实的条目执行显式重试，保留已核实成功项 |
| | `aidb_record_vasp_task` | 幂等接收上游 VASP 任务快照，锁定领域与绑定并在成功终态自动归档 |
| 导出交付 | `aidb_export` | 新鲜读取记录并导出 `extxyz`、`poscar`、`html`、`temperature` 持久化文件 |
| DPA 微调准备 | `aidb_prepare_finetune` | 按领域筛选、校验源文件指纹、按化学式划分训练/验证集并生成不可变方案 |
| | `aidb_confirm_finetune` | 校验最新方案与全部锁定文件 SHA-256 完整性后原子确认并返回启动命令 |

### 科学口径与安全边界

- **能量与张量定义**：归档记录摘要保留 ASE 外推能 `e_0_energy`（eV/cell）；DPA 微调数据集通过 `dpdata` 显式 `vasp/xml` 导出自由能 `e_fr_energy`（并在方案清单中标注 `energy_definition: "e_fr_energy"`），原子力单位为 `eV/Å`，维里遵循 `virial = +σ_VASP × V = -σ_tensile × V`（eV）。
- **可信身份隔离**：`session_id`、`workspace` 与当前 `binding_id` 仅由 DSH Host 注入，模型参数无法覆盖或跨会话访问。
- **两段式预检**：Node 侧首次启动子进程前校验平台/架构与路径配置；Python 侧在写入会话前按“基础能力 / 微调能力”分层预检依赖与包内源码，失败时返回结构化诊断且零写入。

## 开发者构建与打包

从源码重新构建和打包 `.tgz` 需要一份同版本（`0.2.3-alpha.2`）的 DeepSeek Harness 源码检出（用于官方 Client ModuleLoader 打包器）以及固定提交 `a4876461835d127a29a7e5dd712d28402cc91164` 的 `Ai-ready_Database` Git 检出：

```bash
# 1. 编译 Host 与官方 Client 产物（lib/index.js、lib/client.js）
node --import tsx/esm scripts/build.mjs "$DSH_ROOT"

# 2. 类型检查
node "$DSH_ROOT/node_modules/typescript/bin/tsc" -p tsconfig.json

# 3. 打包确定性轻量 .tgz（自动导出固定提交并应用 has_hubbard_u 补丁）
python3 -B scripts/package-tgz.py ./dist/aidb-dsh-plugin-0.1.3-linux-x64.tgz \
  --aidb-source "$AIDB_CHECKOUT"
```

更多单测与集成测试说明请见 [tests/README.md](tests/README.md)；打包后的完整运行时文档见 [release/README.md](release/README.md)。

## 仓库结构

```text
.
├── src/                  # DSH Host 插件入口、AidbGateway 进程网关、Remote 适配器与 Web 客户端组件
├── python/aidb_plugin/   # 结构化业务引擎、分层环境预检、VASP 归档、导出与 DPA 微调准备
├── scripts/              # operate.py 入口、build.mjs 构建器、package-tgz.py 轻量打包器与旧版 package.py
├── skills/ai-ready-db/   # 内置技能指令、接口契约参考与数据库配置模板
├── locale/               # 中英文客户端界面文案
├── release/              # 随包 README.md 与完整科学依赖锁 requirements-science.lock
├── docs/                 # 上游源码指纹清单（source-fingerprints.json）
├── tests/                # TypeScript 网关/冒烟测试与 Python 单元测试
├── cordis.patch.yml      # DSH bundle 自动挂载层
├── plugin.yaml           # 插件元数据
└── package.json          # DSH bundle/client 声明与 peerDependencies
```
