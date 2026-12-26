# PulseLens · 脉镜

[新版概览与性能对照](docs/STAGE28.md) · [稳定候选](docs/CANDIDATE.md) · [候选验收](docs/STAGE27.md) · [开发进度](docs/ROADMAP.md#当前进度) · [接续开发阶段](docs/HANDOVER.md#接续开发阶段)

**当前开发版**　沿用包版本 `1.32.0-rc.1`，健康接口也返回此版本。核对交付物时请同时确认 Git 提交和构建，见[本机交付清单](docs/STAGE31.md)。阶段 27 冻结候选为 `bfed9d4`，原 1.31.0 发布清单及构建保留。兼容入口 `.\start-workbench.cmd` 调用同一个启动器。

[开发指南](docs/DEVELOPMENT.md) · [接口说明](docs/api-contract.md)

<details>
<summary>第三至二十六阶段的专题记录</summary>

- [第三阶段 · 数据治理](docs/STAGE3.md)
- [第四阶段 · 排序研究](docs/STAGE4.md)
- [第五阶段 · 报表和稳定性](docs/STAGE5.md)
- [第六阶段 · 本机验收](docs/STAGE6.md)
- [第七阶段 · 推荐诊断](docs/STAGE7.md)
- [第八阶段 · 性能验证](docs/STAGE8.md)
- [第九阶段 · 跨页分析与群体](docs/STAGE9.md)
- [第十阶段 · 桌面界面与交互](docs/STAGE10.md)
- [第十一阶段 · 冷启动与长尾](docs/STAGE11.md)
- [第十二阶段 · 变化分析与报告](docs/STAGE12.md)
- [第十三阶段 · 工程治理与复核](docs/STAGE13.md)
- [第十四阶段 · 变化分解与同用户对比](docs/STAGE14.md)
- [第十五阶段 · 策略选择与用户收益](docs/STAGE15.md)
- [第十六阶段 · 独立留出与受控计时](docs/STAGE16.md)
- [第十七阶段 · 跨窗收益与预算](docs/STAGE17.md)
- [第十八阶段 · 持平原因与同用户跨周复核](docs/STAGE18.md)
- [第十九阶段 · 动态更新对照](docs/STAGE19.md)
- [第二十阶段 · 重训间隔与挤出](docs/STAGE20.md)
- [第二十一阶段 · 热度与个性化融合](docs/STAGE21.md)
- [第二十二阶段 · 未命中与预算](docs/STAGE22.md)
- [第二十三阶段 · 多路召回](docs/STAGE23.md)
- [第二十四阶段 · 召回名额与索引成本](docs/STAGE24.md)
- [第二十五阶段 · 首位共现与个性化重排](docs/STAGE25.md)
- [第二十六阶段 · 按需重排与收益保护](docs/STAGE26.md)

</details>

在 Windows x64 的全新 CPython 3.14 环境，可用 `setup.cmd -Locked` 按校验过的依赖安装。[开发检查与锁定安装](docs/DEVELOPMENT.md#锁定安装与自动化检查) · [SQLite 配套备份与新目录恢复](docs/HANDOVER.md#配套备份与恢复)

此前的研究结论和版本记录已按原文[归档至 1.31.0](docs/history/research-through-1.31.md)。

## 快速启动（Windows）

已有依赖时，双击 `start.cmd` 即可。首次安装或依赖有变化时，先运行 `setup.cmd`。以下命令在项目目录执行。需要复现三源样本时，先按[恢复步骤](docs/STAGE31.md#dev-102-本机使用与回退)准备配套数据再启动。仅取得 Git 源码不会带回 SQLite、实验产物或历史构建。

```powershell
.\setup.cmd
.\start.cmd
```

访问 <http://127.0.0.1:8000>，接口文档 <http://127.0.0.1:8000/docs>。停止服务：双击 `stop.cmd`。CMD 入口仅在子 PowerShell 进程设置脚本执行参数，不修改系统执行策略，通常无需管理员权限；受组织策略限制的机器仍需遵守其策略。

`setup.cmd` 创建项目内 Python 虚拟环境、安装依赖并生成独立构建。启动时已有数据版本保持不变。空库会在本机存在 ShortVideo 源文件时读取有界前缀，标记为待核验。缺少文件时可直接进入数据管理，从「来源与导入」选择 CSV 或 Parquet。导入和版本切换会保留可恢复快照。

已安装依赖时无需重复执行 setup。另选端口：`.\start.cmd -Port 8010`。仅启动服务：`.\start.cmd -NoBrowser`。

## 已实现的工作流程

| 页面 | 能做什么 |
| --- | --- |
| 分析概览 | 查看指标分母、趋势、分类和已知反馈，点击指标查看口径 |
| 数据管理 | 预览文件映射、清洗策略、隔离行和版本，核对来源后导入或恢复 |
| 行为探索 | 搜索匿名用户、视频或标题，按条件导出全部匹配记录，查看留存、回访和互动共现 |
| 用户画像 | 查看分群、兴趣变化、历史轨迹、相似用户及推荐依据 |
| 推荐实验室 | 清华支持六种排序算法和批量运行。按种子对比同协议榜单，选择多目标前沿，复核收益与退化用户、目标去向和训练期分群。VK 支持官方划分基线、同用户跨周复核、动态更新对照和重训间隔与挤出分析，快手保留独立基线 |
| 时长偏差研究 | 对比完播口径、训练标签、时长校准与群体差异，查看推荐位置和多样性 |
| 报表中心 | 自选字段和排序，在本机保存方案，从可核验的导出记录恢复条件，下载 CSV、Excel 或趋势 PNG，查看研究凭证 |

支持明暗主题、展示模式和窄屏布局。页面数据来自后端查询；空数据源和未运行实验显示空状态。

## 数据说明

本地提供约 796 MiB 的 ShortVideo 衍生 CSV。普通 CSV 解析存在标题吞入后续日志的结构疑点；已保留原件并建立独立保守重建副本：4,084,374 个物理数据行中，4,083,546 行进入规范 CSV，828 个有歧义的行隔离，暂定事件键 649,093 个。上述是固定配方的结果，仍待上游核验，不能直接称为已恢复的全部真实日志。

当前工作台样本按 `SHA256(seed:user_id)` 选取 1,000 用户，扫描整个重建文件，保留所选用户在 2022-09-15 至 2022-09-22 的完整可用观察窗口。600,975 个展开行合并为 94,386 个事件、53,809 个视频。完整窗口限于保留并通过清洗的重建数据，不代表平台全部曝光或长期历史。超过事件预算会报错，不截断所选用户窗口。

标签与分类展开行按 `(user_id, pid, exposed_time)` 合并。观看时长/反馈冲突或污染标题会隔离整个事件，不静默选首值。保留完整分类路径、根分类、作者、原日期/小时、来源行号与质量标记；主分类图每事件只计一次，完整路径可在行为详情查看。未知反馈与明确否定分开，反馈率只使用已知事件作为分母。

- 有效观看率：`watch_time > 3 秒` 的交互数 / 有效交互数。
- 近似完播率：`watch_time / duration >= 阈值`，默认 90%，可调整。
- 观看超过视频时长可能来自重播，保留原值；分析中另行展示。
- CSV 的 `click` 无可信定义，当前 CTR 标记为不可用。
- 原始 `click` 以 `raw_click` 保存；分析日期显式由曝光 epoch 按东八区派生，原 `p_date/p_hour` 差异只标记不猜测修改。
- VK-LSVD 的29个Parquet文件已与固定官方版本逐文件SHA核对，用户与视频元数据完整关联。默认固定训练用户样本43,158行，保留全部官方周次，精确时间保持NULL。`open_comments` 不能作为发表评论，作者点击不能作为视频CTR；没有分类时不借用其他来源的分类映射。详见[VK数据指南](docs/vk-dataset-guide.md)。
- 两个数据集的 ID 独立保存，禁止直接关联成同一人或同一视频。

详细字段和文献见 [数据与研究依据](docs/data-research.md)，恢复规则见 [保守重建](docs/source-recovery.md)，当前开发顺序见[项目任务板](docs/ROADMAP.md#当前进度)，[旧研究路线](docs/next-stage-roadmap.md)保留研究背景。

## 报表的保存与恢复

「报表中心 → 数据导出」按当前数据版本预览。字段顺序按勾选顺序排列。保存的方案只存在当前浏览器。导出记录与本机 `backend/data/report-receipts/` 的条件文件配套使用，文件含查询词。迁移时另行备份此目录，七表数据库备份不含条件文件。条件文件缺失、校验失败或版本不匹配时不能直接复现。导出趋势图不会新增表格导出记录。

## 恢复产物与版本

已经生成的恢复产物在 `backend/data/versions/source-recovery/`；原件在相邻 `数据集/Gemini_job/`，全程只读。来源清单、文件哈希、逐行偏移和隔离原字节均保留。事件快照在 `backend/data/versions/<dataset_id>/<version>/`，采用固定 CSV 和 JSON 清单；工作台 SQLite 只保存当前有界版本与任务/实验。VK源Parquet通过PyArrow分批读取，尚未实现全量交互查询或DuckDB查询层。

可直接在数据管理页导入 cohort 或切换具体版本；CLI 在 `backend` 目录运行：

```powershell
..\.venv\Scripts\python.exe -m app.cli import-recovered --cohort-users 1000 --seed 42 --max-events 200000 --chunk-size 10000
..\.venv\Scripts\python.exe -m app.cli import-vk --cohort-users 1000 --seed 42 --max-events 200000
..\.venv\Scripts\python.exe -m app.cli versions --dataset-id shortvideo
..\.venv\Scripts\python.exe -m app.cli restore-version <版本标识> --dataset-id shortvideo
```

最后一条命令中的占位符需替换为实际版本标识。恢复会先校验快照 SHA-256，再事务切换当前数据；旧实验绑定原数据版本，不会自动当作新版本成绩。源恢复通常无需重跑；若需要研究配方，使用 `scripts/recover_source.py`，现有输出默认禁止覆盖。

## 开发与验证

Python 3.11+，Node.js 20.19+（20.x）或 22.12+。当前基础系统已在本机 Python 3.14 / Node 24 环境验证；高级算法使用独立环境，见 `research/README.md`。

```powershell
# 后端
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
# 另一个终端运行前端开发服务器
npm.cmd --prefix frontend run dev
# 在项目根目录运行前后端与研究测试
npm.cmd --prefix frontend test
.\.venv\Scripts\python.exe -m pytest backend/tests scripts/tests research -q
```

前端开发服务将 `/api` 代理到 8000。日常启动时 FastAPI 通过同一端口提供接口与界面。启动器核验源码、入口和资源文件后使用 `.runtime/ui/current.json` 指向的构建，必要时调用 Vite 重建。手动 `npm run build` 输出到 `.runtime/ui/manual/`。请保留历史目录 `frontend/dist/`。日志在 `.runtime/`，SQLite 在 `backend/data/`。

## 使用 MySQL

本机已经准备独立3337端口实例与完整副本，直接运行 `mysql-start.cmd`、`mysql-demo.cmd`，再用 `check-mysql.cmd` 只读核验；启停与默认SQLite的profile分开。`mysql-backup.cmd backup` 生成新的七表ZIP及可信SHA收据；恢复需空目标和外部SHA，不自动清空已有数据。私有凭据、ASCII路径别名、迁移与备份范围见[专用指南](docs/mysql-guide.md)。以下手动配置用于另外准备的MySQL环境，不能直接假定其他版本/机器也已验证。

默认 SQLite 用于即开即用。需要满足毕业设计 MySQL 技术要求时，先执行 [mysql-init.sql](docs/mysql-init.sql) 中的建库语句，在启动终端设置自己的连接：

```powershell
$env:DATABASE_URL = 'mysql+pymysql://pulselens:自己的URL编码密码@localhost:3306/pulselens?charset=utf8mb4'
.\start.ps1
```

表结构由 SQLAlchemy 创建。MySQL 与 SQLite 的数据各自独立，切换连接后需要重新导入。`.env.example` 是配置示例，不会自动加载。建议原始大规模日志保留为文件，业务库用于当前样本、结果与实验；当前交互查询面向单机有界数据，并未声称完成全量分布式计算。

## 成熟算法与论文研究

1.3完成固定评价目标的2×2训练标签消融：3个种子、9个新模型、3个复用原始控制，当时默认库共19条历史/当前实验及1个最终研究。随后1.4新增6个逐用户正例等量对照，1.5复用原模型完成多样性重排，1.6复用固定列表完成分组稳健性和论文实验报告；截至 1.6 共 25 条实验与 4 项正式研究，1.9 另增加 1 项 VK 研究。时长分桶和经验分位仅用训练拟合，q=.75事先固定；各组使用相同验证搜索预算，保留筛选后无正例的测试用户。矩阵位于“时长偏差研究”，不随日期/分类/完播滑块重定义已保存的评价目标。

当前多行为均值略升但配对区间跨0；时长筛选的NDCG和覆盖率下降，结果如实保留。它是训练标签代理的对照研究，不是已经消除时长偏差。完整模型、校准分布及清单可通过研究页下载ZIP，详见[1.3验证](docs/ablation-verification.md)。

当前主协议按不同时间点约70/15/15划分，训练曝光目录全候选、训练已见过滤、验证/测试历史冻结，全部合格用户、多目标宏平均。测试有488用户、2,902个用户—目标对、40,624候选。旧单目标协议与新成绩不混排。

已完成两个基线及BPR-MF三个种子的实际运行。BPR为成熟成对排序算法的本地NumPy实现，只按验证集选参数，目前未证实稳定优于热门基线。模型、代码、环境与逐用户排名均有哈希凭证。实验页支持合作取消、刷新读取任务和ZIP导出；每个数据库仅运行一个服务实例，重启会将未完成任务标为中断。BPR入口详见[研究说明](research/README.md)。

`research/` 提供 RecBole 的 SASRec / LightGCN 和 LightGBM 独立训练入口。它们使用真实导出日志，保存输入指纹、种子、协议与结果；高级模型不会在尚未训练时出现在界面榜单中。界面内置的两个排序基线可直接运行，用来验证端到端评估流程。

旧前缀样本曾完成一次真实 LightGBM 训练，测试 AUC 0.674279、LogLoss 0.551503，受旧源解析疑点影响，只作历史流程验证。SASRec/LightGCN 目前仅完成数据准备验证。两个排序基线的旧结果也保留在数据库与 `docs/baseline-sample-results.json`。旧成绩仍保持历史属性；当前新版本已完成统一排名与真实BPR实验。默认基线输出为`docs/baseline-current-results.json`，不覆盖旧样本报告；基线入口为 `.\.venv\Scripts\python.exe scripts/run_baselines.py`。

工程改进包括保守恢复、完整用户窗口、可恢复版本、共享评估、固定目标消融、逐用户正例等量控制、多样性权衡、分组诊断、固定快照任务、官方文件核验和可验证报告。等量不保证实际更新步数相同，已有区间未证实稳定准确性收益；不能仅凭功能声称算法创新。MySQL本机实测与VK独立数据接入已完成，后续优先上游语义核验、VK官方split排序评估，再考虑同协议深度模型。两个平台的ID与成绩分别保存，不混成同一榜单。架构见[系统设计](docs/system-design.md)，最新研究验证见[1.6报告](docs/robustness-verification.md)，交付范围见[索引](docs/delivery-index.md)。

本项目定位为本机研究和答辩工具。服务默认只绑定回环地址；如需多用户部署，应再增加账号权限、任务队列、审计与服务配置。
