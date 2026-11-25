# PulseLens 1.31.0 交付与论文材料索引

2026 年 11 月 24 日核对。默认工作台使用 SQLite，监听 `127.0.0.1:8000`。答辩可直接打开已保存的研究，按「数据来源 → 实验结果 → 研究报告」演示。[本机工作台](http://127.0.0.1:8000/) · [三分钟快手演示稿](defense-guide.md#快手研究演示) · [1.21 交接记录](PROJECT_HANDOFF_2026-11-21.md)

## 启动与验收

在 `E:\codex\短视频系统2.0\demo_2` 的 PowerShell 中运行以下命令。健康接口应返回 `ok / 1.31.0 / sqlite`，数据集接口应列出下表三行，状态均为 `ready`。[健康接口](http://127.0.0.1:8000/api/health) · [数据集接口](http://127.0.0.1:8000/api/datasets) · [API 文档](http://127.0.0.1:8000/docs)

```powershell
.\start.cmd -NoBrowser
Invoke-RestMethod http://127.0.0.1:8000/api/health | Select-Object status, version, database
(Invoke-RestMethod http://127.0.0.1:8000/api/datasets) | Select-Object id, version, rows, users, items, status
```

| 核对对象 | 判据与记录 |
| --- | --- |
| 1.31.0 排名贡献的配对比较 | 在同一批 646 人中，比较保留名次贡献与换入换出净贡献。按用户成对抽样复算 95% 区间，并核对报告下载。[比较口径](kuairand-ranking-guide.md#两种贡献的配对比较) · [当前清单](release-baseline.json) · [在线验收](../.runtime/entry-contrast-live.json) · [离线验收](../.runtime/entry-contrast-offline.json) · [浏览器验证](../.runtime/entry-contrast-browser.json) |
| 1.30.0 新视频入榜后的得分变化 | 对 646 位有新视频入榜的用户，按有效观看目标及实际名次分解 NDCG@10。逐人复核三项之和，并核对组内均差和对全体的贡献。[分解方法与结果](kuairand-ranking-guide.md#新视频入榜后的得分变化) · [1.30 清单](../.runtime/release-baseline-1.30-entry-components.json) · [在线验收](../.runtime/entry-components-live.json) · [离线验收](../.runtime/entry-components-offline.json) · [浏览器验证](../.runtime/entry-components-browser.json) |
| 1.29.0 快手 Top 10 榜单变化与收益 | 将 844 位用户按两张榜单分为三组，从候选标签复算升降、组内均差和对总体的贡献。[实验口径](kuairand-ranking-guide.md#top-10-榜单变化与收益) · [1.29 清单](../.runtime/release-baseline-1.29-ranking-changes.json) · [在线验收](../.runtime/ranking-changes-live.json) · [离线验收](../.runtime/ranking-changes-offline.json) · [浏览器验证](../.runtime/ranking-changes-browser.json) |
| 1.28.0 快手用户偏好打乱对照 | 复现冻结榜单后只更换组内偏好供体，比较本人得分与全部合格供体的期望。[实验口径](kuairand-ranking-guide.md#用户偏好打乱对照) · [独立复算](../.runtime/profile-shuffle-replay.json) · [1.28 清单](../.runtime/release-baseline-1.28-profile-shuffle.json) · [在线验收](../.runtime/profile-shuffle-live.json) · [离线验收](../.runtime/profile-shuffle-offline.json) · [浏览器验证](../.runtime/profile-shuffle-browser.json) |
| 1.27.0 快手候选规模组间收益差 | 复用冻结榜单，通过组内用户重采样核对三项组间收益差及 95% 同时置信区间。[组间比较](kuairand-ranking-guide.md#候选规模组间收益差) · [1.27 清单](../.runtime/release-baseline-1.27-pool-contrasts.json) · [在线验收](../.runtime/pool-contrasts-live.json) · [离线验收](../.runtime/pool-contrasts-offline.json) · [浏览器验证](../.runtime/pool-contrasts-browser.json) |
| 1.26.0 快手候选规模分组 | 按每人候选数比较 NDCG@10，支持在推荐实验室、离线 HTML 和 CSV 核对组内人数和配对区间。[研究结果](kuairand-ranking-guide.md#按候选规模比较-ndcg10) · [1.26 清单](../.runtime/release-baseline-1.26-pool-groups.json) · [在线验收](../.runtime/pool-groups-live.json) · [离线验收](../.runtime/pool-groups-offline.json) · [浏览器验证](../.runtime/pool-groups-browser.json) |
| 1.25.0 快手离线报告 | 保存 HTML 可在断网时展示列表长度和名次贡献。在 ZIP 的两张 NDCG 表中可复核未舍入得分、差值、配对区间和来源。[导出说明](kuairand-ranking-guide.md#报表中心) · [1.25 清单](../.runtime/release-baseline-1.25-ndcg-export.json) · [在线验收](../.runtime/ndcg-export-live.json) · [离线验收](../.runtime/ndcg-export-offline.json) · [断网浏览器验证](../.runtime/ndcg-export-browser.json) |
| 1.24.0 NDCG@10 名次贡献 | 通过「名次贡献」切换到三个互不重叠的名次区段，使用每位用户统一的 IDCG@10 核对分段差值及总和。[计算与结果](kuairand-ranking-guide.md#ndcg10-名次贡献) · [1.24 清单](../.runtime/release-baseline-1.24-ndcg-bands.json) · [在线验收](../.runtime/ndcg-bands-live.json) · [离线验收](../.runtime/ndcg-bands-offline.json) · [浏览器验证](../.runtime/ndcg-bands-browser.json) |
| 1.23.0 不同列表长度的 NDCG | 比较同一批用户的 NDCG@3、@5 和 @10，展示两个模型的均值及分类偏好加权相对视频基线的差值与 95% 配对区间。[研究口径](kuairand-ranking-guide.md#不同列表长度的-ndcg) · [1.23 清单](../.runtime/release-baseline-1.23-ndcg-cutoffs.json) · [在线验收](../.runtime/ndcg-cutoffs-live.json) · [离线验收](../.runtime/ndcg-cutoffs-offline.json) · [浏览器验证](../.runtime/ndcg-cutoffs-browser.json) |
| 1.22.0 逐用户 Top 10 对照 | 在快手实验室按 NDCG@10 提高、下降和持平查看成对榜单。在线验收从随机曝光候选重算全体用户分组，核对每组示例的名次、命中及分母。[1.22 清单](../.runtime/release-baseline-1.22-user-rankings.json) · [在线验收](../.runtime/user-rankings-live.json) · [离线验收](../.runtime/user-rankings-offline.json) · [浏览器验证](../.runtime/user-rankings-browser.json) |
| 1.21.0 发布原件 | 532 份文件。清单 SHA256 为 `b662100f132e8b9da5871ee1e617b1b7f06c9e61dc7c9638526657cc8db926b5`。发布时在线 25/25、离线 3/3 通过，修订 1.21 交付索引前在线复核通过 25/25。[冻结清单](../.runtime/release-baseline-1.21-reviewed.json) · [发布在线记录](../.runtime/workspace-links-acceptance-live.json) · [发布离线记录](../.runtime/workspace-links-acceptance-offline.json) · [编辑前复核](../.runtime/delivery-index-before-live.json) |
| 1.21 索引修订 | 原清单包含旧版 `docs/delivery-index.md`。当时按原清单检查，仅这个路径发生变化。文档候选清单仅更新这一项的长度和 SHA256，在线 25/25、离线 3/3 通过。[原清单差异](../.runtime/delivery-index-original-offline.json) · [文档候选清单](../.runtime/delivery-index-candidate.json) · [修订后在线验收](../.runtime/delivery-index-live.json) · [修订后离线验收](../.runtime/delivery-index-offline.json) |
| 1.21 索引链接与答辩路径 | 已核对当时索引中的相对路径、讲稿章节、工作台路由及固定报告下载。Chrome 实测了快手数据、实验和报告间的跳转，刷新和前进后退可恢复数据源。[链接核对明细](../.runtime/delivery-index-links.json) · [1.21 索引浏览器记录](../.runtime/delivery-index-browser.json) |
| 1.21 发布时的回归范围 | 79 项前端测试、生产构建、311 项 Python 测试和 17 项启动归属检查通过，另有 1 项 Python 测试跳过。Chrome 验证了 1440、390、320 像素、明暗主题和浏览器历史。[Phase 30 记录](../.planning/2026-11-12-pulselens/progress.md) · [浏览器记录](../.runtime/workspace-links-browser.json) |

复核当前 1.31.0 发布时，从项目根目录执行下列命令。另存输出可保留上表所列验收记录。更换端口时，在线检查可加 `--base-url http://127.0.0.1:<端口>`。

```powershell
.\check.cmd --offline --output .runtime/recheck-1.31-offline.json
.\check.cmd --output .runtime/recheck-1.31-live.json
```

## 三个数据源

| 数据源 | SQLite 当前版本 | 观测数 / 用户数 / 视频数 | 来源和使用边界 |
| --- | --- | ---: | --- |
| 清华 ShortVideo（`shortvideo`） | `v2-94db86a7e0a9738b389eb196` | 94,386 / 1,000 / 53,809 | 对保守重建的日志抽取完整用户窗口，保留标题、分类层级和反馈。原件生成过程、`click` 语义及完整曝光分母待上游核验。[数据管理](http://127.0.0.1:8000/#data) · [三文件与来源凭证](gemini-data-guide.md) |
| VK-LSVD（`vk_lsvd`） | `v2-eb544ef0f5c5a29653f014b4` | 43,158 / 1,000 / 16,575 | 29 个文件与固定官方版本逐一核对。用官方周次和零基行号追溯。缺少内容分类与秒级曝光时间，「打开评论区」单独计数。[数据管理](http://127.0.0.1:8000/#data?dataset=vk_lsvd) · [VK 数据指南](vk-dataset-guide.md) |
| 快手 KuaiRand-Pure（`kuairand_pure`） | `v2-90042fc3133749260725472c` | 96,687 / 1,000 / 7,544 | 52,608 条常规推荐、44,079 条随机曝光。三份文件与官方发布字节核对，中文分类来自发布方模型，保留置信度。[数据管理](http://127.0.0.1:8000/#data?dataset=kuairand_pure) · [快手数据指南](kuairand-guide.md) |

三个平台各自使用独立的用户和视频 ID。日常概览以观看严格超过 3 秒计有效观看，近似完播按可计算的观看比例和所选阈值统计。ShortVideo 另有覆盖 649,090 个清洗去重事件的全量 Parquet 分析层，在线样本和排名实验仍使用表中快照。根分类统计可查看覆盖数或按每事件 `1/m` 分摊的贡献。[全量分析层](parquet-guide.md) · [多分类口径](multicategory-guide.md)

## 实验协议与可引用结果

以下数字是各自冻结测试集的分母。三个协议都按用户汇总 Recall@10 和 NDCG@10，但时间划分、候选集合和目标定义不同。论文中应在每个数据源内部比较模型。页面的日期、分类、周次和曝光筛选用于日常分析。

| 研究 | 如何划分、选候选与定义目标 | 冻结测试结果 |
| --- | --- | --- |
| ShortVideo 精确时间排名 | 不同曝光时点约按 70/15/15 划分，相同时间戳同区。训练目录全候选，过滤该用户训练期全部已曝光视频，验证反馈不并入历史。观看 >3 秒或明确点赞为相关，暖用户至少有两个不同的训练相关视频。 | 488 位暖用户、2,902 个目标对、40,624 个训练候选视频。已运行 Popularity、ItemKNN、三种子 BPR-MF 及受控研究。[协议与结果](evaluation-verification.md) |
| ShortVideo 内容基线 | 用训练期标题和标签拟合字符 TF-IDF，与热门基线比较。主协议沿用上述暖用户。放宽历史门槛后，另报低历史诊断。 | 主协议 488 人、2,902 个目标。扩展协议 518 人、3,033 个目标，两者使用同一训练目录。暖用户的两项准确性差值区间均包含零。[内容研究](content-guide.md) |
| VK 官方周次基线 | `week_00–24` 训练，`week_25` 以 NDCG@10 选择 ItemKNN 近邻数，`week_26` 测试。训练目录全候选，过滤训练已见。相关为观看 >3 秒或明确点赞，暖用户至少有两个不同训练相关视频。单列冷用户和目录外目标。 | 288 人、666 个目标对、15,685 个训练候选视频。验证选出 20 个近邻。ItemKNN 对 Popularity 的 Recall@10、NDCG@10 差值区间均包含零。[协议与排除计数](vk-benchmark-guide.md) |
| 快手随机曝光候选评估 | 以 2022-04-22 00:00（UTC+8）为界，之前的常规推荐用于训练，之后含切点的随机曝光用于测试。每人只排实际随机曝光的未见视频，同一用户和视频取首次测试曝光，观看 >3 秒为目标。要求至少两个不同训练视频、超过 10 个候选且正负样本兼有。 | 844 人、40,798 个用户–视频候选对、15,046 个目标。分类偏好加权相对平滑视频有效观看率的 NDCG@10 差值为 **+0.406 个百分点**，95% 配对区间为 **−0.290 至 +1.074 个百分点**。当前证据不足以确认稳定提升。[协议、分组与结果](kuairand-ranking-guide.md) |

冻结库登记 25 条 ShortVideo 模型实验（含历史协议），5 项 SQL 研究中 4 项属于 ShortVideo、1 项属于 VK。ShortVideo 内容基线和快手排序证据单独按文件版本保存。引用历史研究时可沿下表追溯到同一数据快照上的父研究与复用模型。

| ShortVideo 研究链 | 固定研究 ID | 论文中可核对的问题 |
| --- | --- | --- |
| [1.3 四臂消融](ablation-verification.md) | `e9b6ad524d3f497cad01bab1ef5253f1` | 固定评价目标后，训练标签变化如何影响排序？ |
| [1.4 等量对照](matched-verification.md) | `42c575f51dc34c559f9257babea29e08` | 每位用户的正例数相同时，筛选方式还有多大影响？ |
| [1.5 多样性重排](diversity-verification.md) | `f8cf213fb0b9480dabaf6fa2c343c79e` | 验证集选定重排权重后，准确性和列表多样性如何变化？ |
| [1.6 分组稳健性](robustness-verification.md) | `f7da01c37cdf482ab5475233b2a55ad0` | 复用固定榜单，按训练活跃度、目标数与视频时长检查差异。 |

## 报告下载与答辩入口

[全功能演示视频](previews/full-tour/PulseLens-full-tour.mp4)配有中文旁白和八个章节，从三源数据治理演示到推荐实验与报告下载。[离线章节播放器](previews/full-tour/index.html) · [按操作查时间点](previews/full-tour/chapters.md) · [中文字幕](previews/full-tour/PulseLens-zh.srt)

运行工作台后可用下表直达固定研究。工作台页面链接恢复页面和数据源，载入该源当前登记的版本。固定报告链接含研究 ID 或证据版本。通用 CSV/Excel 按当前筛选导出并登记报表记录。演示已保存的研究可直接预览或下载。

| 现场要展示的材料 | 工作台或讲稿 | 可阅读、可下载的固定证据 |
| --- | --- | --- |
| ShortVideo 主线，约 9 分钟 | [演示顺序](defense-guide.md#9分钟演示顺序) · [推荐实验室](http://127.0.0.1:8000/#experiments) · [报表中心](http://127.0.0.1:8000/#reports) | [分组实验 HTML](thesis-experiment-report.html) · [论文实验章节 Markdown](thesis-experiment-report.md) · [分组报告与逐用户凭证 ZIP](http://127.0.0.1:8000/api/robustness-studies/f7da01c37cdf482ab5475233b2a55ad0/bundle) |
| ShortVideo 内容基线 | 实验室中切换「原暖用户协议」与「低历史诊断协议」。 | [内容研究 HTML](http://127.0.0.1:8000/api/research/content/ct1-fde16dc20c0b1e5c0dabc545/report) · [内容模型与排名 ZIP](http://127.0.0.1:8000/api/research/content/ct1-fde16dc20c0b1e5c0dabc545/bundle) |
| VK 官方划分基线 | [VK 推荐实验室](http://127.0.0.1:8000/#experiments?dataset=vk_lsvd)，展示验证选参、冷视频排除及配对区间。 | [VK 研究 HTML](http://127.0.0.1:8000/api/vk-benchmarks/6e773d08642649328d7fd00321b93129/report) · [协议和逐用户排名 ZIP](http://127.0.0.1:8000/api/vk-benchmarks/6e773d08642649328d7fd00321b93129/bundle) |
| 快手研究，约 3 分钟 | [快手演示稿](defense-guide.md#快手研究演示) · [数据管理](http://127.0.0.1:8000/#data?dataset=kuairand_pure) → [推荐实验室](http://127.0.0.1:8000/#experiments?dataset=kuairand_pure) → [报表中心](http://127.0.0.1:8000/#reports?dataset=kuairand_pure) | [预览 HTML](http://127.0.0.1:8000/api/research/kuairand/kr1-36dd0489ae0552c165f9e482/report) · [离线 HTML](http://127.0.0.1:8000/api/research/kuairand/kr1-36dd0489ae0552c165f9e482/report?download=true) · [报告包 ZIP](http://127.0.0.1:8000/api/research/kuairand/kr1-36dd0489ae0552c165f9e482/report.zip) · [逐用户 CSV](http://127.0.0.1:8000/api/research/kuairand/kr1-36dd0489ae0552c165f9e482/history.csv) |

快手 ZIP 包含独立 HTML、十一张 CSV、偏好对照 JSON 和原始实验凭证 ZIP。`ranking-changes.csv` 汇总三类榜单变化及其对总体的贡献，`entry-components.csv` 分解有新视频进入这一组的得分变化。`entry-contrast.csv` 给出两种贡献的配对差及 95% 区间。逐用户表提供所属组和三项原值，可用于复算。除总体、训练历史分组和逐用户表外，`ndcg-cutoffs.csv` 给出三个列表长度的结果，`ndcg-rank-bands.csv` 给出三个名次区段及单独标记的合计行。`ndcg-candidate-groups.csv` 给出候选规模分组的样本量、得分与区间。`ndcg-candidate-contrasts.csv` 给出三项组间收益差及同时区间。偏好打乱的供体矩阵与逐用户差值分别见 `profile-shuffle.json` 和 `profile-shuffle-users.csv`。解压后用 `checksums.json` 中的字节数与 SHA256 核对成员。可直接打开[已下载的 HTML](../.runtime/kuairand-1.31-report.html)，或复制[报告包](../.runtime/kuairand-1.31-report.zip)到答辩机。论文的系统设计、数据处理和参考资料另见[系统设计](system-design.md)、[来源重建](source-recovery.md)和[研究依据](data-research.md)。

## 迁移与恢复

1. **在原机取得一致副本。** 结束训练或导入后，从项目根目录运行 `.\stop.cmd`，确认 SQLite 工作台已停。复制工程、`frontend/dist/`、`docs/` 和整个 `backend/data/`。后者包括 `pulselens.db`、`versions/`（含恢复 CSV、隔离与清单）、`experiments/`、`studies/`、`analysis/`（Parquet）、`content-benchmarks/`、`kuairand-benchmarks/` 和 `kuairand-controls/`（偏好打乱的独立凭证）。另存本页链接的快手离线 HTML 和 ZIP、`.runtime/*.json` 验收材料、文档候选清单和 Phase 30 记录。原机可按需再次启动。
2. **保留源文件的相对位置。** 将 `数据集/Gemini_job/` 放在与 `demo_2/` 相邻的目录。保留 `interaction_filtered.csv`、`categories_cn_en.csv`、`字段描述.xlsx`，以及 `VK-LSVD/` 的 29 份文件和 `KuaiRand-Pure/` 的 `KuaiRand-Pure.tar.gz`、`kuairand_video_categories.csv`、`kuairand_video_captions.csv`。原始输入与恢复大文件的核对应使用各来源指南中的清单。[ShortVideo 文件目录](gemini-source-catalog.json) · [VK 文件核验](vk-source-verification.json) · [快手文件说明](kuairand-guide.md)
3. **在目标机恢复后再启动。** 使用独立项目目录，将上述文件放回原层级。准备 Python 3.11+、Node.js 22.12+，依赖缺失时从项目根目录运行 `.\setup.cmd`。它会重建前端，若要复核发布构建，安装完成后还原已归档的 `frontend/dist/`。在未设置 `DATABASE_URL` 的终端先运行本页离线检查，再启动服务。依次核对健康响应、三行数据版本与规模、在线验收，并从报表中心打开固定研究 ZIP。空库启动时的导入样本不能用于复核这次交付。
4. **使用 MySQL 时单独恢复。** 本机历史实测使用 MySQL 8.4.11 私有实例 `3337` 和工作台 `8011`。恢复需另存 MySQL 逻辑备份及外部 SHA 收据，使用空目标库，并同时保留研究文件目录。按指南核对实例归属、三源版本和恢复结果。本页的 1.31.0 验收使用默认 SQLite。[MySQL 启停与恢复指南](mysql-guide.md) · [历史恢复实测](mysql-verification.json)
