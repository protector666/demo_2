# 可选的真实算法训练

## VK 按需重排与收益保护

`protection.py` 以同一份首位共现候选和历史证据决定是否前移。`protection_analysis.py` 核对原目录毛损失、前十净命中与新增命中区间。`run_protection.py` 分别负责计时、汇总和下载复算。`protection_probe.py` 是独立的事后诊断，不参与预设裁决。见[第二十六阶段复算步骤](../docs/STAGE26.md#复算步骤)。

## VK 首位共现与个性化重排

`measure_rerank.py` 先冻结三个召回顺序，再从其中两份固定候选分别前移至多一项。`rerank_analysis.py` 核验重排规则、计算成本、成对命中得失、退化人数与各窗下限。`run_rerank.py` 汇总或从原件重建并核验下载报告。见[第二十五阶段复算步骤](../docs/STAGE25.md#复算步骤)。

## VK 召回名额与共现索引

`quota_index.py` 用热度序号压缩共现邻接表。`measure_quota.py` 轮转计时并对照原字典法的完整候选、出榜与来源数量。`quota_analysis.py` 追踪新增目标、退化用户和每条路径的成本。`run_quota.py` 核验两轮榜单及下载报告。见[第二十四阶段复算步骤](../docs/STAGE24.md#复算步骤)。

## VK 多路召回

`retrieval_data.py` 生成历史目录、作者及共现索引。`measure_retrieval.py` 在评分前锁定前 200 与约束前十，按策略计时。`retrieval_analysis.py` 和 `run_retrieval.py` 区分原样本目录缺口和新样本收益，支持下载复算。见[第二十三阶段](../docs/STAGE23.md#复算步骤)。

## VK 未命中与预算

`miss_attribution.py` 重建第二十一阶段候选并核对最终榜单。`measure_budget.py` 在独立样本上比较调用人群与训练时点。`run_budget.py` 计算三批累计成本、约束及配对收益，支持从下载报告重放两批用户。协议与复核命令见[第二十二阶段](../docs/STAGE22.md#复算步骤)。

## VK 近期热度与 BPR 融合

`fusion_data.py` 固定历史分组、倒数名次融合和出榜约束。`measure_fusion.py` 从历史出榜、分段计时，不读取目标窗评分。`run_fusion.py` 调用 `fusion_analysis.py` 与前期配对统计，汇总不同策略的得分、双侧未命中、分布门槛及预算，也可从下载文件重训。见[第二十一阶段复算步骤](../docs/STAGE21.md#复算步骤)。

## VK 重训间隔与新旧视频竞争

`video_competition.py` 重放上一轮动态更新的本地榜单。`measure_cadence.py` 按 `cadence_data.py` 的用户和时间范围出榜，使用 `cadence_timing.py` 按实际到期时点累计计时。`run_cadence.py` 与 `cadence_analysis.py` 负责聚合、按人配对及下载后重训复算。`cadence_concentration.py` 另按已冻结的出榜列表复核集中度。数据要求和命令见[第二十阶段](../docs/STAGE20.md#复算步骤)。

## VK 动态更新对照

`run_refresh.py` 在被评估窗口前分别生成四种策略的榜单。`refresh_data.py` 复用上轮抽样与训练规则，排除工作台和上轮完整样本。`refresh_analysis.py` 保留目录外目标，按用户配对。`refresh_timing.py` 分开测量已见集合、更新准备、拟合和整批出榜。重放命令、证据与局限见[第十九阶段](../docs/STAGE19.md#复算步骤)。

## 持平原因与同用户跨周复核

`replay_sparse.py` 复用第十七阶段三组快照和榜单，拆分未命中及命中同分。另由 `run_weekly.py` 读取 VK 官方训练周的独立样本，先用 `weekly_data.py` 冻结候选、已见集合与榜单，再用 `weekly_analysis.py` 逐窗评分和按人配对。两种来源的结果分开解释。命令、数据要求和报告指纹见[第十八阶段](../docs/STAGE18.md#复算步骤)。

## 跨窗决策复核

[第十七阶段](../docs/STAGE17.md#复算步骤)沿用 `requirements-reliability.txt`。用 `window_data.py` 从核验过的来源构建三个互斥用户组，`run_window_validation.py` 在各自窗口拟合并重放。普通工作台只读取[已冻结汇总](../docs/window-results.json)，无需生成用户文件或重新计时。

## 独立留出复核

推荐实验室直接读取[匿名汇总](../docs/reliability-results.json)。在独立研究环境中重放或测量时，另安装 `research/requirements-reliability.txt`，按[第十六阶段复算步骤](../docs/STAGE16.md#复算步骤)核对输入与输出目录。`reliability_data.py` 生成独立样本，`run_reliability.py` 支持校验下载文件或在新目录重新计时。原有报告、榜单与当前数据库均不需要覆盖。

## 1.6：冻结结果的分组诊断与论文报告

`robustness.py`只用训练段拟合活跃度/视频时长分位，保留同边界与空组；`run_robustness.py`从1.5保存的Top10列表计算用户队列或目标子集Recall/NDCG、逐种子配对区间与三种子汇总，没有新的模型训练、推理或测试选参。目标数量分组是事后诊断，时长组用户可重叠，不能沿用原全目标分母。空组为null，n<30、无观察命中和退化区间分别提示。

默认库已有完整报告，通常只需在报表中心读取、阅读和下载HTML/Markdown/CSV凭证包。独立只读入口：`python scripts/verify_robustness.py --study-id f7da01c37cdf482ab5475233b2a55ad0 --database backend/data/pulselens.db`。实际结果、统计限制与复核见[1.6验证](../docs/robustness-verification.md)。

## 1.5：复用模型的类别与作者重排

`diversity.py`只从训练事件构建多根类别和唯一已知作者元数据，从保存的BPR因素重建完整目录前100个未见候选，贪心重排Top10。λ=0精确复现原排序；未知信息不贡献固定分母的多样性目标，条件指标和支持量单独报告。`run_diversity.py`固定五点验证网格，在验证NDCG保留95%的方案中最大化类别/作者目标；只评价最终选中的测试配置，不重训模型，不承诺测试准确性保留95%。

默认库已有三个种子42/7/2026的完整重排研究，页面在推荐实验室。模型和候选、训练元数据、完整验证网格/选中测试逐用户结果均有哈希凭证；通常只需读取和下载，不需要重新计算。独立入口：`python scripts/verify_diversity.py --study-id f8cf213fb0b9480dabaf6fa2c343c79e --database backend/data/pulselens.db`。结果和限制见[1.5验证](../docs/diversity-verification.md)。这三个重排运行保存为独立研究，未冒充三次新模型训练。

## 1.4：逐用户正例对数匹配

`matched_labels.py`从raw/multi训练正例池保留必要的明确正反馈，并以固定种子SHA256顺序选择其余对，精确匹配duration/combined每位训练用户的不同正例视频数量；不读取验证/测试选标签。`run_matched.py`复用冻结BPR验证选择器；保存模型、完整抽选向量、对集合与校准NPZ。选样种子等于训练种子，三次联合实现不能独立估计标签抽样方差；最终所选轮数可能不同，真实更新量另列。

默认库已有三种子两组控制共6次新增训练及原目标组6次复用，不需重复训练。应用入口为“时长偏差研究”中的等量对照区。实际结果、独立验证命令与限制见[1.4验证](../docs/matched-verification.md)。`python scripts/verify_matched.py --study-id 42c575f51dc34c559f9257babea29e08 --database backend/data/pulselens.db`只读复核；`python research/run_matched.py --variant matched_duration --seed 42 --persist`会新增单臂真实训练，不能单独替代完整研究清单。

## 1.3：固定目标的训练标签消融

`duration_calibration.py`只用训练事件拟合时长分位桶和截断观看比例的上侧ECDF，q=.75预先固定，保留明确点赞；`run_ablation.py`支持`duration`、`multi`、`combined`，原始控制来自同协议的BPR。所有评价用户、目标、候选与历史冻结，各组相同模型搜索范围，参数只由验证选择。训练正例量不同，不声称梯度更新量相同。

应用“时长偏差研究”可运行完整三种子四组任务，也可单独运行 `python research/run_ablation.py --variant duration --seed 42 --persist`；单臂调用会新增实际实验，不自动构造完整研究清单。默认库已有完成的12运行研究，通常无需重复训练。独立核对入口：`python scripts/verify_ablation.py --study-id e9b6ad524d3f497cad01bab1ef5253f1 --database backend/data/pulselens.db`。设计、实际结果和限制见[1.3验证](../docs/ablation-verification.md)。

## 1.2：当前版本的统一排名实验

2026-11-13新增`research/bpr.py`与`research/run_bpr.py`。BPR-MF是成熟成对排序算法的本地NumPy实现，与应用Popularity/ItemKNN共用`app.evaluation`协议，使用不同时间戳70/15/15边界、训练曝光目录、训练已曝光过滤、全部合格用户和每用户全部不同的新颖相关目标。验证和测试均冻结训练历史；不会吸收验证反馈再评价测试。

BPR只使用训练正例拟合因素与偏置，固定种子控制随机初始化/抽样；用验证集选择16/32因素、0.002/0.02正则和10/30轮，测试在选择完成后仅评价一次。应用中可通过实验任务运行并取消；没有安装或运行SASRec/LightGCN。

```powershell
# 从项目根目录运行。--persist 保存完整不可变实验凭证及模型；不改变当前数据版本。
.\.venv\Scripts\python.exe research/run_bpr.py --seed 42 --top-k 10 --persist --output research/outputs/bpr-current.json
# 独立读取保存的NPZ并核对完整指标与20个用户的排序
.\.venv\Scripts\python.exe research/verify_bpr.py --result research/outputs/bpr-current.json
```

`--persist`入口使用`DATABASE_URL`指向的当前数据库，要求该版本有不可变快照SHA256。它保留完整协议、验证搜索、逐用户目标与排名、用户bootstrap区间、参数和代码/环境凭证；模型为无pickle的NPZ并有文件哈希。省略`--persist`只生成探索性JSON和NPZ，不登记应用实验，也不生成完整逐用户证据包。

BPR训练中的未观察候选是学习假设，不是已证实的负反馈。用户bootstrap不涵盖随机训练、来源缺陷或平台曝光策略的不确定性。当前来源仍为重建待上游核验，不能凭离线分数声称CTR提升。具体设计、实际种子结果及验证见[研究记录](../docs/evaluation-research-notes.md)。

以下LightGBM及RecBole入口为既有独立研究流程。它们尚未改为调用新的统一排名评估器，不能把其旧成绩与当前统一排名结果直接混排。

主应用不依赖 PyTorch 或 LightGBM。这里提供独立、实际训练的研究入口；缺少依赖或样本不足会明确退出，不生成演示分数。`--prepare-only` 仅验证数据和协议，输出状态为 `prepared_only`，没有模型成绩。

## 先导出标准交互

从应用报表中心导出行为明细 CSV，保存到 `research/outputs/canonical.csv`。需要 `user_id,video_id,watch_time,duration,event_time`；可包含 `liked,category,period`。`event_time` 为 Unix 秒，优先于 `period`。只有日期时会按整日分组，不能构造日内先后顺序。输入应已经完成标签/分类展开去重；脚本仍会按用户、视频、时间去重，发现冲突则停止。若含 `dataset_id`、`meta_dataset_version`，逐行验证它们属于单一且非空的数据集版本；写入输出的 `protocol.source.dataset_id/dataset_version`。若导出标明 `meta_precise_time=false` 或为空，拒绝使用生成行号代替时间。

在 `demo_2` 目录运行，所有命令的输入、输出均为本地文件：

```powershell
New-Item -ItemType Directory -Force research/outputs
python research/train_lightgbm.py --input research/outputs/canonical.csv --output research/outputs/lightgbm.json --prepare-only
python research/run_recbole.py --input research/outputs/canonical.csv --model SASRec --output research/outputs/sasrec.json --prepare-only
```

连续文件前缀可能只包含少量用户，验证/测试中的视频也可能大多是冷启动。RecBole 准备阶段如果没有合格的已知用户和已知视频，会要求扩大样本，不能编造评估结果。

## LightGBM 行为预测

```powershell
python -m pip install -r research/requirements-lightgbm.txt
python research/train_lightgbm.py --input research/outputs/canonical.csv --target effective --seed 2026 --output research/outputs/lightgbm.json
python research/train_lightgbm.py --input research/outputs/canonical.csv --target liked --seed 2026 --output research/outputs/lightgbm-liked.json
```

严格按全局不同时间点的 70%/15%/15% 边界划分，同一时间戳不会跨分区。预测目标为 `watch_time > 3` 或 `liked`；可用 `--target engaged` 选择 `watch_time > 3 OR liked` 以匹配主应用基线相关性口径。输入特征仅有已知的视频时长、训练集定义的类别及此前用户/视频历史统计。同时间戳先计算全部特征，再更新历史；验证和测试历史冻结在训练结束，完全不使用其标签更新统计。类别映射仅拟合训练集，未知类别映射 0。

用验证集 logloss 早停，测试集仅报告最终 AUC 和 logloss。测试只有单一类别时 AUC 为 `null` 并附原因。输出包括模型 `.model.txt`、JSON 协议、输入 SHA-256、随机种子、依赖版本、实际指标和按训练增益计算的特征重要性。增益不是 SHAP，不代表因果贡献。

2026-11-12 已用本地真实文件前 100,000 行清洗得到的 16,001 个交互验证 LightGBM 入口。`research/outputs/lightgbm-sample.json` 记录种子 2026、训练 11,203 条、验证 2,643 条、测试 2,155 条；测试 AUC 约 0.6743、logloss 约 0.5515。该结果只验证当前连续样本上的真实运行，不是全数据集基准或算法提升结论。

## SASRec / LightGCN

建议使用单独的 Python 3.10 或 3.11 虚拟环境；这是为隔离旧版框架依赖作出的工程选择，不是上游对所有依赖组合的兼容性认证。约束文件提供 RecBole 1.2.1、PyTorch 2.5.1、NumPy 1.26.4 等保守固定组合。当前项目没有安装或实测这一大型可选环境，因此正式论文训练前需先进行小规模运行核对。CUDA 用户应先按 [PyTorch 官方版本安装页](https://pytorch.org/get-started/previous-versions/#v251) 选择相应 CUDA 构建，再安装其余依赖。

```powershell
py -3.11 -m venv .venv-recbole
.venv-recbole/Scripts/python -m pip install -r research/requirements-recbole.txt
.venv-recbole/Scripts/python research/run_recbole.py --input research/outputs/canonical.csv --model SASRec --epochs 20 --seed 2026 --output research/outputs/sasrec.json
.venv-recbole/Scripts/python research/run_recbole.py --input research/outputs/canonical.csv --model LightGCN --epochs 20 --seed 2026 --output research/outputs/lightgcn.json
```

有 CUDA 时可加 `--use-gpu`；不指定则使用 CPU。默认种子为 2026；论文应至少多次换种子运行后报告均值和波动。不同算法的训练轮数和参数仍需在独立验证实验中选择。

协议细节：

- 脚本先生成显式 `train/valid/test.inter` benchmark 文件，确保时间边界一致。仅使用训练中至少出现两次不同视频正反馈的用户和训练正反馈视频目录；冷用户、冷视频、重复已见视频的排除数量写入协议。
- 正反馈默认 `watch_time > 3`，可选 `--target liked` 或 `--target engaged`（`watch_time > 3 OR liked`）。训练中每个用户视频组合保留最早正反馈；SASRec 训练使用严格更早时间的序列，首条无历史的交互只作为上下文。
- 验证、测试分别取每个用户第一个合格的新视频正反馈。SASRec 的输入历史冻结为训练序列，不吸收验证或测试反馈。
- 两模型均通过 RecBole 真正训练，使用固定轮数，不根据测试集选择轮数。最终用同一个评估函数做全训练目录排序：验证屏蔽训练已见视频，测试屏蔽训练和验证已见视频；屏蔽 padding；报告 Recall@K、NDCG@K 和目录覆盖率。每个用户只有一个正例，Recall@K 等于命中率。
- 该评估只描述暖用户、新视频目标，不能推论冷启动效果或线上 CTR。候选目录、排除规则和 K 与主应用基线不完全一致时，不能直接把分数放入同一排行榜；应先用相同协议重跑基线。

输出目录保存输入指纹、完整配置、时间边界、三分文件、检查点、实际指标和包版本。模型成功训练才写 `completed` 状态；`*.protocol.json` 是准备记录。

## 依赖较少的验证

```powershell
python -m unittest discover -s research -p 'test_*.py'
python -m compileall -q research
```

验证覆盖同时间戳防泄漏、未来反馈不改变过去特征、验证反馈不更新测试历史、日期与精确时间优先级、交互去重、显式序列与新视频候选协议。

## 官方依据

- [RecBole 评估设置](https://recbole.io/docs/user_guide/config/evaluation_settings.html)：时间排序和全候选排名配置。
- [RecBole 序列数据集源码](https://github.com/RUCAIBox/RecBole/blob/master/recbole/data/dataset/sequential_dataset.py)：benchmark 模式需要显式历史序列，本脚本据此生成 `item_id_list`。
- [RecBole 包信息](https://pypi.org/project/recbole/1.2.1/) 与 [官方仓库](https://github.com/RUCAIBox/RecBole)。
- [LightGBM Python 官方指南](https://lightgbm.readthedocs.io/en/latest/Python-Intro.html)：训练、验证早停、模型保存及类别特征接口。
