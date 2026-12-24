# PulseLens 开发版接口

本地默认地址为 `http://127.0.0.1:8000`，开发代理使用 `/api`。运行中的完整字段和约束见 [OpenAPI 交互页](http://127.0.0.1:8000/docs)。以下列出七页工作台的主要调用。来源版本与评估协议各自独立。

## 数据与分析

- `GET /api/health` 返回服务、数据库类型、版本、进程实例和构建标识。`GET /api/datasets?include_categories=true` 返回就绪状态、数据版本、能力、质量及分类。
- `dataset_id` 取 `shortvideo`、`vk_lsvd`、`kuairand_pure`。清华和快手使用 ISO 日期 `start`、`end`，VK 使用 `week`（0 至 26）。可选 `category` 取数据源支持的分类。仅快手支持 `exposure_policy=standard|random`。`completion_threshold` 范围 0.5 至 1，默认 0.9。时长单位为秒，比例以小数返回，缺失分母时查看指标口径。
- `GET /api/overview`、`GET /api/actions`、`GET /api/bias` 和 `GET /api/metrics` 分别提供概览、反馈分母、时长分析和口径。时长散点按事件 ID 升序对齐，排除缺少时长、观看秒数或观看比例的记录后，超过 700 条时用种子 42 抽取 700 条。抽样只用于散点图。`GET /api/behavior-insights` 支持 `comparison=halves|previous`。
- `GET /api/behaviors` 支持 `q` 字面匹配，`sort=time|duration|watch_time|watch_ratio`，`direction=asc|desc`，`page` 从 1 开始，`page_size` 上限 100。`GET /api/users`、`GET /api/user-profile` 和 `GET /api/profile-insights` 用于用户列表和画像，后两者用 `user_id` 查询。ID 保留为字符串。
- 清华与 VK 上传使用 `POST /api/import/inspect` 检查表头，再向 `POST /api/import/drafts` 提交 multipart 表单 `file`、`dataset_id`、`limit`、`mapping` 和 `policy=isolate|strict`。`GET /api/import/drafts/{token}` 读取进度，追加 `/issues.csv` 下载隔离明细。对草稿执行 `POST /api/import/drafts/{token}/publish` 或 `POST /api/import/drafts/{token}/cancel`。`GET /api/datasets/{dataset_id}/versions` 列出版本，`POST /api/datasets/{dataset_id}/versions/{version}/restore` 激活对应快照。
- 草稿状态附带 `elapsed_ms` 和 `server_rss_mib`。预览耗时从服务接收草稿开始，完成或失败后冻结。读取、校验、合并、来源指纹分别标记为 `reading`、`checking`、`merging`、`fingerprint`。确认后重新计时，`stage=publishing` 的 `phase` 依次为 `prepare`、`snapshot`、`activate`，此时取消返回 409。成功响应的 `publication` 保存本次写入耗时和结束时的内存读数。上述内存是整个服务进程的当前驻留内存（MiB），不可用时为 `null`。`processed/total` 仅反映当前阶段的行数，`total=0` 时不计算百分比。

## 变化分析与分析报告

与行为洞察共用分析筛选和区间边界。详见[第十二阶段](STAGE12.md)。这些接口读取当前日志，先核对注册版本的快照文件。快照不可验证、版本改变或结果指纹冲突返回 409。数据源不支持的维度、非法范围或群体规则返回 422 或相应版本冲突。

- `GET /api/change-analysis` 在公共筛选之外接受 `metric=completion_rate|effective_rate|like_rate|views|avg_watch_time`、`group_by=duration|category|exposure_policy`、`comparison=auto|halves|previous` 和可选 `expected_version`。每组枚举的第一项是默认值。返回 `source`、`filters`、`rules`、`rows`、`mode`、`windows`、`delta`、`groups`、`trend` 和结果 `fingerprint`。比率为原值。无分母时值为 null，缺期不补零。播放量直接取分子，分母表示可用样本量。
- `GET /api/change-analysis/details` 附加 `expected` 结果指纹、`side=before|after` 和可选的 `group` 分组标签。单期用 `side=period` 和 `period`。返回全匹配范围的 `total` 及从第 1 页开始、每页 20 条的 `items`。行内 `score=null` 表示不入分母。
- `POST /api/analysis-reports` 以分析参数查询，JSON 请求体为 `{"title":"区间对照","template":"brief","expected":"<结果指纹>"}`，另可选 `audit` 详表。服务端复算并校验成功返回 201，包含报告编号、标题、模板、UTC 保存时间和完整聚合结果。无观测时拒绝保存。
- `GET /api/analysis-reports`、`GET /api/analysis-reports/{key}` 和 `GET /api/analysis-reports/{key}/verify` 均须指定 `dataset_id`，分别用于查看本源目录、读取通过完整性校验的存档、按原条件逐项复算。目录以 `damaged` 统计不可读记录。复算的 `checks` 对来源、快照、筛选、区间指标、分组与趋势分别返回 true、false 或 null（未核对），`reason` 说明受阻原因。版本不一致时保留存档。导出由浏览器完成，不写通用报表回执。

### 可比性与共同观测日

- KuaiRand-Pure 未限定曝光方式时，`GET /api/overview` 增加 `exposure_aligned`。以两种方式的实际观测日期交集 `periods` 重算 `rows`，`excluded` 列单侧观测日。没有交集时返回 null。`exposure_shared_window` 保留原有范围摘要，不能单凭首末日复现交集。
- `GET /api/change-analysis` 增加 `diagnostics`，计入指纹。无可比区间时为 null。`decomposition.rows` 与 `groups` 同序，列出两期权重、组内、结构与未配对贡献，播放量不作比率分解。`paired` 给出有效用户数、交集、覆盖率、共同用户的记录汇总、等权均值和配对差区间。`exposure_days` 仅按曝光方式分组时给出各期有效天数。
- 明细可加 `paired=true`，只支持两期的 `before` 或 `after`，不与单期或分组组合。仅返回共同有效用户在该期的有效记录。无共同用户返回 422。
- 新报告复算增加 `checks.diagnostics`。原报告按原结构计算指纹，不补写新字段。分解和重采样规则见[第十四阶段](STAGE14.md)。

## 用户群体

分析与普通报表查询可选 `cohort`，传 URL 编码的 JSON 字符串，上限 2,048 字符。省略时沿用原范围。下例中的 `version` 须替换为对应来源的实际版本。

```json
{"v":1,"dataset_id":"shortvideo","version":"v2-example","name":"深度观看","completion_threshold":0.9,"min_views":20,"segment":"deep"}
```

- 必填字段见示例。分群为 `all|deep|explore|light`，交互次数区间为闭区间，`min_views` 与可选 `max_views` 均为 1 至 200000 的整数。可选 `start`、`end`、`week`、`category`、`exposure_policy` 受同一数据源能力限制。用户 ID 列表和额外字段会被拒绝。定义无效或跨来源返回 422，版本不一致返回 409。
- 先按定义内的时间、分类和曝光方式确定成员，再应用顶层筛选。顶层 `completion_threshold` 仅调整观察指标。用户接口 `matched_rows` 为全部匹配用户的交互行数。普通报表历史、CSV 的 `meta_cohort` 以及 Excel 的口径页保留选人规则。实验报表和独立 Parquet 查询不接受工作台群体。
- `POST /api/experiments/diagnostics` 可另传 `training_cohort` 字符串，仅限当前 ShortVideo 快照且不能同时传 `focus`。响应增加 `training_cohort`，其中 `scope=train_only`、`training_users` 为训练期人数，`users` 为合格测试交集，`targets`、`metrics`、`paired` 按相同冻结榜单复算。原本的整体指标和常规分群不变。见[规则与数据边界](STAGE9.md#用户群体复用)。

## 推荐实验

- `GET /api/experiments` 按来源列出实验。`POST /api/experiment-jobs` 提交 `dataset_id`、`algorithm`、`top_k`、`seed`，支持 `expected_version` 和 32 位小写十六进制 `submission_id`。同一编号及相同配置返回原任务，参数冲突返回 422，版本冲突返回 409。`GET /api/experiment-jobs/{job_id}` 查询，`POST /api/experiment-jobs/{job_id}/cancel` 请求取消。通用同步入口为 `POST /api/experiments`。
- 清华工作台可选 `popularity`、`itemknn`、`bpr`、`hybrid`、`diverse` 和 `lightgbm_rank`。`GET /api/recommendations` 的单用户解释入口限热门和 ItemKNN。`GET /api/ranking-study` 校验已打包研究的来源、版本及摘要。
- `GET /api/experiments/{experiment_id}/cases` 接受 `outcome=all|hit|miss`、`q` 和 `page`，逐位返回已核验榜单。`POST /api/experiments/compare` 每次接受两个 `experiment_ids`，按第二项减第一项做配对。`GET /api/research/index` 返回可核对的证据索引。

### 冷启动与长尾

`GET /api/exploration-study?dataset_id=shortvideo` 接受可选的 `expected_version`。实验按当前完整快照和独立的[滚动窗口协议](STAGE11.md)计算，忽略常规页面筛选。仅支持有精确时间且不超过 20 万行、3,000 位用户的 ShortVideo 版本。

- 成功时 `available=true`，返回 `source`、`fingerprint`、`rules`、`starts` 及 `windows`。每窗 `cells` 按反馈规模和种子区分，`models` 包含五种策略的指标、分组、榜单摘要与相对热门基线的配对差值。比率与区间为原值，展示为百分点时乘 100。缺少分母返回 `null`。
- 样本不适用时返回 `available=false` 和原因。版本冲突或快照校验失败返回 409，其他数据源参数返回 422。每次请求核对快照字节，进程内复用同版本结果。导出仅在浏览器保存聚合 JSON，无单用户 ID 或数据库写入。

### 策略矩阵

`POST /api/experiments/matrix` 只读，接受 `expected_version`、非负整数 `seed` 和按基准在前排列的 `experiment_ids`（1 至 64 个不同编号）。沿用诊断的版本与凭证检查，并要求种子相同。拒绝混入其他来源、协议、目录、K、留出用户或目标时间不同的榜单。不存在返回 404，凭证或版本失配返回 409，跨组或重复编号返回 422。

- 响应保留版本、协议、快照、候选目录与用户目标时间指纹，以及人数、目标数、目录规模、种子和 K。`rows` 按请求顺序返回复算指标，`paired` 是相对第一行的三项准确性差值与按人配对的区间。单位为比例，差值显示时乘 100 为百分点。
- `known_users` 是该模型有至少两个已知分类位置的人数，`diversity_users` 取各行的交集。交集为空时 `diversity` 为 null。`seconds` 只读凭证中有效的正耗时，`same_environment` 仅核对平台、Python 与依赖记录。
- 浏览器按选中的目标求非支配集合，导出 `pulselens-matrix-v1`，包括全组结果、A/B、目标方向、支配来源与实验摘要。可用[第十五阶段的复算命令](STAGE15.md#导出与复算)核对。

### 稳定性复核

`GET /api/experiments/reliability` 只读。参数为 `dataset_id`（默认 `shortvideo`）、可选的 `expected_version` 和布尔值 `download`。读取匹配当前清华开发版本的固定研究。每次读取及下载都校验[预设方案](reliability-plan.json)、[报告](reliability-results.json)、开发快照和六份旧实验凭证，并复查活动版本。服务不会训练模型，也不读取本机留出用户明细。

- 匹配时返回 `{available:true,sha256,report}`。摘要为 `evaluation.digest(report)`。其他来源、未就绪或无配套版本返回 `{available:false,reason}`。版本冲突或凭证不符返回 409。指定 `download=1` 时以 JSON 附件直接返回 `report`，不可用时返回 409。
- `report.holdout` 和 `report.development` 各有独立的样本、协议、候选和目标指纹。每个 `comparisons` 项按 `b − a` 计算。`seeds[].metrics` 为单种子结果，`metrics` 为逐人合并后的统计。差值、区间和标准差为比例值，乘以 100 得百分点。区间在少于 30 人或差值恒定时为空。`supported` 记录该项数值是否满足同向和区间门槛，仅 `plan.primary` 指定的独立留出比较用于决策。
- `timing.rounds` 按执行顺序保存纳秒值和榜单指纹，`timing.summary` 使用毫秒。只比较该批测量，不与历史矩阵的 `seconds` 拼接。边界及重放命令见[第十六阶段](STAGE16.md)。

### 跨窗决策

`GET /api/experiments/windows` 沿用[稳定性复核](#稳定性复核)的 `dataset_id`、`expected_version`、`download` 和响应约定。在同一次只读请求中复核当前版本、开发快照、六份历史凭证、第十六阶段汇总、[跨窗方案](window-plan.json)和[跨窗报告](window-results.json)。来源或版本无匹配研究时返回 `available:false`，冲突、凭证损坏或下载不可用时返回 409。

- `windows` 按日期升序返回。每窗含候选、目标与协议摘要、三种子配对结果、按人平均后的增减人数，以及预热、六轮计时和榜单指纹。日期采用 UTC+8，当日零点含、次日零点不含。各日期用户不交叉。
- `pooled` 按日期等权，用户只在各自日期内重采样。指标和 `minimum_delta` 是比例，页面乘 100 显示百分点。原始计时是纳秒，预算与中位数是毫秒。`decision.review` 仅用于判断是否进入人工复核，实际默认模型不变。
- `download=1` 直接返回锁定报告 JSON。页面试算只使用内存中的副本，试算值不随请求或附件传递。接口不触发训练、计时和版本激活。复算见[第十七阶段](STAGE17.md#复算步骤)。

### 持平诊断与同用户跨周复核

两个只读 GET 均要求 `dataset_id` 与 `expected_version`。匹配时返回 `{available:true,sha256,report}`。来源、就绪状态或当前样本无对应研究时返回 `{available:false,reason}`。版本冲突、读取期间切换、配套证据损坏或不可用时请求下载均返回 409。缺少必填参数返回 422。

- `/api/experiments/sparsity` 仅适用清华 ShortVideo。沿用跨窗决策的凭证链，核对[命中汇总](sparse-results.json)所指的原始报告摘要。返回逐日与合计的四类命中、命中同分和得分变化人数。逐日 `without_day` 为去掉该日后两日等权 NDCG 差值。
- `/api/experiments/weekly` 仅适用 VK-LSVD。核对活动样本、来源记录、来源清单、[方案](weekly-plan.json)及[汇总](weekly-results.json)。活动样本仅用来排除已有用户。请求期间不重新训练或遍历原始周文件。`download=1` 返回原精度 JSON 附件，无响应外层。
- `panel` 为三窗均合格的用户，`bands` 为其历史活跃度分组，`eligible` 为逐窗各自合格人群。仅前两者包含配对变化 `change`。`windows[].flow` 为分组前整个样本的目标排除统计。差值为 BPR 减热门，原值乘 100 转为百分点。差值恒定或少于 30 人时 `interval` 为 null。详见[复算说明](STAGE18.md#复算步骤)。

### VK 动态更新对照

`GET /api/experiments/refresh` 要求 `dataset_id=vk_lsvd` 和 `expected_version`。响应和 `download=1` 附件约定沿用跨周复核。读取时核对来源清单、活动排除快照、上轮报告、[本轮方案](refresh-plan.json)与[匿名汇总](refresh-results.json)。无匹配样本时返回 `available:false`，版本冲突、证据损坏或下载不可用时返回 409。该请求不读逐人榜单，不触发训练。

- `history` 记录前 13 周的抽样和出榜人数。`windows[].flow` 按窗记录目标去向。`arms` 中 `fixed` 与 `model` 限旧目录，`catalog` 与 `both` 开放扩展目录。四组共享全部评估用户和未见相关目标，含目录外目标。
- `coverage` 是可达目标数除以全部目标数。`conditional_ndcg` 仅用有可达目标的人和目录内目标。`seeds` 区分不可达之外的排序未命中与前十命中。`comparisons` 按 `right` 减 `left`，差值乘 100 转成百分点。区间为 null 时不展示置信结论。
- `timing.runs` 第一项是预热，`ns` 保存纳秒原值与各策略对应的计时项，`summary` 汇总其余四轮，耗时单位为毫秒。口径和重放见[第十九阶段](STAGE19.md)。

### VK 重训间隔与挤出

`GET /api/experiments/cadence` 要求 `dataset_id=vk_lsvd`、`expected_version`。复用动态更新的只读校验链，另核对[间隔方案](cadence-plan.json)和[匿名报告](cadence-results.json)。成功返回 `available`、`report`、`sha256`。无匹配版本返回 `available:false` 及原因。版本冲突、校验失败或下载不可用返回 409。用 `download=1` 下载原精度匿名报告，不包含逐人推荐。

- `competition` 为旧动态更新榜单按周次、入榜规则与种子的命中分解。`gain - loss - discount = delta`，依次计新增命中、被挤出命中与留榜降位。各项是归一化得分，乘 100 转为百分点。
- `sample`、`windows` 与 `pooled` 对应另外抽取的用户。各窗评价全体合格用户。全期先对本人合格窗口取平均再对人等权。`comparisons` 使用右组减左组。区间为 null 时不推断方向。
- `exploratory_concentration` 是评分后的附加检查，按窗列出各策略的出榜视频去重数与频次最高的十个视频所占位置比例。先按种子计算再平均，分母是整批出榜位置数。
- `costs` 以毫秒记录五次出榜按轮累计值、中位数、范围及分项。`windows[].runs` 第一轮为预热，纳秒原值仅用于复核。预算为客户端临时试算，不改变报告。详见[复算步骤](STAGE20.md#复算步骤)。

### VK 热度融合

`GET /api/experiments/fusion` 要求 `dataset_id=vk_lsvd` 和 `expected_version`。沿用间隔研究的来源、版本、快照及历史报告链校验，额外核对[融合方案](fusion-plan.json)和[匿名结果](fusion-results.json)。缺参数返回 422，无匹配样本返回 `available:false` 及原因，版本冲突、文件不符或不可下载返回 409。正常返回 `available`、`report` 与 `sha256`。`download=1` 下载报告本身，不含用户标识或逐人榜单。

- `pooled`、`bands[]`、`windows[]` 的 `arms` 为比例，`comparisons` 按方案顺序给出右减左的 NDCG@10 差和 95% 区间。区间可为空。`both_missed` 为 `tied` 中双方所有评分榜单都未命中的人数。无评分用户的组只给边界与人数。
- `windows[].exposure` 按种子、策略记录全体出榜分布。`costs` 记录三批累计毫秒数和中位数。`gates` 给出各项最差比例、逐项结果和总资格。`decision` 限全期第一组比较，取通过门槛且区间支持的策略名、`ineligible` 或 `uncertain`。见[协议与验收](STAGE21.md)。

### VK 未命中与预算

`GET /api/experiments/budget` 要求 `dataset_id=vk_lsvd`、`expected_version`。复核当前版本、快照、来源、历轮凭证及[预设方案](budget-plan.json)和[匿名结果](budget-results.json)。缺参 422，版本冲突、凭证异常或下载不可用 409。没有匹配样本时返回 `available:false` 及原因。正常返回 `available`、`sha256`、`report`。`download=1` 仅下载匿名报告。

- `attribution` 限上一轮用户。`pooled` 为全期，`slices` 分窗口和种子。各有全部评分人群 `all` 和全期双侧未命中人群 `missed`。`stages` 以 `events` 为分母，`deepest` 以 `users` 为分母。`rescued` 是 `hit` 的子集。
- 顶层 `sample`、`pooled`、`bands`、`windows` 属于独立样本，配对方向为右减左。成本 `costs` 记录三批累计毫秒、拟合次数和 BPR 调用人次。`gates` 按最差出榜分布和累计耗时中位数判断。`decision` 仅适用于全期首组比较，双方达标且区间下限严格超过最小收益时为 `supported`，资格不符为 `ineligible`，其余为 `insufficient`。见[验收记录](STAGE22.md)。

### VK 收益保护

`GET /api/experiments/protection` 沿用[多路召回](#vk-多路召回)的参数、版本保护、下载与错误处理。只读核验[保护方案](protection-plan.json)、[匿名结果](protection-results.json)、上轮重排和历轮凭证。

- `pooled` 和 `windows` 各有四组对首位共现 20% 的配对。`comparisons[].balance` 分开原目录和新增目录命中，`loss` 以基准原目录命中为分母，分母为零时 `rate` 和 `passed` 为空。`quality` 为对应范围排序退化检查。
- `windows[].losses.moves` 拆分触发、未触发及分配结果。`decision.policies` 提供全期和各窗联合验收，`new_evidence` 的差值单位是次/人，变化人数不足时区间为空。只有 `decision.primary` 参与预设结论。后续更严格的[敏感性诊断](STAGE26.md#事后诊断)未并入报告。

### VK 个性化重排

`GET /api/experiments/rerank` 沿用[多路召回](#vk-多路召回)的请求参数、版本校验、下载与错误处理。只读核验[重排方案](rerank-plan.json)、[汇总结果](rerank-results.json)和召回名额报告摘要。

- `pooled` 和 `windows` 各有五个策略、六组 `comparisons`。差值按右减左，`regressions` 按命中次数变化拆分 NDCG 下降用户。`decision.supported` 对应全期首组收益及双方门槛，`by_window` 和 `stable` 单列逐窗退化检查。
- `windows[].losses.pairs` 与配对同序，`new` 和 `local` 分列新增及原目录的共同、独得和损失次数。`moves` 仅追踪两组固定候选前移。时钟为毫秒，`gates` 含最差分布和预算。详见[验收记录](STAGE25.md)。

### VK 召回名额

`GET /api/experiments/quota` 沿用[多路召回](#vk-多路召回)的参数、版本保护、空态、下载和错误约定。另核对[名额方案](quota-plan.json)、[归档结果](quota-results.json)与前轮召回报告的关联摘要。

- `pooled` 与各 `windows` 提供六种策略和八组配对。仅全期首组用于 `decision`。每窗 `counts` 为目标次数，`losses` 按分配前名次记录新增目标召回和最终命中，`removed` 只拆解原前十被移除的目标。上轮样本另见 `prior.windows`。
- `regressions` 按前 200 召回变化拆分主比较 NDCG 下降人数。`costs` 含实际来源计数、三轮总时钟与分项毫秒，`gates` 包含分布和累计预算。详见[验收记录](STAGE24.md)。

### VK 多路召回

`GET /api/experiments/retrieval` 要求 `dataset_id=vk_lsvd` 和 `expected_version`。检查当前来源、版本、快照、前期凭证、[预设方案](retrieval-plan.json)与[匿名结果](retrieval-results.json)。缺少必填参数返回 422，版本冲突、文件异常或无法下载返回 409。无匹配样本返回 `available:false` 和原因。正常返回 `available`、`sha256`、`report`。`download=1` 仅下载匿名报告。

- `prior` 是上一轮双侧未命中用户的历史诊断。目标按人、窗口和视频计数，不重复计算种子。`expanded` 表示原目录外但扩展目录可见，`unseen` 表示扩展后仍不可见。
- `windows[].counts` 为新样本目标次数。`new_retrieved` 和 `new_hits` 仅包含新增可达的目标。`arms` 中 `reach`、`recall200`、`recall`、`ndcg` 依次是可达率、前 200 召回率、前十召回率与 NDCG@10，均以比例表示。`pooled` 先按人合并有效窗，再等权平均。配对差为右减左，区间可为空。
- `costs` 按毫秒计三批累计成本，`gates` 记录最差出榜分布和资格。`decision` 分别表示主比较是否证实召回提升、双方是否具备资格、是否满足整体推荐条件。见[验收记录](STAGE23.md)。

### 推荐效果诊断

`POST /api/experiments/diagnostics` 是只读分析。提供 `expected_version` 和按基准、对比排序的 `experiment_ids`，接受 1 至 2 个不同实验。仅限当前 ShortVideo 版本的同快照、同协议、同 K 测试榜单。每次核验快照、实验文件、模型摘要与保存记录，按原评估器复算用户、目标时间、命中与指标。生产训练与数据写入路径不参与读取。

- 省略 `focus` 时返回 `counts`、`catalog`、`overall`、`groups`。各群体按 `activity`、`history`、`interest` 分开，`index` 从 0 开始，`paired` 表示第二项减第一项。区间与差值均为比例，页面乘 100 显示百分点。样本不足 30 人或差值恒定时区间为 null。空组保留人数和空指标。
- 传入 `focus` 对象可获得逐人案例。`axis` 和 `group` 成对提供。`q` 是用户编号子串，`page` 从 1 起。`outcome` 支持 `all`、`hit`（至少一组命中）、`miss`（均未命中）、`different`（仅一组命中，要求两项）。按用户编号排序，返回 `total`、`page` 和 `item`，无匹配项时 `item` 为 null。榜单名次从 1 起。
- 概览新增 `failures`。按人区分训练门槛、全在目录外、目录内均已看过、可用候选不足 K。按目标区分容量下界和排序缺口。两项实验另含 `changes` 的人数与贡献，以及 `targets` 的共同命中、新增、丢失和均未命中。案例新增 `focus.metric=ndcg|recall|precision`，默认 ndcg。`outcome=gain|loss|tie` 按 B 减 A 的符号筛选，`gap_a|gap_b` 按对应模型的排序缺口大于零筛选。除 gap_a 外，新增筛选均要求两项实验。
- 两种响应均保留版本、协议指纹、实验编号和 K。记录不存在返回 404，版本变化、凭证缺失或复算失败返回 409，选择冲突或条件非法返回 422。详细口径参见[第七阶段](STAGE7.md)。

## 通用报表

| 请求 | 约定 |
| --- | --- |
| `GET /api/reports/preview` | 传入分析条件、`kind=overview|behaviors|experiments` 和可选 `dataset_version`。返回 `fields`、`total`、`items`、`trend`、`experiment_signature`。概览显示全部指标，其他类型最多预览前五行。 |
| `GET /api/reports/export` | 兼容旧下载入口。`format=csv|xlsx`，`fields` 可省略或传入按顺序用逗号连接的列名。空字段、重复字段和跨来源字段返回 422。仅明细使用 `q`、`sort`、`direction`。实验集合变化时带旧 `experiment_signature` 的请求返回 409。响应含 `X-Report-ID`。此 GET 会保存生成记录，客户端不自动重试。 |
| `GET /api/reports/exports/{token}` | 只读，不创建导出。进程内无状态为 `pending`，生成时 `writing` 或 `cancelling`，附已写完的主表行数 `processed`、`elapsed_ms` 和 `server_rss_mib`。最近 512 个离开生成阶段的令牌返回 `finished`，包含取消和失败。是否已登记以导出记录为准。 |
| `POST /api/reports/exports/{token}/cancel` | `token` 为下载请求的 `export_id`，32 位小写十六进制。生成中返回 `cancelling`，先于生成到达返回 `cancelled`，已进入发布或已结束返回 `finished`。生成阶段在批次边界与发布前检查取消。 |
| `GET /api/reports` | 按 `dataset_id` 读取历史。每项有 `id`、`name`、`kind`、`dataset_id`、`created_at`、`row_count`、`settings` 及 `reason`。`settings` 缺失时不可还原。概览的 `row_count` 是指标行数，`total` 是筛选观测数。 |

Excel 的主表与 CSV 使用相同的字段顺序。CSV 附加 `meta_` 来源列，百分比按原始小数保存。XLSX 固定首行并添加筛选，概览还含分类和时间汇总。趋势图在浏览器生成 PNG。

## 故障处理

错误正文中的 `detail` 可以是说明文本或校验数组。请求编号见 `X-Request-ID`。工作台对通过通用请求函数发起的只读请求，在网络中断、超时或 408、502、503、504 时最多再试一次。写入结果不明时，先查询任务或历史。导出编号去重限单进程和最近 512 项，进程重启后通过导出记录核对。实验提交编号随数据库任务保留。
