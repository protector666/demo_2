# 数据与研究依据

首次核查：2026-11-12；里程碑 A 更新：2026-11-13。以下区分当前重建版本、历史解析审计和公开一手资料；未下载 VK-LSVD 原始数据。

## 本地数据实况

| 文件 | 大小 | 用途 |
| --- | ---: | --- |
| `../数据集/Gemini_job/interaction_filtered.csv` | 834,754,018 字节 | 已有短视频行为和属性数据 |
| `../数据集/Gemini_job/categories_cn_en.csv` | 31,506 字节 | 三层分类名称映射 |
| `../数据集/Gemini_job/字段描述.xlsx` | 13,378 字节 | 字段说明 |
| `../数据集/数据集2网址.txt` | 56 字节 | VK-LSVD 地址，尚无本地数据 |

2026-11-13 已完成保守重建和完整用户 cohort 数据底座。固定配方 `recover-physical-log-v1` 检查 **4,084,374 个物理数据行**，保留 **4,083,546 行**、隔离 **828 行**；其中669行只在唯一边界和完整结构验证成立时保留异常标题引号的字面值。重建副本有 **649,093 个暂定复合键、7,054 个用户、139,094 个视频**，曝光epoch的东八区日期范围为2022-09-15至2022-09-22。原文件未修改，SHA-256保持一致。来源仍为 **reconstructed_pending_validation**，`upstream_truth_verified=false`；恢复任务成功不等于上游业务真值已确认。

当前工作台使用固定种子42选取的1000用户完整观察窗口 cohort：**600,975 行重建输入 → 94,386 个事件、1,000 个用户、53,809 个视频**。完整窗口指扫描当前重建产物后保留所选用户的可用记录，并执行明确清洗/冲突隔离，不代表完整平台曝光或用户终身历史。最终版本标识以运行清单为准，不在本文写入中间版本号。

目前实际存储为**不可变CSV数据文件 + JSON清单快照**，保存输入/质量证据、内容指纹、规则和种子，并支持指纹检查后的事务恢复。工作台使用有界SQLite，最多激活200,000个事件；超预算拒绝导入，不截断用户窗口。Parquet、DuckDB/Polars和实际MySQL服务验证尚未完成，不能将架构设想写作已实现能力。证据见 [源文件重建](source-recovery.md)、[重建结果](source-recovery-results.json)、[独立验证](recovery-verification.json)及[基础模块同行审查](foundation-peer-review.md)。

### 历史审计：2026-11-12普通解析结果（条件性统计）

原文件有4,084,375个换行符。历史普通CSV解析输出 **4,061,798 条记录**，按 `(user_id,pid,exposed_time)` 合并为 **645,363 个事件键**。审计发现676个title含22,576个换行，全部换行处均匹配日志行前缀，最长字段386,822字符，高度提示引号/字段污染。这些数值只描述当时解析器的结果，不是当前重建版本规模，也不能作为真实原始事件数。详细历史统计保留在 [全文件审计](gemini-full-audit.md)。重建遵循固定规则并隔离歧义行，没有把所有物理换行直接补成已验证事件。

当时前100,000条解析记录包含152个用户、13,416个视频，按 `(user_id,pid,exposed_time)` 合并为16,001个键；其中10,536个键有多个`category_id`，4个键标题不一致。该前缀还包含28个带日志形状嵌入内容的title，涉及6个可见事件键。它仅是有质量警报的历史开发样本，不能代表当前cohort或正式论文结论。分类层级、跨根分类和标签现在由规范层完整保留；多标签统计的合计仍不应解释成额外曝光。

该历史前缀的视频时长范围为4.625–900.59秒，观看时长0–831秒；26,567个解析行、4,597个去重键的观看时长大于视频时长。以上不是当前cohort统计。现规范层继续保留正常重播原始秒数，未截断观看比例须明确标注“含重播”；截断比例和按训练集时长分桶的校准属于下一阶段研究设置。

## 2026-11-13：保守恢复与当前样本

以上前缀/普通CSV解析规模属于12日的历史审计条件。13日固定配方`recover-physical-log-v1`按物理行保守检查，4084374行中保留4083546行、隔离828行，暂定649093事件键、7054用户、139094视频。保留的669行异常标题引号按字面值重新编码，不猜测删除标题字符；日期/小时与曝光epoch不同仅标记并保留原字段。原件SHA256始终不变，状态为`reconstructed_pending_validation`，上游业务真值仍未认证。详见[source-recovery.md](source-recovery.md)。

当前默认研究样本按固定种子42抽取1000个用户，扫描整个恢复文件，600975展开行跨块合并为94386个事件、53809视频；所选用户的可用恢复观察窗口为2022-09-15至2022-09-22，未按事件预算截断。它不是平台全部曝光，来源隔离与结构局限仍存在。全量恢复文件、有限工作台样本和历史前缀样本在页面中分别标明。

规范层现已保留作者、收藏、关注、负反馈、完整分类路径、原click、人口属性、原日期/小时、来源行号和质量标记。已知false与缺失反馈分别记录；同键时长/反馈冲突隔离整个事件，元数据差异标记追溯。作者粉丝数没有曝光时可用性证明，不能默认作为同次预测特征。快照采用不可变CSV+JSON清单和多层SHA256，SQLite提供当前有界查询；尚未实现Parquet/DuckDB或验证实际MySQL服务。

实际产物、独立指标核对与边界见[本轮验证](foundation-verification.md)。下一阶段先统一时间划分、候选和已见过滤，再在新版本重跑模型；旧LightGBM与排名成绩保持历史版本属性。

## 标准字段映射

