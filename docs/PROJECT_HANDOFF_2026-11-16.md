# PulseLens 项目交接书

交接日期：2026-11-16。当前已验收版本：**1.10.0**。本文供新对话中的开发代理恢复项目上下文、继续实现和验收，也可供本人整理毕业设计材料。

## 1. 先看这一页摘要

项目名称：**基于短视频用户行为日志的推荐效果数据分析系统设计与实现**。产品名为 PulseLens（脉镜）。

项目已经可以运行，具有真实本地数据导入、保守清洗、分析查询、七页可视化、独立推荐评估、研究报告、证据包、不可变数据版本和 SQLite/MySQL 两套演示环境。接下来应在现有项目上继续完善，不应从头搭建或重复训练已有研究。

当前最需要记住的事实：

1. 所有项目代码在 `E:\codex\短视频系统2.0\demo_2`，不是父目录中的其他 demo。
2. `数据集\Gemini_job\interaction_filtered.csv` 已作为“清华 ShortVideo”接入；分类 CSV 和字段 Excel 是同一数据源的配套文件，不能再当作独立行为数据重复导入。
3. VK 的实际数据集名称是 **VK-LSVD**。早期用户消息中的“VK-LCVD”不应据此创建另一个数据源。
4. ShortVideo 和 VK 是独立平台、独立版本、独立评估协议，不能直接关联用户/视频 ID，不能把两平台绝对成绩混在同一排行榜。
5. 当前在线库有 ShortVideo 94,386 个事件和 VK 43,158 条观测，共 137,544 行；不是两份完整来源文件都已全量导入在线库。
6. Gemini 原始 CSV 有结构问题，已做保守恢复；来源仍待上游核验。VK 的官方发布字节已核对，也不能据此证明平台业务真值或无偏曝光。
7. `click` 语义和完整曝光分母未确认，**真实视频 CTR 仍禁用**。观看超过 3 秒是派生有效观看，不等于点击。
8. 已有 25 条模型实验记录、5 项注册研究、3 个数据版本、1 个已完成 VK 任务。已有产物和数学结果应保留。
9. 当前版本已验收，没有遗留的后台训练任务。下一项建议是 **ShortVideo 多标签/多分类分摊统计**，随后考虑全量 Parquet 分析层。
10. 本次只新增交接文档，没有更改 1.10 代码、原始数据、实验或冻结发布清单。

## 2. 工作目录、环境与恢复顺序

### 2.1 目录与环境

| 项目 | 当前位置或情况 |
|---|---|
| 工作区父目录 | `E:\codex\短视频系统2.0` |
| 实际项目根目录 | `E:\codex\短视频系统2.0\demo_2` |
| 数据源目录 | `E:\codex\短视频系统2.0\数据集\Gemini_job` |
| Python 虚拟环境 | `E:\codex\短视频系统2.0\demo_2\.venv` |
| 默认数据库 | `E:\codex\短视频系统2.0\demo_2\backend\data\pulselens.db` |
| 当前规划目录 | `E:\codex\短视频系统2.0\demo_2\.planning\2026-11-12-pulselens` |
| 运行记录、备份、验收中间文件 | `E:\codex\短视频系统2.0\demo_2\.runtime` |
| 操作系统与 Shell | Windows、PowerShell，注意中文路径和 UTF-8 |
| 已使用运行时 | Python 3.14、Node 24；迁移后以实际版本核对 |
| 前端 | Vue 3、Vite、ECharts、lucide-vue-next |
| 后端 | FastAPI、SQLAlchemy、pandas、NumPy、PyArrow、openpyxl |

本工作目录此前未发现可用 Git 仓库，也未发现适用的 AGENTS.md。新会话仍应检查是否有新指令，但不要反复运行失败的 Git 命令或创建与当前任务无关的新项目。

### 2.2 新对话的建议恢复顺序

先读本文，然后按以下顺序读取本地文件；旧对话全文不是继续开发的前提：

1. [当前项目说明](E:/codex/短视频系统2.0/demo_2/README.md)。优先看最上方的 1.10 更新，下面的 1.9/1.8 等是历史记录。
2. [当前发布证明](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-release-verification.json)。确认 `status=passed`、`version=1.10.0`。
3. [冻结交付清单](E:/codex/短视频系统2.0/demo_2/docs/release-baseline.json)。这是已有交付文件的固定哈希，不是自动更新缓存。
4. [实施计划](E:/codex/短视频系统2.0/demo_2/.planning/2026-11-12-pulselens/task_plan.md)、[进度记录](E:/codex/短视频系统2.0/demo_2/.planning/2026-11-12-pulselens/progress.md)、[发现记录](E:/codex/短视频系统2.0/demo_2/.planning/2026-11-12-pulselens/findings.md)。继续使用同一任务规划，不另建冲突的根目录计划。
5. [Gemini 数据指南](E:/codex/短视频系统2.0/demo_2/docs/gemini-data-guide.md)、[VK 数据指南](E:/codex/短视频系统2.0/demo_2/docs/vk-dataset-guide.md)、[VK 评估指南](E:/codex/短视频系统2.0/demo_2/docs/vk-benchmark-guide.md)。
6. 再按准备修改的模块读取代码及测试。

规划定位命令：

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2'
$env:PLAN_ID = '2026-11-12-pulselens'
$env:PWF_PLAN_ROOT = (Get-Location).Path
& 'C:\Users\26766\.codex\skills\planning-with-files\scripts\resolve-plan-dir.ps1'
```

现有规划是时间顺序记录，可能先写“进行中”，随后在后面的 COMPLETE 条目写完成结果。**以最后完成记录和当前发布证明为准**，不要从旧中间记录推断仍有训练或验收在运行。

## 3. 当前功能与实现边界

### 3.1 七个页面

| 页面 | 哈希路由 | 已实现内容 |
|---|---|---|
| 分析概览 | `#overview` | 观看、用户、内容、互动、近似完播等统计和趋势，指标口径与来源提示 |
| 数据管理 | `#data` | 双数据源、恢复报告、完整用户 cohort、VK 官方文件核验、版本恢复、Gemini 三文件目录与字段检索 |
| 行为探索 | `#behaviors` | 分页、筛选、行为详情、已知/未知反馈、原始分类路径和来源定位 |
| 用户画像 | `#users` | 用户观察窗口、行为、内容与观看分布分析 |
| 推荐实验室 | `#experiments` | ShortVideo 排序实验与已有研究；VK 独立官方划分基线；后台任务、证据与区间 |
| 时长偏差研究 | `#bias` | 时长与观看比例、重播边界、偏差诊断与已有校准研究的对应说明 |
| 报表中心 | `#reports` | CSV/Excel、可读研究报告、证据 ZIP、论文分组诊断与保存研究入口 |

