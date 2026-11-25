# PulseLens 项目交接 1.21.0

交接日期为 2026 年 11 月 21 日。PulseLens（脉镜）是毕业设计《基于短视频用户行为日志的推荐效果数据分析系统设计与实现》的可运行工程。实际项目根目录为 `E:\codex\短视频系统2.0\demo_2`。当前已验收版本为 **1.21.0**，默认 SQLite 工作台在 `127.0.0.1:8000`。接手时从现有工程和冻结结果继续开发。

## 启动与验收

已有项目虚拟环境 `.venv` 和构建产物 `frontend/dist` 时，从项目根目录启动。以下验收命令把结果另存到 `.runtime`，便于和发布记录对照。

```powershell
Set-Location -LiteralPath 'E:\codex\短视频系统2.0\demo_2'
.\start.cmd -NoBrowser
Invoke-RestMethod http://127.0.0.1:8000/api/health |
    Select-Object status, version, database
.\check.cmd --output .runtime/handoff-live-recheck.json
.\check.cmd --offline --output .runtime/handoff-offline-recheck.json
```

预期健康响应为 `ok`、`1.21.0`、`sqlite`。依赖缺失时使用 `setup.cmd`。需要停止时使用 `stop.cmd`，由脚本核对进程归属。MySQL 曾在私有 `3337` 和工作台 `8011` 上实测，1.21.0 验收使用默认 SQLite。需要使用 MySQL 时，先按历史指南核对该项目的独立实例、连接设置和样本版本，原有 `3306` 属于独立环境。参考 [MySQL 启停和恢复指南](mysql-guide.md)。

| 恢复上下文时读取 | 用途 |
| --- | --- |
| [README](../README.md) 顶部的 1.21 更新 | 当前工作台入口与项目概况 |
| [冻结发布清单](release-baseline.json) | 532 份文件、数据表逻辑摘要和研究版本 |
| [实施计划](../.planning/2026-11-12-pulselens/task_plan.md)、[进度](../.planning/2026-11-12-pulselens/progress.md)、[发现](../.planning/2026-11-12-pulselens/findings.md) | 以最后完成的 Phase 30 和实际验收为准 |
| [发布在线验收](../.runtime/workspace-links-acceptance-live.json)、[离线验收](../.runtime/workspace-links-acceptance-offline.json)、[浏览器验证](../.runtime/workspace-links-browser.json) | 25 项在线、3 项离线。Chrome 验证 1,440、390 和 320 像素、明暗主题、链接和浏览器历史 |

发布清单 SHA256 为 `b662100f132e8b9da5871ee1e617b1b7f06c9e61dc7c9638526657cc8db926b5`。发布时 79 项前端测试和生产构建通过，311 项 Python 测试通过、1 项跳过，17 项启动归属检查通过。`PROJECT_HANDOFF_2026-11-16.md` 和 `NEW_CHAT_PROMPT.md` 记录的是 **1.10.0**，适合回查历史。新对话使用本文末尾的提示词。

## 当前数据与口径

样本规模来自默认 SQLite 的 `/api/datasets`。各平台有独立的用户和视频 ID，按来源分别分析和报告。

| 数据源 | 当前版本 | 观测、用户、视频 | 能力和限制 |
| --- | --- | --- | --- |
| 清华 ShortVideo `shortvideo` | `v2-94db86a7e0a9738b389eb196` | 94,386 个事件，1,000 人，53,809 个视频 | 有分类层级、标题与行为标记。原 CSV 经保守恢复，仍待上游核验。`click` 语义和完整曝光分母待确认。 [数据指南](gemini-data-guide.md) |
| VK-LSVD `vk_lsvd` | `v2-eb544ef0f5c5a29653f014b4` | 43,158 条观测，1,000 人，16,575 个视频 | 有官方周次和零基来源行。缺少内容分类与秒级曝光时间，画像展示视频 ID、匿名作者和观看时长等可观察字段。 [数据指南](vk-dataset-guide.md) |
| 快手 KuaiRand-Pure `kuairand_pure` | `v2-90042fc3133749260725472c` | 96,687 条观测，1,000 人，7,544 个视频 | 常规推荐 52,608 条，随机曝光 44,079 条。官方发布字节已核对，分类是发布方模型预测，保留置信度。 [数据指南](kuairand-guide.md) |

原始数据位于 `E:\codex\短视频系统2.0\数据集\Gemini_job`。ShortVideo 使用 `interaction_filtered.csv`，`categories_cn_en.csv` 和 `字段描述.xlsx` 分别提供分类与字段口径。VK 数据在 `VK-LSVD`。快手三份文件位于 `KuaiRand-Pure` 子目录，分别为 `KuaiRand-Pure.tar.gz`、`kuairand_video_categories.csv` 和 `kuairand_video_captions.csv`。

日常概览的有效观看按观看严格超过 3 秒计算，近似完播按观看比例和当前阈值计算。未知反馈与明确否定分别统计。研究任务的标签、候选和分母以各自冻结协议为准，跨来源的绝对排名分数分别解读。

## 已完成的研究与报告

