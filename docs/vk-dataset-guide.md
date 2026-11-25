# VK-LSVD 数据接入与使用

更新于 2026-11-18。VK 与 ShortVideo 分别保存数据版本、匿名 ID 和分析结果。VK 的独立推荐评估见 [VK 评估指南](vk-benchmark-guide.md)。

## 用户画像与带分类的数据源

1.14.1 的 VK 画像沿用 ShortVideo 的统计和观看记录布局。时长分布按当前筛选的全部用户观看记录统计，各分组使用视频时长（秒）：(0, 15]、(15, 30]、(30, 60] 和 (60, +∞)。缺失或无效的时长归为未知。记录使用官方周次降序排列，并显示原始作者 ID、观看与视频时长、来源分片和零基行号。

VK 发布的视频元数据包含视频 ID、作者 ID、时长和训练交互排名。可选内容向量用于相似性计算，公开字段没有可展示的标题与语义分类。[VK-LSVD 官方数据卡](https://huggingface.co/datasets/deepvk/VK-LSVD)

适合以独立来源提供内容画像的公开数据集：

- **KuaiRec 2.0** 适合优先接入观看画像。日志含用户、视频、观看与视频时长、时间戳，配套文案和多级分类可按 `video_id` 关联。官方压缩包约 432 MB，交互表没有真实点赞标记。[字段说明](https://kuairec.com/) · [Zenodo 文件](https://zenodo.org/records/18164998)
- **KuaiRand-Pure** 适合还要分析点赞、关注、收藏等反馈的场景。日志含用户、视频、时间戳与播放时长。官方补充文案和多级预测类别使用 `final_video_id`，需要核对目标子集的 ID 覆盖。整套文案与分类补充文件约 6.9 GB。[字段说明](https://kuairand.com/) · [Zenodo 补充文件](https://zenodo.org/records/18159199)

## 文件检查结果

已下载 `deepvk/VK-LSVD` 的 `ur0.01_ir0.01` 子集，共29个文件：

| 文件 | 数量 | 用途 |
| --- | ---: | --- |
| `subsamples/ur0.01_ir0.01/train/week_00.parquet` 至 `week_24.parquet` | 25 | 官方训练周 |
| `subsamples/ur0.01_ir0.01/validation/week_25.parquet` | 1 | 官方验证周 |
| `subsamples/ur0.01_ir0.01/test/week_26.parquet` | 1 | 官方测试周 |
| `metadata/items_metadata.parquet` | 1 | 关联视频时长、作者 |
| `metadata/users_metadata.parquet` | 1 | 关联用户属性原始编码 |

当前路径是 `E:\codex\短视频系统2.0\数据集\Gemini_job\VK-LSVD`。也支持同级 `数据集\VK-LSVD`，保留仓库内部目录结构即可，无需移动当前文件。本阶段不需要 `item_embeddings.npz`。

29个文件与固定官方 revision `084a18386e149a454dd6dbe0123478e75c6b09ce` 的 Git LFS 内容 SHA256 一致。独立检查覆盖完整4,044,900条交互、90,178个用户、125,018个视频，所有交互均能关联用户与视频元数据，没有缺失或零视频时长。逐文件SHA、字段类型、空值、范围与关联结果见 [源文件核验报告](vk-source-verification.json)。文件字节匹配只证明与该次官方发布一致，不能证明平台曝光完整、反馈无偏或业务真值已经独立核实。

## 建立工作台样本

启动 `start.cmd`，在“数据管理”选择 **VK-LSVD**，点击“核验并激活 VK 用户样本”。默认选择1,000名训练用户、种子42。导入会重新核对29个文件的SHA，再读取这些用户在全部27周中的记录，并关联元数据。

默认样本为43,158条观测、1,000个用户、16,575个视频：

| 官方划分 | 周次 | 样本行数 |
| --- | --- | ---: |
| train | week_00–24 | 39,558 |
| validation | week_25 | 1,867 |
| test | week_26 | 1,733 |

用户按 `SHA256(seed:user_id)` 排序，从训练分片用户池中选取；不依据验证或测试表现选用户。完整窗口限于已下载子集，不代表这些用户的平台全部历史。超过200,000行时整个导入拒绝发布，应减少用户数；不会截断用户记录。源文件全程只读，ShortVideo 的版本和既有研究保留。

也可在 `demo_2\backend` 目录执行：

```powershell
..\.venv\Scripts\python.exe -m app.cli import-vk --cohort-users 1000 --seed 42 --max-events 200000
..\.venv\Scripts\python.exe -m app.cli versions --dataset-id vk_lsvd
```

可用 `--source-root "E:\codex\短视频系统2.0\数据集\Gemini_job\VK-LSVD"` 显式指定根目录；`--snapshot-only` 仅保存快照，不激活。快照位于 `backend/data/versions/vk_lsvd/<version>/`，包含CSV、清单与SHA凭证。当前发布版本请以工作台“当前版本的质量与采样凭证”为准。重复导入同一输入与配方会复用相同版本；恢复前先核对快照指纹。

## 查询与指标怎么解释

- 全局时间筛选使用“官方周次”，可选择全部27周或单周。没有精确曝光时间，`event_time` 保持 `NULL`；不构造日期，也不把周号当时间戳。
- 行为详情保留官方 split、周次、来源文件和从0开始的行号；每条官方观测行单独保存，不按“用户、视频、周次”合并。
- 官方没有内容分类，分类筛选、分类兴趣和分类图显示字段缺失状态。不能借用 ShortVideo 分类映射。
- `like/dislike/share/bookmark` 对应明确的点赞、负反馈、转发、收藏标记；缺失的发表评论和关注仍为未知，不能当成否定反馈。
- `open_comments` 表示打开评论区，`click_on_author` 表示点击作者主页。它们分别展示，不能替代发表评论或视频点击率 CTR。
- 有效观看率按 `timespent > 3`，近似完播率按 `timespent / duration >= 阈值`。原始秒数与超过视频时长的比例均保留。默认样本有7,807行超过视频时长，可能含重播；另有42行达到 `uint8` 的255秒边界，带有质量标记，不能直接断言为精确未截断时长。
- CSV/Excel导出保留当前数据版本、周次、来源和计算口径。近似完播率不是平台官方完播事件，CTR仍不可用。

## 下一阶段

当前可做周趋势、观看/互动分析、用户浏览画像、时长分组、来源追溯和报表导出。现有推荐训练采用 ShortVideo 精确时间划分协议；VK 的官方split已通过独立基线面板接入Popularity/ItemKNN；通用精确时间实验和逐用户推荐演示仍禁用。1.8数据接入阶段没有新训练；1.9新增独立基线研究，既有25条实验、4项研究仍按ShortVideo原版本解释。

1.9已固定VK候选目录、训练已见过滤、暖用户/冷启动分组、相关标签与验证选参，并完成独立基线评估。下一步可在同一冻结协议下增加模型，同时单列冷启动范围。两个平台的指标分别汇报；共同趋势可作为复现证据，绝对成绩不能直接合并排名。嵌入特征或深度模型可在这一协议完成后另立版本验证。

如需重新独立检查源文件，可在 `demo_2` 目录执行以下只读检查，输出另存，不覆盖已登记证据：

```powershell
.\.venv\Scripts\python.exe scripts/verify_vk_source.py --revision 084a18386e149a454dd6dbe0123478e75c6b09ce --output .runtime/vk-reports/recheck.json
```

该命令需要联网读取官方固定版本清单；`--offline` 只做本地结构与内容检查，不会声称官方SHA匹配。合法导入不同样本会改变交付状态，旧验收清单因此失败时应记录新发布，不能自动刷新旧基准来掩盖变化。