界面已有明暗主题、展示模式、移动布局。VK 切换时按能力限制日期/分类/原有精确时间实验；不能为了让所有按钮都可点而撤掉这些约束。

### 3.2 已有研究能力

- 统一训练冻结、完整训练目录候选的 Top-K 排序评价。
- Popularity、ItemKNN、BPR-MF 等实际实验与来源绑定产物。
- 固定评价目标的训练因素消融。
- 匹配正例数量/支持度的对照研究。
- 类别多样性重排与验证集约束选参。
- 活跃度、目标数、目标时长等分组稳健性诊断。
- 独立 HTML 报告、源码/配置/排名/指标凭证与校验。
- VK 的无顺序假设 Popularity/ItemKNN 官方周次基线。
- LightGBM 行为预测入口和早期真实样本运行结果；它与 Top-K 排序指标分开报告。

RecBole 提供数据准备和可选训练入口，**没有完成大型可选环境的安装及正式运行验证**。不能把“有入口”写成“已训练深度模型”。Python 3.14 主环境也不能直接假设兼容所有旧版深度学习框架。

本项目当前是本地日志分析与离线推荐效果评价系统，不能宣称已完成真实平台实时埋点采集、线上 A/B 测试、在线 CTR 提升或工业级多用户服务。

## 4. 数据集现状：Gemini_job / ShortVideo

### 4.1 本地文件到底是什么

| 文件 | 大小 | 角色与处理 |
|---|---:|---|
| `E:\codex\短视频系统2.0\数据集\Gemini_job\interaction_filtered.csv` | 834,754,018 字节 | 已作为页面中的“清华 ShortVideo”使用；先恢复再构建用户 cohort |
| `E:\codex\短视频系统2.0\数据集\Gemini_job\categories_cn_en.csv` | 31,506 字节 | 分类 ID、中文名、英文译名、层级字典；不能重复当作日志导入 |
| `E:\codex\短视频系统2.0\数据集\Gemini_job\字段描述.xlsx` | 13,378 字节 | 字段说明；不能当作新增用户行为数据 |
| `E:\codex\短视频系统2.0\数据集\Gemini_job\VK-LSVD` | 29 个已核验来源文件 | 独立平台数据，下一节说明 |

`E:\codex\短视频系统2.0\数据集\数据集2网址.txt` 指向同一 VK-LSVD Hugging Face 仓库，不是第三份已下载数据。`Gemini_job` 是本地目录名，本身不能证明数据由 Gemini 生成或获得某种上游认证。

### 4.2 原始文件与恢复结果

原始 CSV 为多标签/多分类展开数据，一个事件可出现多行。部分标题的引号不规范，普通 CSV 解析器曾跨物理行吞入后续日志。

已完成的保守恢复：优先严格的 28 列物理行解析，只在固定前后字段可唯一验证时恢复标题边界，其他歧义记录隔离；保留原始字面引号、原始日期/小时和来源行索引。原件没有覆盖。

| 指标 | 当前已验证结果 |
|---|---:|
| 原始物理数据行 | 4,084,374 |
| 保留的展开记录 | 4,083,546 |
| 隔离物理行 | 828 |
| 暂定事件键 | 649,093 |
| 全源保留记录涉及用户 | 7,054 |
| 全源保留记录涉及视频 | 139,094 |

“暂定事件键”不是经过上游认证的真实曝光 ID。早期普通 CSV 解析得到的约 4,061,798 条记录受结构问题影响，不能再当作真实事件总量。旧审计文件保留历史证据，不必覆盖重写；新分析应使用上述恢复凭证。

原件 SHA256：

```text
eb0ff7e8c3cf3991dc6337aa7a4bef7d92ecb7fea0afa44fb1a8435708abf674
```

恢复 CSV SHA256：

```text
3f1b717bcd085d4fbfe53cac1772cffc0c6fd5ee01d377bad0712602bfd8efe8
```

恢复产物在 `E:\codex\短视频系统2.0\demo_2\backend\data\versions\source-recovery`，包括 `recovered.csv`、`manifest.json` 和 `quarantine.jsonl`。恢复清单有原始/恢复/隔离文件哈希、配方和质量统计。

### 4.3 当前在线样本与版本

| 项目 | 当前值 |
|---|---|
| 数据源 ID | `shortvideo` |
| 活跃版本 | `v2-94db86a7e0a9738b389eb196` |
| 采样 | 用户 ID 与 seed=42 的稳定哈希，选择 1,000 位用户，保留其完整重建观察窗口 |
| 选中用户的展开记录 | 600,975 |
| 合并后的事件 | 94,386 |
| 用户 / 视频 | 1,000 / 53,809 |
| 上游状态 | `reconstructed`，界面显示“重建待源文件核验” |
| 原始小时/日期冲突 | 保留并标记，不凭猜测删除或校正 |

快照文件位于 [当前 ShortVideo 版本目录](E:/codex/短视频系统2.0/demo_2/backend/data/versions/shortvideo/v2-94db86a7e0a9738b389eb196)。

快照 CSV SHA256：

```text
b8dd294ee985bbc6e28efc109d401b20a040f13a57bae0655892666e9fe9fb3a
```

当前数据库还保留早期 `sample-100000-9dba3949a677726d` 版本，不要删除，也不要为了重新演示去切换活跃版本。

### 4.4 配套分类表和字段说明的实际问题

1. 分类 CSV 有 **826 行、820 个不同 ID**。
2. 全部 **4,083,546 条保留展开记录**都能匹配分类 ID、层级、父 ID 和根 ID；未知 ID 与层级不符均为 0。分母是展开行，不能解释为独立曝光覆盖率或平台总体覆盖率。
3. ID `368、338、233、354、239、350` 有不同英文译名，同一 ID 的中文名与层级一致。当前仅提示冲突，未改原件、选择权威英文名或改历史分类。
4. 原始 28 列包含 `click`，字段说明没有定义它。系统保留为 `raw_click`，不解释为真实视频点击。
5. 字段说明的 28 个条目中有 `effective_view`，原件没有此列。项目以 `watch_time > 3` 秒派生有效观看。
6. 说明称 `category_id` 为第三层 ID，实际日志包含多个 `category_level`。不能把所有记录强制当作第三级。

