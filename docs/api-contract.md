# PulseLens 开发版接口

本地默认地址为 `http://127.0.0.1:8000`，开发代理使用 `/api`。运行中的完整字段和约束见 [OpenAPI 交互页](http://127.0.0.1:8000/docs)。以下列出七页工作台的主要调用。来源版本与评估协议各自独立。

## 数据与分析

- `GET /api/health` 返回服务、数据库类型、版本、进程实例和构建标识。`GET /api/datasets?include_categories=true` 返回就绪状态、数据版本、能力、质量及分类。
- `dataset_id` 取 `shortvideo`、`vk_lsvd`、`kuairand_pure`。清华和快手使用 ISO 日期 `start`、`end`，VK 使用 `week`（0 至 26）。可选 `category` 取数据源支持的分类。仅快手支持 `exposure_policy=standard|random`。`completion_threshold` 范围 0.5 至 1，默认 0.9。时长单位为秒，比例以小数返回，缺失分母时查看指标口径。
- `GET /api/overview`、`GET /api/actions`、`GET /api/bias` 和 `GET /api/metrics` 分别提供概览、反馈分母、时长分析和口径。时长散点按事件 ID 升序对齐，排除缺少时长、观看秒数或观看比例的记录后，超过 700 条时用种子 42 抽取 700 条。抽样只用于散点图。`GET /api/behavior-insights` 支持 `comparison=halves|previous`。
- `GET /api/behaviors` 支持 `q` 字面匹配，`sort=time|duration|watch_time|watch_ratio`，`direction=asc|desc`，`page` 从 1 开始，`page_size` 上限 100。`GET /api/users`、`GET /api/user-profile` 和 `GET /api/profile-insights` 用于用户列表和画像，后两者用 `user_id` 查询。ID 保留为字符串。
- 清华与 VK 上传使用 `POST /api/import/inspect` 检查表头，再向 `POST /api/import/drafts` 提交 multipart 表单 `file`、`dataset_id`、`limit`、`mapping` 和 `policy=isolate|strict`。`GET /api/import/drafts/{token}` 读取进度，追加 `/issues.csv` 下载隔离明细。对草稿执行 `POST /api/import/drafts/{token}/publish` 或 `POST /api/import/drafts/{token}/cancel`。`GET /api/datasets/{dataset_id}/versions` 列出版本，`POST /api/datasets/{dataset_id}/versions/{version}/restore` 激活对应快照。

## 推荐实验

- `GET /api/experiments` 按来源列出实验。`POST /api/experiment-jobs` 提交 `dataset_id`、`algorithm`、`top_k`、`seed`，支持 `expected_version` 和 32 位小写十六进制 `submission_id`。同一编号及相同配置返回原任务，参数冲突返回 422，版本冲突返回 409。`GET /api/experiment-jobs/{job_id}` 查询，`POST /api/experiment-jobs/{job_id}/cancel` 请求取消。通用同步入口为 `POST /api/experiments`。
- 清华工作台可选 `popularity`、`itemknn`、`bpr`、`hybrid`、`diverse` 和 `lightgbm_rank`。`GET /api/recommendations` 的单用户解释入口限热门和 ItemKNN。`GET /api/ranking-study` 校验已打包研究的来源、版本及摘要。
- `GET /api/experiments/{experiment_id}/cases` 接受 `outcome=all|hit|miss`、`q` 和 `page`，逐位返回已核验榜单。`POST /api/experiments/compare` 每次接受两个 `experiment_ids`，按第二项减第一项做配对。`GET /api/research/index` 返回可核对的证据索引。

## 通用报表

| 请求 | 约定 |
| --- | --- |
| `GET /api/reports/preview` | 传入分析条件、`kind=overview|behaviors|experiments` 和可选 `dataset_version`。返回 `fields`、`total`、`items`、`trend`、`experiment_signature`。概览显示全部指标，其他类型最多预览前五行。 |
| `GET /api/reports/export` | 兼容旧下载入口。`format=csv|xlsx`，`fields` 可省略或传入按顺序用逗号连接的列名。空字段、重复字段和跨来源字段返回 422。仅明细使用 `q`、`sort`、`direction`。实验集合变化时带旧 `experiment_signature` 的请求返回 409。响应含 `X-Report-ID`。此 GET 会保存生成记录，客户端不自动重试。 |
| `POST /api/reports/exports/{token}/cancel` | `token` 为下载请求的 `export_id`，32 位小写十六进制。生成中返回 `cancelling`，先于生成到达返回 `cancelled`，已进入发布或已结束返回 `finished`。生成阶段在批次边界与发布前检查取消。 |
| `GET /api/reports` | 按 `dataset_id` 读取历史。每项有 `id`、`name`、`kind`、`dataset_id`、`created_at`、`row_count`、`settings` 及 `reason`。`settings` 缺失时不可还原。概览的 `row_count` 是指标行数，`total` 是筛选观测数。 |

Excel 的主表与 CSV 使用相同的字段顺序。CSV 附加 `meta_` 来源列，百分比按原始小数保存。XLSX 固定首行并添加筛选，概览还含分类和时间汇总。趋势图在浏览器生成 PNG。

## 故障处理

错误正文中的 `detail` 可以是说明文本或校验数组。请求编号见 `X-Request-ID`。工作台对通过通用请求函数发起的只读请求，在网络中断、超时或 408、502、503、504 时最多再试一次。写入结果不明时，先查询任务或历史。导出编号去重限单进程和最近 512 项，进程重启后通过导出记录核对。实验提交编号随数据库任务保留。
