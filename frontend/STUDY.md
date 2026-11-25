# 固定目标的训练标签研究界面

## 类别与作者多样性重排

`DiversityStudy.vue`位于推荐实验室，在普通实验入口之后、已保存实验列表之前。它读取`/diversity-studies`和`/diversity-study-jobs`，独立保存未完成任务的sessionStorage键；任务复用已有原始BPR模型，不重新训练。日期、类别与完播阈值不进入研究查询。

研究清单为`diversity-reranking-v1`。固定每用户前100个BPR未看过候选，重排出Top10；评价目标与训练已见过滤仍固定。每个种子的完整验证曲线展示λ=0/.1/.2/.3/.5，横轴为验证多样性目标，纵轴为验证NDCG@10；绿色点是验证选择，灰色点未满足原验证NDCG的95%下限。这个约束不保证测试表现，界面不提供测试参数曲线或测试调参滑块。

主表比较三种子原排序与各自验证选中重排的均值和样本标准差。配对折叠保留训练种子、独立bootstrap种子及Recall/NDCG差值区间。元数据折叠显示训练目录中的类目/作者可用量、列表已知位置占比、类别配对覆盖、条件分散度、熵与HHI；未知信息不贡献主多样性目标，作者缺失不视为同一个作者。列表样例固定取排序前三位测试用户，不按效果挑选，目标标签只代表固定评价相关日志。

`diversityStudyIssues`核对固定协议/配方、三种子及原模型引用、训练段元数据、验证选择边界、完整网格、可行条件与最佳目标/较小λ平局规则、λ=0基线一致、配对区间与方向、真实指标及列表样例。可行条件采用冻结的1e-15容差。凭证不完整时不显示结果、不开放整组导出；缺失指标不会显示为零。新增15项测试，前端共40项通过。隔离副本删除“测试不得用于选择”的守卫，已有测试准确失败，正式源文件不变；记录见`.runtime/diversity-ui-mutation/result.json`。

研究入口位于时长偏差页的`AblationStudy.vue`，与原有分组图和阈值描述统计分开。研究只按当前数据源读取保存的完整研究，不读取日期、类别或完播滑块作为评价条件。

四组矩阵由两个布尔训练因素构成：`duration_calibrated`和`multi_behavior`。每组显示同一批种子的均值和样本标准差，明确标准差不是用户bootstrap区间。折叠明细保留每个种子的实际成绩、训练正例数、实验JSON以及相同用户的配对差值区间；单次区间为正不会自动宣布总体算法提升。

## 连接约定

- `GET /api/studies?dataset_id=...`：保存研究的摘要数组，至少有`id/created_at/dataset_version`。
- `GET /api/studies/{id}`：完整已验证研究，包含`status/dataset_id/dataset_version/snapshot_sha256/protocol_fingerprint/top_k/seeds/counts/variants/calibration/conclusion/limitations`。
- `variants`必须恰有四个因素组合，且每组`runs`包含相同种子。`aggregate`各指标为`{mean,std}`；`paired`每项保存互不混淆的`seed/training_seed`与`bootstrap_seed`；每种子含`metrics.{recall,ndcg}.{difference,ci_lower,ci_upper}`。
- `runs`保留`seed/experiment_id/metrics/training_summary`。实际训练凭证采用`raw_positive_events/selected_positive_events/..._pairs`，以及`retained_history.test`中的全部评价用户数和零/一个训练正例用户数。稀疏训练历史不从固定测试分母删除。
- `GET /api/studies/{id}/bundle`：整组ZIP复现包；每个运行另链接已保存实验JSON。
- `POST /api/study-jobs`：`{dataset_id,top_k:10}`，服务固定种子42、7、2026。
- `GET /api/study-jobs/{id}`及`POST /api/study-jobs/{id}/cancel`：状态、日志、错误、`cancel_requested`、完成后的`study_id`。当前标签页用sessionStorage恢复未完成任务的状态查询。

取消保留已经完成的子实验，未完成整组研究不显示为完整研究。未知标签不推断成否定，缺失指标不显示为零；研究凭证、种子或因素不完整时，矩阵及整体导出禁用并显示原因。

实验列表和详情依据明确保存的`config.ablation_variant`显示标签。没有该字段的旧结果不猜测训练变体。`EvaluationEvidence.vue`展示原始/本组正例数、增加/移除量、标签哈希和固定测试队列中的稀疏训练用户，避免把更换评价分母误当训练收益。

## 检查

前端15个Node测试通过，包含原7项实验比较测试和8项研究因素、种子、未知凭证、离散度、差值区间与稀疏历史及训练/重采样种子一致性测试。隔离副本中关闭研究协议一致性限制后，对应断言失败；正式文件哈希未变。生产依赖审计当次0已报告漏洞。