### 4.5 1.10 新增的文件目录能力

后端 [gemini_source.py](E:/codex/短视频系统2.0/demo_2/backend/app/gemini_source.py) 和前端 [GeminiSource.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/GeminiSource.vue) 已实现：

- 三个文件的用途与处理方式。
- 全量展开记录、暂定事件键、当前样本事件数的区分。
- 分类结构检查与译名冲突。
- 原始字段/说明字段差异，可搜索字段名、中文含义与注意事项。
- 当前版本与原件、恢复 CSV、恢复清单三项 SHA256 的来源对应。
- 文件缺失或元信息变化提示。
- JSON 文件直接下载。

API：

```text
GET /api/source/gemini
GET /api/source/gemini/download
```

离线审计绑定 5 个输入的哈希：原始日志、分类表、字段 Excel、恢复 CSV、恢复清单。**页面 GET 只比较大小和修改时间，模式为 `metadata_only`；元信息一致不是实时 SHA256 复核。**

已有 [审计目录](E:/codex/短视频系统2.0/demo_2/docs/gemini-source-catalog.json) SHA256：

```text
ccb77950644c06a282458145122546f5d69d5d750fbcadcb7304a6aef4a8d367
```

重新审计时输出到新文件，不覆盖现有证据：

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2'
.\.venv\Scripts\python.exe scripts/audit_gemini.py --output .runtime/gemini-audit-new.json
.\.venv\Scripts\python.exe scripts/verify_gemini.py --base-url http://127.0.0.1:8000 --output .runtime/gemini-independent-new.json
```

没有输入变化时不需要反复扫描约 2GB 以上的原始与恢复大文件。CLI 拒绝覆盖已有输出，原件或恢复 CSV 与清单不符时停止。

## 5. 数据集现状：VK-LSVD

### 5.1 已下载与核验范围

来源为 `deepvk/VK-LSVD`，官方子集 `subsamples/ur0.01_ir0.01`。已核验 27 个官方周次 Parquet（train 25 个、validation 1 个、test 1 个）与 2 个元数据 Parquet，共 **29 个来源文件**。

固定官方 revision：

```text
084a18386e149a454dd6dbe0123478e75c6b09ce
```

29 个文件的 SHA256 与该固定 revision 的官方 LFS 发布字节一致。完整来源检查包括：

| 项目 | 已核验数量 |
|---|---:|
| 全部交互 | 4,044,900 |
| train / validation / test | 3,720,328 / 170,111 / 154,461 |
| 交互涉及用户 / 视频 | 90,178 / 125,018 |
| item 元数据行 | 19,627,601 |
| user 元数据行 | 10,000,000 |

元数据主键唯一、交互的元数据关联完整。完整元数据并没有全部写入在线 behavior_log。

当前功能不依赖可选的 `item_embeddings.npz`；不要把没有使用该大文件说成导入失败，也不要自动下载全量大数据或嵌入文件。

### 5.2 当前在线 VK 版本

| 项目 | 当前值 |
|---|---|
| 数据源 ID | `vk_lsvd` |
| 活跃版本 | `v2-eb544ef0f5c5a29653f014b4` |
| 采样 | 训练用户稳定哈希，seed=42，选 1,000 用户，保留其官方各分区观测 |
| 总行数 | 43,158 |
| 视频数 | 16,575 |
| train / validation / test | 39,558 / 1,867 / 1,733 |
| 精确时间 | 全部 `event_time=NULL` |
| 周次 | `period=week_00` 至 `week_26` |
| 质量状态 | `official_files_verified`，`upstream_verified=false` |

当前 [VK 版本目录](E:/codex/短视频系统2.0/demo_2/backend/data/versions/vk_lsvd/v2-eb544ef0f5c5a29653f014b4)。快照 CSV SHA256：

```text
8146e877dacfd350186e6067d2ed01106bc3bf7dafa21a52ff1bddb6f679ce7e
```

注意：官方发布字节吻合不等于业务真值认证。VK 没有内容分类或精确时间，禁止编造日期、类别、点击、评论等字段。

### 5.3 行为语义与来源结构

- like/dislike/share/bookmark 有原始语义；收藏映射 bookmark。
- `open_comments` 是“打开评论区”，不是发表评论。
- `click_on_author` 是作者主页点击，不是视频点击或 CTR。
- 评论、关注等未提供字段保留未知状态，不当作明确的 false。
- timespent 为 uint8；255 边界和 timespent 超过视频时长均保留并提示，不能随意截断为完播。
- 当前样本有 42 条 255 边界记录、7,807 条观看超过视频时长记录。

逐行来源通过已有 JSON 字段 `source_row_ids` 保存，不另造 SQL 时间列：

```json
{
  "dataset": "vk_lsvd",
  "split": "train",
  "week": 0,
  "file": "subsamples/ur0.01_ir0.01/train/week_00.parquet",
  "row": 0,
  "context": {"open_comments": false, "click_on_author": false}
}
```

该 JSON 是结构示意，不是新增真实用户记录；实际 context 还保存入口、平台、agent 和已关联元数据。`row` 是从 0 开始的来源行号，不能当作事件时间。

VK 路径没有使用通用 `ingestion.normalize` 的缺时间顺序号回退。后续也不要让 VK 经过会生成 ordinal event_time 的路径，或把来源字典交给假定可哈希简单行号的旧合并逻辑。

## 6. 排序评估协议与研究结果

### 6.1 ShortVideo 固定协议

当前统一协议指纹：

```text
690793b0b1b3dfb9140023daf3fe8fa5aaa586f53fccf341892d58a6e9ad2005
```

规则由 [evaluation.py](E:/codex/短视频系统2.0/demo_2/backend/app/evaluation.py) 和保存的研究协议共同定义：

- 按全局不同精确时间点 70/15/15 划分，相同时间点不跨分区。
- 当前 train 66,475、valid 15,034、test 12,877 行。
- 候选为训练期全部曝光视频，当前 40,624 个；测试候选不采样负例。
- 相关标签：`watch_time > 3` 秒，或者明确已知的点赞 true。
- 暖用户至少有 2 个不同的训练相关视频。
- validation/test 都过滤全部训练已曝光视频，不吸收 validation 反馈重新训练或扩展历史。
- 评价每位合格用户的全部不同新相关目标；不是随意取最后一个目标。
- 用户宏平均 Recall；二元 NDCG 的理想长度为 `min(K,目标数)`；coverage 的分母为完整训练目录。
- 当前测试 488 位合格用户、2,902 个目标对。正式研究固定 Top10。
- 保留低支持、冷用户/冷视频、已见目标等排除量，不能悄悄改变分母。

若以后研究需要新标签、时长口径、冷启动候选或划分方式，应形成新协议/配方与新结果，不能修改旧指纹后继续沿用旧成绩。

### 6.2 五项注册研究

清单中的执行源码、文件大小与哈希是复现依据。当前 5 项均有已保存产物：

| 研究 | ID | manifest SHA256 |
|---|---|---|
| 固定目标消融 | `e9b6ad524d3f497cad01bab1ef5253f1` | `3c3f0e5d96006d2d60d5bd4624a5bd9493a23627a85e3cfbc43acf27a48406e3` |
| 匹配正例/支持度 | `42c575f51dc34c559f9257babea29e08` | `73d05ca8fa49065373a1f028ca5d38b7f3dd90cc364ac2a4d707d633e6efedf9` |
| 多样性重排 | `f8cf213fb0b9480dabaf6fa2c343c79e` | `866b0023b779ff8999aedcfab26c32f45ae6bb2a0245ae0f32467566b9d217ef` |
| 分组稳健性 | `f7da01c37cdf482ab5475233b2a55ad0` | `eb314c4c33ff5a66ec2fce24a619a11774811ac81efd0f618ee6ca2cfe62096f` |
| VK 官方划分基线 | `6e773d08642649328d7fd00321b93129` | `8f9ea6ab6861151098ee39495ededf2436534479a00bd87ce4f95f909b37df63` |

研究总目录：[backend/data/studies](E:/codex/短视频系统2.0/demo_2/backend/data/studies)。模型产物总目录：[backend/data/experiments](E:/codex/短视频系统2.0/demo_2/backend/data/experiments)。

25 条 `model_experiment` 中，20 条有完整产物支持，5 条为历史记录。不要为旧记录伪造缺失文件或把它们当作已完整复核的当前基准。

### 6.3 研究结论的边界

- BPR/时长校准、多样性及分组研究是对固定本地样本的探索性实验，不能声称提出新 SOTA 或已获得线上提升。
- 匹配正例研究使用三个种子的联合随机实现，不能把“掩码随机性”和“优化器随机性”解释成已被完全独立分离。
- 多样性强度 λ 的验证网格为 0/.1/.2/.3/.5，以验证 NDCG 至少保留基准 95% 为约束选择多样性目标，λ=0 必须保留原始列表；验证约束不保证测试也保留 95%。
- 分组研究复用固定列表，时长目标子集中的用户可重叠，不能把多种组或种子重复当作独立用户扩大样本量。样本少于 30、零命中、空组和退化区间均需提示。
- 旧研究中关键收益差值的置信区间跨零，不能因为点估计更高就宣称稳定提升；稳健性报告的 66 个非空分组区间也均包含零。
- LightGBM 早期样本实验是行为预测，AUC/LogLoss 与 Top-K Recall/NDCG 分开；早期 16,001 事件样本的 AUC 约 0.6743 不是当前 cohort 或全数据集结论。

### 6.4 VK 官方划分基线

VK 使用独立的项目评估协议，不等同于完整复刻官方挑战赛协议：

```text
protocol_fingerprint:
f1e74aa7910d8c367ab9b60b8dee5322eb7b3da0c18eeccfcda06a700c3c5159