| 标准字段 | 本地 CSV | VK-LSVD |
| --- | --- | --- |
| user_id | user_id | user_id |
| video_id | pid | item_id |
| event_time / period | exposed_time，Unix秒；分析日期从epoch按Asia/Shanghai派生，原p_date/p_hour另存raw_p_date/raw_p_hour | 文件周次与行顺序；公开交互字段表没有逐行时间戳，不能伪造为精确事件时间 |
| watch_time | watch_time，秒 | timespent，秒 |
| duration | duration，秒 | 关联 items_metadata.parquet.duration |
| liked | cvm_like | like |
| commented | comment，是否发表评论 | 无；open_comments 仅为打开评论区，不能混同 |
| shared | forward | share |
| followed | follow | 无对应关注字段时保持未知 |
| collected | collect | bookmark |
| disliked | hate | dislike |
| raw_click | click原值及已知标记；不作为已验证CTR | click_on_author另有含义，不能对齐为视频点击 |
| author_id | author_id | 关联 items_metadata.parquet.author_id |
| category / category_ids / root_ids / category_paths | 一级主分类及全部分类ID、根分类、层级路径，关联分类CSV | 当前公开元数据字段没有内容分类 |

作者及粉丝数、标签/标题、性别/年龄、手机价格和地域字段已进入规范层与版本快照。原始日期/小时不一致时保留原值并附标记，业务语义尚未确认；不能仅凭不一致就认定损坏。同键观看时长、视频时长或已知反馈冲突按完整事件键隔离，包含跨分块情况；其他标量差异显式标记并保留来源行追溯。反馈的`known_fields`区分未知与明确false，行为率使用标记已知事件作为分母。

本地CSV含`click`，但字段说明工作簿和清华官方README均未给出该字段语义。历史前100,000条解析记录中，它与`watch_time > 3`有13,990行不一致；现在原值通过`raw_click`保留，CTR仍禁用。只有取得明确点击定义、曝光日志完整性和采样说明后才能启用。有效观看仍严格采用`watch_time > 3`，与官方`effective_view`文字口径一致。

## 一手资料与适用范围

- [清华 ShortVideo_dataset 官方仓库](https://github.com/tsinghua-fib-lab/ShortVideo_dataset)：论文 *A Large-scale Dataset with Behavior, Attributes, and Content of Mobile Short-video Platform*，WWW Companion 2025，793–796。官方描述观看时长、有效观看、点赞、评论等字段及三层分类；本地列结构与此高度一致，但原文件的抽样和衍生 `click` 处理过程仍需追溯。
- [VK-LSVD 数据卡](https://huggingface.co/datasets/deepvk/VK-LSVD)：包含有序交互、用户与视频元数据和内容向量。交互行代表向用户展示视频，`timespent`、`duration` 为 uint8，长时长研究需注意 255 秒边界。官方提供 train/validation/test 的全局时间划分及较小 subsamples。建议只下载指定小子集并保留官方划分；不得为了功能演示自动下载全量。
- [RecBole 官方仓库](https://github.com/RUCAIBox/RecBole)：适合作为统一实验适配层，记录模型、数据版本、时间划分、候选集、随机种子及 K。库的示例分割设置不等于本课题应照搬的实验协议。
- [SASRec 作者实现](https://github.com/kang205/SASRec)：ICDM 2018 的序列推荐方法。原仓库基于旧版 TensorFlow/Python；工程集成优先通过统一框架或维护中的实现，不能直接假定作者旧环境适合当前运行环境。
- [LightGCN 作者团队 PyTorch 实现](https://github.com/gusye1234/LightGCN-PyTorch)：SIGIR 2020 的图协同过滤方法。仓库已于 2023-10-17 归档，可作算法依据；正式集成应锁定依赖和实验配置。
- [时长偏差论文](https://arxiv.org/abs/2406.07932)：Zhao 等，*Counteracting Duration Bias in Video Recommendation via Counterfactual Watch Time*，KDD 2024，DOI `10.1145/3637528.3671817`。可作为偏差专题依据；分桶分析只是本项目的观察性诊断，不应宣称已经复现该论文的反事实模型。
- [VK-LSVD 论文](https://arxiv.org/abs/2602.04567)：Poslavsky 等，*VK-LSVD: A Large-Scale Industrial Dataset for Short-Video Recommendation*，2026。

## 可验证的创新方向

1. **交互级数据质量追溯（基础已实现）**：区分物理行、重建行、隔离行与事件，保留来源行、质量标记和不可变版本证据；可在后续论文中验证其可靠性和复现性。
2. **时长偏差与阈值敏感性**：对比原始观看秒数、截断观看比例和按视频时长分桶的归一化指标；用短、中、长视频分组比较推荐结果。分桶边界和归一化参数只能由训练集拟合。
3. **可复现实验凭证**：导出数据文件指纹、采样上限、清洗规则、随机种子、训练测试时间边界、候选集协议、指标值与排除的用户数。不同数据集独立比较。
4. **透明推荐演示**：显示基于历史类别、相邻视频或热门度的真实推荐理由；如果没有训练 SHAP 或深度模型，不显示伪造的解释和分数。

## 论文实验底线

- 里程碑A完成数据基础，不代表统一模型实验已经完成。历史前缀上的LightGBM运行和RecBole准备结果不能作为新cohort成绩；SASRec/LightGCN仍不能在未训练时显示成绩。
- 使用时间划分，所有模型在相同训练、测试和候选集协议下评估；记录冷启动及训练中已经看过的测试视频处理方式。
- 观看时长等交互后信息可作为标签，不能作为同次曝光前的预测输入。
- 离线 Recall/NDCG 不等于线上 CTR 提升；不能从相关性图得出因果结论。
- 标签展开去重、重播保留及连续前缀采样会影响结果，应在数据章节明确报告。
