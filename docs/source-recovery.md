# Gemini_job 源文件的保守重建

本流程生成独立的重建副本，不修改 `数据集/Gemini_job/interaction_filtered.csv`。重建状态为 `reconstructed_pending_validation`，始终保留 `upstream_truth_verified=false`。原始文件的生成流程和官方来源仍需另行核对。

## 证据与规则

此前普通 CSV 解析把部分后续日志吸入标题：标题内出现了满足原日志前八个数值字段结构的行前缀。对前200,000个物理数据行的独立检查发现：199,941行可被严格CSV解析为28列，59行存在不闭合的标题引号，且具有唯一的28个字面字段边界。

固定配方 `recover-physical-log-v1` 只适用于经核对的完整28列标题。它按以下规则处理每个物理行：

1. 优先使用 Python 标准库的严格 CSV 解析。合法的逗号、成对引号和转义引号按CSV规则保留。
2. 严格解析失败或列数不对时，只有恰好27个字面逗号、前18个固定数值/布尔字段和尾8个字段均通过验证、标签字段可独立无歧义解析、异常位于标题引号时，才保留标题的原始引号字面值并重新编码成合法CSV。
3. 额外分隔符、无法确定的标签引号、非法UTF-8、非法数值/布尔/日历字段等进入隔离文件。不会猜测哪一个逗号属于标题，也不会自动删除全部引号。
4. 无法确定边界的合法多行文本也保守隔离；配方不承诺恢复一般CSV的任意多行记录。即使物理行恰好呈日志结构，也不能仅据此证明上游业务语义，因此重建副本始终待源文件验证。

字段验证覆盖匿名ID、分类层级、10位曝光epoch、非负观看时长与正视频时长、7个反馈布尔值、合法日期及0–23小时等。`p_date/p_hour` 与曝光epoch在东八区的日期/小时不一致时，**保留原值并附标记**；两者可能描述不同日志阶段，不能直接认定为损坏。后续分析日期应显式从曝光epoch派生，并继续保留原字段用于追溯。

同一 `(user_id,pid,exposed_time)` 的不同反馈在重建CSV中全部保留，清单报告冲突数。去重、冲突隔离、用户抽样和模型训练由后续有版本的数据治理步骤执行。

## 文件与追溯

输出固定在 `backend/data/versions/source-recovery/`：

- `recovered.csv`：原28列以及 `source_line`、`source_byte_offset`、`source_byte_length`、`source_raw_sha256`、`recovery_method`、`source_status`、`source_quality_flags`。
- `quarantine.jsonl`：原因、标记、同样的行号/偏移/哈希，以及原始物理行的base64副本。该文件是本地敏感数据产物，不由公开API返回。
- `manifest.json`：源文件与输出的SHA-256、方法和隔离计数、暂定复合键/用户/视频规模、时间范围以及验证局限。`status=completed` 仅代表重建任务完成，不代表来源已经验证。

源行号从1开始，字节偏移从0开始，单行SHA-256包含原始换行字节。处理前和完整读取结束时校验源文件SHA-256、大小及修改时间一致。输出通过标准CSV写入器重新编码；清单最后原子发布，未完成的临时文件不会作为已完成版本导入。

## 运行与接口

在 `demo_2` 中运行：

```powershell
.venv/Scripts/python scripts/recover_source.py --recipe recover-physical-log-v1 --scan-only --max-lines 200000
.venv/Scripts/python scripts/recover_source.py --recipe recover-physical-log-v1
```

已经存在清单时默认拒绝覆盖；需要重跑派生产物时显式使用 `--overwrite`，原始文件仍只读。模块入口为 `recover_source(source_path, output_dir, recipe=..., progress=...)`；只读抽样入口为 `scan_physical_source`。原始样本导入可复用 `title_quality_flags` / `detect_contaminated_title` 隔离可疑事件。

## 验证

```powershell
.venv/Scripts/python -m pytest backend/tests/test_source_recovery.py -q
```

测试覆盖合法引号与逗号的往返一致性、异常标题引号字面保留、额外分隔歧义隔离、标签异常不冒充标题问题、非法字段、日期/小时差异保留、源文件不变、哈希与偏移可回放、反馈冲突不丢弃、合法多行文本的保守处理和固定配方约束。

## 本次实际运行结果（2026-11-13）

| 项目 | 数量 |
| --- | ---: |
| 物理数据行 | 4,084,374 |
| 保留到重建CSV的行 | 4,083,546 |
| 隔离的歧义行 | 828 |
| 严格CSV合法行 | 4,082,877 |
| 标题引号字面恢复行 | 669 |
| 暂定唯一复合键 | 649,093 |
| 匿名用户 | 7,054 |
| 视频 | 139,094 |

828行均因分隔符/多行边界歧义被隔离。3个复合键存在反馈差异，其各行均保留；后续导入需隔离这些冲突键。733,657行记录小时、291行记录日期与曝光epoch的东八区分量不一致，仅标记保留，不能据此断言数据损坏。

重建后的曝光日期窗口为2022-09-15至2022-09-22。此前普通解析统计的日期窗口和用户/视频规模会因被吸入标题的记录而偏小，应以已注明版本和状态的重建产物重新计算。

原文件SHA-256：`eb0ff7e8c3cf3991dc6337aa7a4bef7d92ecb7fea0afa44fb1a8435708abf674`，前后保持一致。重建CSV SHA-256：`3f1b717bcd085d4fbfe53cac1772cffc0c6fd5ee01d377bad0712602bfd8efe8`。

16个恢复回归测试通过；仅在临时副本中故意移除标题开引号，保留字面值的回归测试确实失败，生产文件未作变异。实际产物无残余标题换行或嵌入日志标记。完整聚合证据见 `source-recovery-results.json`；独立全产物验证由单独脚本完成。