recipe_fingerprint:
407c8683a614c0824bb235fce74861c37564fdf83207a1c3178e1c5e09070de5

formal job:
0fc4eda293e0468181814eab38424f7e
```

规则：train=week00–24、validation=25、test=26；始终保留 NULL 精确时间。训练目录、已见过滤、暖用户和相关标签规则明确冻结。Popularity 按不同相关训练用户数计数；ItemKNN 使用无顺序的二元用户—视频余弦相似度，不使用“最近 50 个”时间截断。

Top10 固定，近邻数 20/50/100 仅根据 validation NDCG 选择，精确同分取更小近邻数；选中 **20**。两模型各报告一次最终测试结果。该正式任务已完成，不需为了展示进度重新提交。

| 项目 | 数量 |
|---|---:|
| 训练行 / 暖用户 / 完整候选目录 | 39,558 / 857 / 15,685 |
| validation 合格用户 / 目标对 | 303 / 808 |
| test 合格用户 / 目标对 | 288 / 666 |
| test 正相关行 | 1,318 |
| test 非暖用户排除 / 训练目录外视频排除 | 20 / 632 |

| 模型 | Recall@10 | NDCG@10 | 目录覆盖率 |
|---|---:|---:|---:|
| Popularity | 0.0011574074074074073 | 0.00047101379664044366 | 0.0014663691424928276 |
| ItemKNN，20 | 0.008101851851851851 | 0.005717104221411094 | 0.08549569652534268 |

上述数值为比例，不是百分数。ItemKNN−Popularity 的配对差值：

- Recall 差值 `0.006944444444444444`，95% CI `[-0.0005787037037037036, 0.01678240740740741]`。
- NDCG 差值 `0.00524609042477065`，95% CI `[-0.000037160163289522085, 0.013978779795438191]`。

两项区间均包含零。独立脚本重新构建了全部 1,788 个排名及目标/指标/区间，最大数值误差约 `1.7347e-18`。不能声称有稳定收益、跨平台泛化或线上 CTR 提升。

VK 的旧精确时间实验、通用 BPR 和逐用户推荐演示仍受能力限制；新增基线入口没有取消这些限制。

## 7. 代码结构与修改入口

| 位置 | 职责与接手建议 |
|---|---|
| [backend/app/main.py](E:/codex/短视频系统2.0/demo_2/backend/app/main.py) | FastAPI 应用、通用分析/查询/报表接口、健康状态和路由注册；避免继续堆入大型专题实现 |
| [backend/app/storage.py](E:/codex/短视频系统2.0/demo_2/backend/app/storage.py) | 七表 SQLAlchemy 模型、迁移、SQLite/MySQL 类型约束 |
| [backend/app/ingestion.py](E:/codex/短视频系统2.0/demo_2/backend/app/ingestion.py) | 通用输入规范化、来源固定路径和有界导入；缺精确时间的回退不适用于 VK |
| [backend/app/source_recovery.py](E:/codex/短视频系统2.0/demo_2/backend/app/source_recovery.py) | ShortVideo 物理行恢复与隔离 |
| [backend/app/event_schema.py](E:/codex/短视频系统2.0/demo_2/backend/app/event_schema.py) | 完整行为字段、JSON 分类/来源路径、已知反馈、保守事件合并 |
| [backend/app/pipeline.py](E:/codex/短视频系统2.0/demo_2/backend/app/pipeline.py) | 不可变 CSV/manifest、用户 cohort、版本保存和恢复 |
| [backend/app/analytics.py](E:/codex/短视频系统2.0/demo_2/backend/app/analytics.py) | 当前统计口径；多标签统计需要先检查其已有过滤与聚合行为 |
| [backend/app/evaluation.py](E:/codex/短视频系统2.0/demo_2/backend/app/evaluation.py) | ShortVideo 冻结排序协议与指标数学 |
| [backend/app/recommendation.py](E:/codex/短视频系统2.0/demo_2/backend/app/recommendation.py) | 原有模型、快照绑定与训练/推荐流程 |
| [backend/app/experiment_jobs.py](E:/codex/短视频系统2.0/demo_2/backend/app/experiment_jobs.py) | 后台任务、取消与类型分派 |
| [backend/app/experiment_artifacts.py](E:/codex/短视频系统2.0/demo_2/backend/app/experiment_artifacts.py) | 模型产物来源与校验 |
| [backend/app/vk_ingestion.py](E:/codex/短视频系统2.0/demo_2/backend/app/vk_ingestion.py) | VK 官方来源、metadata 关联、用户 cohort 和 NULL 时间 |
| [backend/app/vk_evaluation.py](E:/codex/短视频系统2.0/demo_2/backend/app/vk_evaluation.py) | VK 官方周次协议与目标 |
| [backend/app/vk_rankers.py](E:/codex/短视频系统2.0/demo_2/backend/app/vk_rankers.py) | VK 无顺序 Popularity/ItemKNN 数学 |
| [backend/app/vk_benchmark.py](E:/codex/短视频系统2.0/demo_2/backend/app/vk_benchmark.py) | VK 配方、产物、缓存、报告、独立凭证 |
| [backend/app/vk_routes.py](E:/codex/短视频系统2.0/demo_2/backend/app/vk_routes.py) | VK 独立 API 和研究类型隔离 |
| [backend/app/gemini_source.py](E:/codex/短视频系统2.0/demo_2/backend/app/gemini_source.py) | 三文件目录、离线审计、元信息和当前版本来源绑定 |
| [backend/app/mysql_json.py](E:/codex/短视频系统2.0/demo_2/backend/app/mysql_json.py) | MySQL 原生 JSON 数字精度保护，勿绕过 |
| [backend/app/database_transfer.py](E:/codex/短视频系统2.0/demo_2/backend/app/database_transfer.py) | 七表逻辑备份恢复与精确类型比较 |
| [frontend/src/pages](E:/codex/短视频系统2.0/demo_2/frontend/src/pages) | Overview/Data/Behaviors/Users/Experiments/Bias/Reports 七页 |
| [frontend/src/components](E:/codex/短视频系统2.0/demo_2/frontend/src/components) | GeminiSource、RecoveryPanel、CohortImport、VkImport、VkBenchmark、各研究面板等 |
| [frontend/src/store.js](E:/codex/短视频系统2.0/demo_2/frontend/src/store.js) | 全局数据源、筛选、查询状态和请求竞争保护 |
| [frontend/src/quality.js](E:/codex/短视频系统2.0/demo_2/frontend/src/quality.js) | 来源质量、采样和去重说明；避免散落的猜测分支 |
| [research](E:/codex/短视频系统2.0/demo_2/research) | 原模型/校准/匹配/多样性/稳健性数学与可选研究入口 |
| [scripts](E:/codex/短视频系统2.0/demo_2/scripts) | 独立复核、验收、MySQL 生命周期与备份工具 |

数据库字段 `known_fields` 区分“明确未发生”和“来源没有提供”；不能将未知值静默补 false。`category_ids/category_paths/root_ids` 保存完整分类关系，`source_row_ids` 保存来源，`raw_p_date/raw_p_hour/raw_click` 保存原始口径。

## 8. 数据库与运行方式

### 8.1 七表状态

交接时 SQLite 状态如下；后续用户操作可能增加任务、导出或实验记录，变化需有实际原因：

| 表 | 行数 | 内容 |
|---|---:|---|
| dataset_info | 2 | 两个数据源的当前版本、能力与质量 |
| behavior_log | 137,544 | 94,386 ShortVideo + 43,158 VK |
| model_experiment | 25 | 已有模型实验 |
| research_study | 5 | 四项 ShortVideo + 一项 VK |
| dataset_version | 3 | 两个 ShortVideo 版本 + 一个 VK 版本 |
| experiment_job | 1 | 已完成 VK 基线任务 |
| report_record | 9 | SQLite 历史导出记录 |

MySQL 六张业务/任务表与 SQLite 一致，`report_record` 历史独立，目前为 11 行；不要为了让两库导出历史完全一致而覆盖其中一边。

### 8.2 默认 SQLite 工作台

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2'
.\start.cmd -NoBrowser
```