| 范围 | 可复用的成果 |
| --- | --- |
| ShortVideo | 已有 Popularity、ItemKNN、BPR-MF 和固定目标消融、等量对照、多样性重排、分组稳健性研究。1.11 支持主分类之外的根分类覆盖与 `1/m` 分摊。1.12 新增独立全量 Parquet 层，包含 649,090 个清洗去重事件。1.13 新增训练期字符 TF-IDF，暖用户测试为 488 人，低历史诊断为 518 人。 [多分类](multicategory-guide.md) · [Parquet](parquet-guide.md) · [内容基线](content-guide.md) |
| VK-LSVD | 独立官方划分的 Popularity 和 ItemKNN，`week_00–24` 训练、`week_25` 验证选参、`week_26` 测试。测试 288 人、666 个目标。两项准确性差值区间均包含零。 [评估与凭证](vk-benchmark-guide.md) |
| KuaiRand-Pure | 1.15 至 1.17 完成分类画像、曝光分组、共同日期与逐日趋势。1.18 至 1.20 完成随机曝光排序、三组历史诊断和报告包。固定实验 `kr1-36dd0489ae0552c165f9e482` 评估 844 人、40,798 个用户–视频候选和 15,046 个有效观看目标。分类偏好加权相对视频观看率基线，NDCG@10 差值为 +0.406 个百分点，95% 配对区间为 −0.290 至 +1.074 个百分点。当前样本尚不足以确认稳定提升。 [评估与报告](kuairand-ranking-guide.md) |

快手报告提供 HTML 预览、离线 HTML 和 ZIP。ZIP 包含总体 CSV、分组 CSV、逐用户 CSV、原始实验凭证 ZIP 和 `checksums.json`。结果绑定冻结实验。1.21 把「查看研究报告」和「查看实验结果」接到同一数据集。刷新及浏览器前进、后退会恢复页面与数据集，页面载入该数据集当前登记的版本。临时日期、分类、周次和曝光方式仍在页面内设置。

演示入口按数据来源、实验、报告排列。 [快手数据管理](http://127.0.0.1:8000/#data?dataset=kuairand_pure) → [推荐实验室](http://127.0.0.1:8000/#experiments?dataset=kuairand_pure) → [报表中心](http://127.0.0.1:8000/#reports?dataset=kuairand_pure) · [三分钟演示稿](defense-guide.md#快手研究演示)

## 代码和证据位置

| 需要改动的区域 | 入口 |
| --- | --- |
| 前端应用框架、导航和全局筛选 | [App.vue](../frontend/src/App.vue)、[store.js](../frontend/src/store.js)、[workspace-route.js](../frontend/src/workspace-route.js) |
| 七页业务界面 | `frontend/src/pages/` 下的 `Overview.vue`、`Data.vue`、`Behaviors.vue`、`Users.vue`、`Experiments.vue`、`Bias.vue`、`Reports.vue` |
| 明暗主题、样式与图表 | [workspace.css](../frontend/src/workspace.css)、[style.css](../frontend/src/style.css)、[chart-theme.js](../frontend/src/chart-theme.js)、[界面设计说明](../frontend/DESIGN.md)。正式界面结合清透工作台的浅色阅读层级和深色研究台的紧凑布局。深色下拉和 VK 周次控件的样式在 `workspace.css`。 |
| 快手实验、历史分组、报告卡片 | [KuairandBenchmark.vue](../frontend/src/components/KuairandBenchmark.vue)、[KuairandHistory.vue](../frontend/src/components/KuairandHistory.vue)、[KuairandReport.vue](../frontend/src/components/KuairandReport.vue) |
| API、存储、快手报告 | [main.py](../backend/app/main.py)、[storage.py](../backend/app/storage.py)、[kuairand_routes.py](../backend/app/kuairand_routes.py)、[kuairand_report.py](../backend/app/kuairand_report.py) |
| 验收与回归 | [verify_acceptance.py](../scripts/verify_acceptance.py)，`frontend/tests/`、`backend/tests/` 和 `scripts/tests/`。相关命令为 `npm --prefix frontend test`、`npm --prefix frontend run build`、`.\.venv\Scripts\python.exe -m pytest backend/tests scripts/tests -q`。 |

迁移时需同时保留 `backend/data/` 下的 `pulselens.db`、`versions/`、`experiments/`、`studies/`、`analysis/`、`content-benchmarks/` 和 `kuairand-benchmarks/`，以及用于追溯的相邻原始数据目录。验收发现差异时先定位对应文件或数据表。后续正式发布需要在核对旧证据后生成候选清单并重新验收。通用 CSV 和 Excel 导出会登记报表记录，固定快手研究报告可通过只读预览和 ZIP 下载核对。

## 建议的下一项改进

优先把交付索引整理到 1.21.0。现有 `docs/delivery-index.md` 仍以 1.10 和双数据源为主，部分历史段落把已完成的 VK 排序列为待办。更新后应能从同一入口找到三套数据的当前版本、评估口径、报告或证据下载、答辩路径和备份恢复要求。以工作台、冻结清单和源专用指南核对状态、数字与链接，分别保留历史成果的时间和范围。

整理完成后，可以按论文或演示需要选择下一项工程或研究工作。若继续推荐算法实验，先固定数据版本、训练/验证/测试候选、主指标与可比较基线，再完成独立运行与证据登记。当前工作台提供离线证据，线上收益须另外验证。

## 粘贴到新对话的提示词

```text
请继续完善我的毕业设计项目 PulseLens，在现有工程上工作。
项目目录为 E:\codex\短视频系统2.0\demo_2。
先阅读 E:\codex\短视频系统2.0\demo_2\docs\PROJECT_HANDOFF_2026-11-21.md，再核对 README、docs\release-baseline.json 和 .planning\2026-11-12-pulselens 下的 Phase 30 记录。
交接基准是 1.21.0，默认 SQLite 工作台在 8000。先核对本机实际版本和三个数据源。以冻结清单确认数据及既有研究证据，以当前请求确定改动范围。
如果我没有指定其他优先事项，请先把 docs\delivery-index.md 更新到当前版本，梳理三个数据源、独立实验协议、报告下载、答辩入口与迁移步骤。检查实际链接和验收状态，再整理下一项改进。
请用中文简要报告完成内容、使用入口、验证结果和仍需处理的事项。
```