实际研究API及浏览器操作由集成验证记录补充。此文件不声称分组观看图或训练分位标签已经实现因果时长去偏。

## 逐用户正例数量匹配对照

`MatchedStudy.vue`位于原四组矩阵之前。两行分别比较时长校准与等量观看正例、联合标签与等量多行为正例；每用户去重后的正例视频数量相同，保留所有必须保留的显式正向互动。复用原研究的时长组、联合组各3次运行，仅新增两种对照各3次训练。均值与样本标准差同屏对齐，匹配明细保留正例事件量、所选轮数与三元组更新次数，避免把正例对数相同误解为完全相同的优化过程。

接口使用`/matched-studies`和`/matched-study-jobs`，路径结构与原研究一致。完整清单`schema`为`matched-support-v1`，保存`parent_study.id/manifest_sha256`，`comparisons`中的两项身份为`duration`及`combined`。各运行保存独立的目标实验与匹配对照实验ID、共同协议指纹、相同种子、`paired.metrics`以及`support`。差值方向固定为“时长筛选 − 等量随机筛选”。

新研究复用`StudyRunner.vue`的队列、取消、刷新恢复逻辑，并使用独立sessionStorage键。`matchedStudyIssues`在研究未完成、协议缺失或不一致、训练种子与bootstrap种子混淆、全局正例数相等但逐用户不等、显式互动保留凭证缺失、差值方向冲突或配对区间缺失时禁用结果与整组导出。前端新增10项测试，连同原15项共25项通过。真实清单`42c575f51dc34c559f9257babea29e08`通过上述检查；全部12个配对指标区间包含0，界面不宣称算法提升。浏览器整合结果由主验证记录补充。

实际清单 f8cf213fb0b9480dabaf6fa2c343c79e 已通过前端完整检查，选中强度为42/.2、7/.5、2026/.5。验证图按保存验证点范围显示，数值与下限不变；测试准确性六个配对区间均包含零，界面保留中性结论。当前集成证明在.runtime/diversity-ui-integration.json。

## 分组稳健性与论文实验报告

`RobustnessStudy.vue`位于报表中心的普通CSV/Excel导出之前。它读取保存的多样性重排结果，提供训练活跃度、测试目标数量、目标视频时长三个视角。每次只展示一个模型种子和一个准确性指标的配对用户区间；没有把三个种子合并为三倍用户数，也没有按分组成绩重新选模型或重排强度。三种子均值与样本标准差在独立折叠表展示。

接口为`/robustness-studies`和`/robustness-study-jobs`，路径结构延续已有研究。完整清单`schema`为`subgroup-robustness-v1`，通过`source_study.id/manifest_sha256/recipe_fingerprint`绑定原研究，保留共同`protocol_fingerprint`和新的分组`recipe_fingerprint`。`dimensions`包含`activity`、`target_count`和`duration`；固定组数为4、3、5，时长未知组即使为空也保留。

训练活跃度与时长边界只使用训练信息；目标数量明确标为`test_targets`的结果后诊断。时长分组保留原Top10列表和K，只以该组目标计算Recall/NDCG。同一用户可以在多个时长组出现，界面不要求其用户数相加等于总体，但每个维度的目标对总数必须保持一致。其他两个维度的用户组互斥。空组保持null并显示“未定义”，不把缺少样本显示为零效果；少于30用户标记“样本较少”。即使用户数较多，没有命中或差值没有波动也可能出现退化区间，界面提醒不能据此证明总体无差异。

报告入口可以直接阅读固定来源的HTML报告，也可下载Markdown、CSV表格与完整分析凭证ZIP。所有读取/任务/导出沿用已有队列与刷新恢复方式，独立sessionStorage键，普通报表当前筛选不改变这份固定分析。真实分组凭证不完整、来源/种子不一致、时长分母或重叠标记错误、空组伪造零值、支持量缺失时，结果与整组导出禁用并显示原因。

前端新增13项Node测试，全套53项通过。隔离副本删除时长用户重叠守卫后，预期断言失败，正式源码不变，证明在`.runtime/robustness-ui-mutation/result.json`。实际清单`f7da01c37cdf482ab5475233b2a55ad0`（SHA256 `eb314c4c33ff5a66ec2fce24a619a11774811ac81efd0f618ee6ca2cfe62096f`）通过完整前端守卫，`issues=[]`。66个非空组/种子/指标区间均包含零，未知时长组的6个指标观察保持未定义；6个无命中指标观察和16个退化区间按实际支持量显示中性提醒。训练活跃度用户数55/107/141/185，目标数量用户数103/206/179；时长用户数223/276/316/358互相重叠，目标对564/665/762/911分开计数。集成证明在`.runtime/robustness-ui-integration.json`。生产构建通过，最终浏览器验证由主记录补充。