网页：[http://127.0.0.1:8000](http://127.0.0.1:8000)；数据管理：[http://127.0.0.1:8000/#data](http://127.0.0.1:8000/#data)；接口文档：[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)。

已有依赖无需重复 setup。缺依赖时才执行 `setup.cmd`。停止用 `stop.cmd`，换端口用 `start.cmd -Port 8010 -NoBrowser`。

PowerShell 如提示禁止运行脚本，通常不是管理员权限问题。CMD 入口只对其启动的子 PowerShell 设置执行参数，不改系统全局策略；也可运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -NoBrowser
```

不要把关闭全局执行策略或长期用管理员终端作为默认解决方案；组织策略仍需遵守。

### 8.3 MySQL 工作台

已有独立 MySQL 8.4.11 实例，loopback **3337**；项目演示应用端口 **8011**。原有 MySQL84/3306 不受项目启停控制，不要覆盖配置、迁移或停止该系统实例。

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2'
.\mysql-start.cmd
.\mysql-demo.cmd start --no-browser
```

网页：[http://127.0.0.1:8011](http://127.0.0.1:8011)。停止应用用 `mysql-demo.cmd stop`；停止项目私有 MySQL 用 `mysql-stop.cmd`。必要时先看 [MySQL 指南](E:/codex/短视频系统2.0/demo_2/docs/mysql-guide.md)，不要猜参数。

两套服务有独立运行记录：

- `E:\codex\短视频系统2.0\demo_2\.runtime\server.json`
- `E:\codex\短视频系统2.0\demo_2\.runtime\server-mysql.json`

启动器验证 root/profile、服务标识、实例 ID、PID、启动时间和可执行文件。不要依赖本文记录旧 PID，也不要强杀不属于项目的进程。同版本启动会复用已运行服务；代码变更后如版本未变，必须用所属 profile 正常停止再启动。

私有配置和凭据位于 `E:\codex\短视频系统2.0\demo_2\.runtime\mysql-local`，程序通过 `scripts/mysql_local.py` 消费。**不要打印、复制到聊天、提交或写入交接书中的密码/完整连接 URL。** 代理沙箱不能读取当前 Windows 用户的私有凭据时，应使用平台正常的受审工具执行方式；这是主机账户/沙箱边界，不等同于要求用户提升 Windows 管理员权限。

私有 MySQL 为处理中文路径还使用一个 ASCII junction：

```text
C:\Users\26766\.codex\visualizations\2026\11\12\01a1d028-08a8-7781-96ed-03045afa8c91\pulselens-mysql-local
```

实际数据仍在项目 `.runtime/mysql-local`。不要对该 junction 或计算出的父路径递归删除。TLS 使用 CA 核验，但 hostname 核验关闭，不能把本地配置描述成完整的生产级身份验证方案。

### 8.4 MySQL 精度问题已修复，不能回退

1. MySQL FLOAT 为 binary32，曾使 93,653 个曝光时间改变、最大偏差 64 秒。9 个连续数值列使用 MySQL DOUBLE 变体；不能改回 FLOAT。
2. MySQL 原生 JSON 数字解析曾使部分已保存 float 发生 1 ULP 差异。`mysql_json.configure(engine)` 用 SQL DOUBLE 数值叶子构造原生 JSON，保留精确往返；不能把数值改成字符串来掩盖误差。
3. 转移逻辑区分 SQL NULL 和 JSON null，保留 bool、Unicode、浮点位模式和主键顺序。
4. JSON hook 只支持明确验证过的写入形态，未支持形态应拒绝，不能静默降级。
5. 恢复先验证整个归档、结构和类型，再写入专用空目标；DML 为一事务，不宣称 DDL 可以原子回滚。

七表备份不包含外部 CSV、模型、研究文件和原始数据；迁移/备份必须另外保存这些目录。

## 9. 当前验证证据与常用命令

### 9.1 1.10 已完成的验证

| 验证 | 结果 |
|---|---|
| 后端完整回归 | 234 通过，1 项 POSIX 专用测试跳过 |
| 下载接口最终补充复核 | 7 项相关后端测试通过 |
| 前端 | 72 通过，构建通过 |
| scripts unittest | 41 通过 |
| Windows 启动/停止身份检查 | 17 / 12 通过 |
| SQLite 在线只读验收 | 19 项通过 |
| 固定清单离线验收 | 3 项通过 |
| MySQL 在线 API 与只读核验 | 13 项通过；前后七表不变 |
| Gemini 独立全量复核 | 4,083,546 条恢复行、5 项来源 SHA256、分类与字典差异一致 |
| 浏览器 | 桌面、390px 手机、检索/空结果、数据源隔离、MySQL 刷新、实际 JSON 下载通过 |
| 历史保留 | 93 项不可变文件字节不变；七张 SQLite 表与 1.9 最终交付一致 |

234 项完整后端回归是在目录功能实现后执行，最终直接下载接口变更另以 7 项相关测试复核。此前研究算法的全部训练没有在 1.10 重跑。

### 9.2 开发测试命令

在项目根目录：

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2'
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe -m unittest discover -s scripts/tests -p 'test_*.py'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/tests/test_launcher.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/tests/test_stop_profiles.ps1
```

前端：

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2\frontend'
npm test
npm run build
```

验收当前已经冻结的版本：

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2'
.\check.cmd
.\check.cmd --offline
.\check-mysql.cmd
```

若要保留旧验证结果，使用明确的新输出名：

```powershell
.\.venv\Scripts\python.exe scripts/verify_acceptance.py --output .runtime/acceptance-new-chat.json
.\.venv\Scripts\python.exe scripts/verify_acceptance.py --offline --output .runtime/acceptance-offline-new-chat.json
.\.venv\Scripts\python.exe scripts/verify_mysql.py --output .runtime/mysql-reports/new-chat.json
```

MySQL 验证输出路径仅允许 docs 或 `.runtime/mysql-reports`；不要输出到 `.runtime` 根目录、源码、配置或数据库目录。独立核验是只读工作的主要入口，不要通过重新提交训练任务来“验收”。

### 9.3 独立研究核验器

在 [scripts 目录](E:/codex/短视频系统2.0/demo_2/scripts) 已有：`verify_evaluation.py`、`verify_ablation.py`、`verify_matched.py`、`verify_diversity.py`、`verify_robustness.py`、`verify_vk_source.py`、`verify_vk_benchmark.py`、`verify_recovery.py`、`verify_gemini.py`。

运行前看各自 `--help` 和对应指南，输出到新文件，不要覆盖已发布证据。历史核验应读取当时嵌入的执行源码，当前源码不同不意味着旧产物可以被自动重写。

## 10. 固定交付清单与保护要求

当前 [release-baseline.json](E:/codex/短视频系统2.0/demo_2/docs/release-baseline.json)：

```text
version: 1.10.0
files: 399
bytes: 332588147
sha256: 9fdfffdc2c4cfbcf4871fc299dbfaae7b27acc24e50efb3b47665d3914a40e5c
```

当前最终 [发布证明](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-release-verification.json) SHA256：

```text
81b3a99033145fca4084635fcd86a5a325b26b8ce5e969948551be1c7d97f3e5
```

上一个已接受的 1.9 清单保存在 `E:\codex\短视频系统2.0\demo_2\.runtime\release-baseline-1.9-accepted.json`，SHA256 为：

```text
77a827db7c08fefd6f128c2c6db859271a71b1c6142e68747e4904e060918e2b
```

不要把更早的 1.9 首个候选清单 `58c0f5...` 当作最终版：它曾被在线验收正确拒绝，原因是 VK 列表接口漏出注册 manifest SHA256；后续修复并重新冻结，未重训模型。

继续开发必须保护：

- 原始来源文件、全量恢复/隔离文件、已有版本 CSV/manifest、模型和研究产物。
- 既有 `research` 数学源码、`evaluation.py`、`recommendation.py`、`robustness_report.py` 等与历史产物绑定的实现。
- 历史实验的标签、训练/验证/测试划分、候选目录、目标集合、分母、种子、协议指纹和环境记录。
- 既有数据库记录，尤其避免重置为空库、重跑前缀导入或覆盖历史来源。

新特性会使旧清单中的源码/构建哈希变化，这是应被发现的变更。**禁止为消除验收失败自动刷新旧清单。** 正确流程是：

1. 先保存现有清单与七表逻辑摘要；注意验收库的 `RELEASE_TABLES` 只覆盖 5 个固定业务表，完整前后不变检查应使用 `TABLES` 的 7 张表。
2. 明确新增范围，完成代码、必要测试、审查和浏览器验证。
3. 研究变更在实际拟合前冻结新配方与执行源码；旧研究不覆盖。
4. 新建下一版本候选清单和新验证输出，旧清单保留。
5. 候选在线/离线验收通过后再发布新的固定清单，最终证明不纳入自己的输入集合，避免自校验循环。

`E:\codex\短视频系统2.0\demo_2\.runtime\freeze_release_1_10.py` 是本次一次性清单生成脚本的参考，拒绝覆盖已存在候选。不能原样反复运行，也不应将其当作自动修复命令。

本文和新对话提示词是 **1.10 交付后的补充交接文件，未加入上述 399 文件的冻结清单**。因此不需要为了写交接书改动现有基准；下一次正式发布可审查后纳入。

## 11. 下一阶段建议：先做可验证的数据分析改进

### 11.1 第一优先：多标签/多分类统计

这是当前最贴合毕业设计的继续方向：完整分类关系已经保存在事件中，当前主分类图仍按事件计一次，需要补充明确的多标签口径。建议在现有分析之外增加模式，保持原主分类统计默认行为。

建议实现内容：

1. 从当前已激活的 ShortVideo 事件快照/过滤结果读取 `root_ids` 或明确选定层级的分类集合，不再读取原始展开 CSV 重复计数。
2. 每事件分类先去重；明确根分类和细分类的层级，不能将祖先、父级、子级混进同一分母。
3. 同时展示“涉及该类的不同事件数”和“每事件 1/m 分摊后的贡献”，前者合计可能超过事件数，后者应守恒。
4. 没有可确认分类的事件归入未知桶；不能为了得到漂亮覆盖率丢弃未知事件。
5. 点赞/评论等指标按 `known_fields` 区分已知/未知；若新增分摊率，分子与已知反馈分母使用同一权重，并公开定义。
6. 图、表、CSV/Excel 导出使用同一数据源、版本、时间/类别筛选和聚合函数，导出写明统计模式、层级和分母。
7. VK 缺少内容分类，该功能应显示能力边界或返回明确不支持，不能用平台/入口字段代替内容分类。

建议的关键验收：多分类、重复分类、空分类、未知 ID、混合层级、未知反馈、空筛选结果；对每事件权重合计与过滤后事件总量做独立核对，图表/表格/导出一致，旧统计与所有已有实验不变。

可以在“数据管理”说明数据来源，在“行为探索”或“分析概览”承载新统计，按当前界面结构作合理取舍，不需要再次向用户询问普通可逆的布局选择。

该方向的创新价值是可追溯、分母明确、多标签不虚增的分析方法与系统实现，不能包装成新的推荐算法。

### 11.2 第二优先：全量 Parquet 分析层

目前全量恢复 CSV 约 1.42GB，在线库仍是有界 cohort。适合新增独立的、可复核的 Parquet 分区数据层，用于更大范围的离线统计，而不是把全部来源一次性塞进在线数据库。

建议边界：

- 原始、重建展开行、去重事件和在线样本分别标识，不能把展开行数当独立曝光。
- 分区版本绑定源文件、恢复清单、schema、配方与哈希，保留行号/字节位置和隔离来源。
- 日期分区须明确使用哪个时间字段和时区；`raw_p_date/raw_p_hour` 与 epoch 冲突保留，不静默改写。
- 分块转换和查询，保留有界内存；候选 DuckDB/Polars 等依赖在引入前查官方资料并核对当前环境兼容性。
- 用已有 cohort 做查询对照，证明相同事件、统计、已知反馈和分母一致，再扩展全源范围。
- 作为新分析版本/查询后端接入，旧实验继续绑定原不可变快照。

当前尚未实现这个分析层，也没有全量在线导入。

### 11.3 第三优先：一个深度或内容基线及冷启动研究

在前两项稳定后，可挑一个成熟、适合数据能力的模型，先小规模真实运行，再扩展。优先一个完整、可复核的对照，不要一次堆入多种模型。

- VK 没有精确时间，当前历史按无序集合使用。不要为了使用序列模型直接把来源行号转成秒级时间；官方行内顺序的利用需要单独定义并核查跨文件/用户序列条件。
- 训练只看 train，超参数/早停只看 validation，test 最后评价；训练前冻结配方、依赖、源码与目标。
- 复用可比较的候选和目标时才能作配对对照；若引入新视频内容召回或冷启动目标，必须另立协议并公开新分母。
- 冷用户、冷视频、长短视频和低活跃用户可以单列，但不能让目标缺失悄悄变成冷启动高分。
- 控制 CPU/GPU/内存/训练次数，遵守用户后续明确的资源约束；不要为了界面按钮验证重复运行整套研究。
- 保存真实模型、逐用户排名、独立复核、配对区间和局限；没有稳定证据时直接报告不确定性。

### 11.4 论文与答辩材料

可继续补需求—功能—测试对应表、数据库设计、数据质量案例、多标签统计案例、跨来源能力差异和实验局限章节。已有 [交付索引](E:/codex/短视频系统2.0/demo_2/docs/delivery-index.md)、[答辩指南](E:/codex/短视频系统2.0/demo_2/docs/defense-guide.md) 和 [论文实验 HTML 报告](E:/codex/短视频系统2.0/demo_2/docs/thesis-experiment-report.html)。

旧答辩/设计文档可能写着 1.6/1.8 的当时状态，新材料优先按当前发布证明更新事实，不覆盖历史证据。

## 12. 已踩过的坑与避免重复的方法

| 问题 | 正确处理 |
|---|---|
| PowerShell 脚本被禁止执行 | 优先用 CMD 入口或子进程 ExecutionPolicy 参数，不误判为必须管理员权限 |
| 当前目录不对 | 先进入 demo_2；规划目录也在 demo_2 下 |
| 误用旧路径/文件名 | 先 `rg --files` 或列目录；停止测试实际叫 `test_stop_profiles.ps1` |
| 旧 CSV 解析记录数与物理行不一致 | 以保守恢复与独立结构核验解释，不能把跨行吞日志后的数量当事件数 |
| 把展开行都当曝光 | 先按经过验证的事件规则合并，保留冲突/隔离，公开统计单位 |
| 缺失反馈当 false | 使用 known_fields，已知分母与未知量分开 |
| 观看超过 duration | 保留重播/上界可能性，近似完播不等于真实完播或 CTR |
| VK 使用通用精确时间流程 | 使用独立 official week 路径，event_time 保持 NULL |
| 同名“研究”混入旧列表/缓存 | 按 schema/类型精确分派，不只排除某一个新类型；缓存需绑定配方、源码、环境与快照 |
| 保存研究时源码正在变化 | 在运行前冻结实际执行源码，避免磁盘新文件绑定旧执行结果 |
| MySQL 数值回写不一致 | 保留 DOUBLE 与原生 JSON 精度保护，不能放宽哈希或偷偷舍入 |
| MySQL 输出目录被工具拒绝 | 使用 `.runtime/mysql-reports` 或未被固定清单保护的 docs 新文件 |
| 日常 GET 被误认绝对无副作用 | versions 可能保存/注册快照，通用 reports/export 会追加导出记录；验收前后比对七表 |
| 读取运行记录中文路径乱码 | PowerShell `Get-Content -Encoding UTF8`，写入使用明确 UTF-8；已有启动器已修复 |
| 启动后看不到源码更新 | 同版本可能复用旧进程，按正确 profile 正常重启；前端修改后构建并刷新浏览器 |
| 小文件显示 0 MB | 使用 KiB/MiB；当前已修复 |
| 浏览器截图和 DOM 短暂不一致 | 等稳定状态，再在下一次观察保存截图；不要用刚导航/缩放时的瞬间画面判断产品故障 |
| 手机初次测得横向溢出 | 视口变更后重新观察稳定布局；最终 width390、页面scrollWidth375，表格只在自己的容器内滚动 |
| 浏览器截图文件格式 | CUA 输出 JPEG，用 .jpg；本环境 fullPage 截图曾不支持，getScreenshot 正常 |
| 浏览器下载等待过久 | 不反复用阻塞的 download event；目录有直接 attachment 链接，可用已记录 href 对应的 downloadMedia 并核验保存内容 |
| 修改发布清单使检查变绿 | 不这样处理；先审查真实变更，再建立新版本候选与验收 |
| 协议/分母改变却沿用成绩 | 生成新协议和新产物，旧结果保留 |

自动化浏览器工具若在新对话可用，应先读取其当前文档。实际 UI 交互、截图、视口恢复与临时标签清理按工具规范执行。不要依赖旧对话的 JavaScript 变量、标签 ID、会话 ID 或临时进程 PID。

## 13. 证据和文档快速索引

| 优先用途 | 文件 |
|---|---|
| 当前完整状态与验证 | [gemini-catalog-release-verification.json](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-release-verification.json) |
| Gemini 处理方式 | [gemini-data-guide.md](E:/codex/短视频系统2.0/demo_2/docs/gemini-data-guide.md) |
| Gemini 独立全量核验 | [gemini-catalog-independent-verification.json](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-independent-verification.json) |
| Gemini 新功能审查/验证 | [gemini-catalog-review.md](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-review.md)、[gemini-catalog-verification.md](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-verification.md) |
| 原始问题与恢复规则 | [source-recovery.md](E:/codex/短视频系统2.0/demo_2/docs/source-recovery.md) |
| VK 文件与行为语义 | [vk-dataset-guide.md](E:/codex/短视频系统2.0/demo_2/docs/vk-dataset-guide.md) |
| VK 模型、指标与局限 | [vk-benchmark-guide.md](E:/codex/短视频系统2.0/demo_2/docs/vk-benchmark-guide.md) |
| VK 独立排名重建 | [vk-benchmark-independent-verification.json](E:/codex/短视频系统2.0/demo_2/docs/vk-benchmark-independent-verification.json) |
| MySQL 运行与备份 | [mysql-guide.md](E:/codex/短视频系统2.0/demo_2/docs/mysql-guide.md)、[mysql-design.md](E:/codex/短视频系统2.0/demo_2/docs/mysql-design.md) |
| 系统总体设计 | [system-design.md](E:/codex/短视频系统2.0/demo_2/docs/system-design.md)，结合当前代码与最新证明阅读 |
| 既有研究入口与可选框架边界 | [research/README.md](E:/codex/短视频系统2.0/demo_2/research/README.md) |
| 后续路线历史记录 | [next-stage-roadmap.md](E:/codex/短视频系统2.0/demo_2/docs/next-stage-roadmap.md)，最新优先级以本文第11节为准 |
| 最初参考对话摘要 | [reference-conversation.md](E:/codex/短视频系统2.0/demo_2/docs/reference-conversation.md) |
| 新对话可复制提示词 | [NEW_CHAT_PROMPT.md](E:/codex/短视频系统2.0/demo_2/docs/NEW_CHAT_PROMPT.md) |

最新浏览器截图：[桌面](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-desktop.jpg)、[手机](E:/codex/短视频系统2.0/demo_2/docs/gemini-catalog-mobile.jpg)。当前源码和运行数据比历史截图/早期路线中的“尚未实现”描述更权威。

## 14. 新对话的工作方式

用户习惯用“继续”“继续下一阶段”推进，已经授权在本地项目中做必要的可逆实现、检查和修复。应先恢复状态再执行合理的下一项，不能反复停在计划或为普通实现选择重复请求确认；涉及新的外部发布、破坏性操作或明确资源/权限边界时仍遵守新对话的实际指令。

沟通用中文，简短报告学到了什么、改了什么、怎么验证、边界是什么；开发期间持续给进度。保持文档规划和必要代码审查，按当前会话规则决定工具/技能/代理使用；本次交接和最近一阶段未使用子代理。

新的工作建议从第11.1节开始，做成一个完整可验收阶段：设计明确统计口径 → 复用当前数据与过滤 → 后端/前端/导出一致 → 独立计数和必要回归 → 浏览器核对 → 保护历史结果 → 新版本候选验收。无需重做已完成的 Gemini 原件恢复、VK 文件核验或五项已有研究。
