# 第二阶段复核与性能记录

2026-12-13 · 1.32.0-rc.1 · 分支 `feature/stage2-backend-performance`

重构前提交 `9ac0cac`，开发提交 `64ff0fd`。DEV-005 和 DEV-006 已完成。QA-001 还需在另一台机器实际安装。下一轮从 [DEV-007](ROADMAP.md#第三阶段) 开始。本文提到的测试文件均在本机 `.runtime/stage2/`，Git 只保存源码、脚本和复核说明。

## QA-001 候选版与恢复

| 核对项 | 结果与复核位置 |
| --- | --- |
| 恢复 | 从 `before.zip` 解包，570 个 Git 文件逐一比对。SQLite 在线备份通过完整性检查，三源共 234,231 条。复核时重取副本 `release.db`，SHA-256 与首次备份一致。见 `recovery.json`。 |
| 1.31.0 原清单 | `check.cmd --offline` 两项数据库检查通过，文件检查因 49 项差异失败。历史交付索引在内存中去掉视频链接和空行共 335 字节后，与原清单 SHA-256 一致。保留该入口及原始构建。见 `original.json`、`index.json`。 |
| 候选副本 | 从原 540 项逐个核查，仅允许 Git 开发差异、上述索引和隔离构建。50 项变更、43 项新增、3 项旧前端资源被替换，共 580 项。离线 3/3，在线 27/27。见 `validated-delta.json`、`validated-manifest.json`、`validated-offline.json`、`validated-live.json`。这是开发验收，保留正式清单待 DEV-016 评审。 |
| 双库 | 从 SQLite 副本生成逻辑备份并恢复到独立 MySQL 空库。七表行数和规范摘要一致。三个数据源各测概览、行为、画像，9 项响应与重构前 SQLite 一致。逐项核对用户历史、字面量搜索、VK 周次导出 1,506 行，以及快手随机曝光 8 行 CSV 和 XLSX 的顺序，实例已停止。见 `mysql-drill.json` 与 `mysql-verified.json`。 |
| 安装与启停 | 在本机独立目录复用安装包缓存，新建虚拟环境并执行 `setup.cmd`。两个启动入口复用同一进程，修改副本样式后重建、重启并停止。见 `clean-install.log`、`clean-health.json`。异机验收需从新分支独立安装、确认健康接口和工作台、停止服务。 |
| 快手实验与报告 | 浏览器打开冻结实验 `kr1-36dd0489ae0552c165f9e482`，核对 844 名用户和 40,798 个候选，切换召回口径，再经“查看研究报告”下载 HTML 与 ZIP。独立 HTML 与包内文件相同，清单 14 项长度与哈希匹配，内嵌证据 ZIP 通过完整性检查。见 `flow.json`。未重新训练。 |

需要复原源码时，在项目根目录用 `git archive --format=zip -o .runtime/restore-stage2.zip 9ac0cac` 导出到新位置并单独解包。Git 不含本地数据库和冻结实验产物。数据恢复按[交接说明](HANDOVER.md)在独立目录验证。

## DEV-005 接口与回归

[模块分工](system-design.md)覆盖路由、筛选、计算与文件写入。OpenAPI 的规范化 SHA-256 在重构前后均为 `99d4b6c8ee1fcb472cb96477182d689227aa9cb63859f707d9733b3c3152261b`。接口比较对 JSON 键排序，浮点数保留九位小数，重复请求也需一致。

- 后端与脚本 357 项通过，Windows 跳过 1 项 POSIX 权限用例。前端 86 项、研究 55 项通过。见 `complete.log`、`front.log`、`research.log`。测试客户端仍有 Starlette 对 httpx 的弃用提示。
- 覆盖未知反馈、并列分类、空筛选、版本冲突、写入异常、公式转义、跨批次顺序和截断下载。全量回归发现旧 VK 快照有来源行但可能缺少官方划分标记，现已固定来源列，并验证首批缺少定位信息时后序批次仍能保留来源。

## DEV-006 性能

同机 Windows，20 个逻辑处理器，Python 3.14.0，SQLite 3.50.4。用独立副本和 TestClient，默认分页，概览含互动统计。表格每格为首次请求 / 随后三次中位数，单位毫秒，保留系统文件缓存。首次请求不含安装、启动或清空操作系统缓存。

| 来源与指标 | 重构前 | 重构后 | 目标 |
| --- | ---: | ---: | ---: |
| 清华 94,386 行 · 行为 | 377 / 374 | 74 / 50 | 300 |
| 清华 · 画像 | 3,528 / 3,535 | 242 / 236 | 500 |
| 清华 · 概览 | 3,293 / 3,268 | 484 / 487 | 1,000 |
| VK 43,158 行 · 行为 | 31 / 26 | 28 / 26 | 300 |
| VK · 画像 | 1,889 / 1,862 | 121 / 106 | 500 |
| VK · 概览 | 1,390 / 1,378 | 198 / 201 | 1,000 |
| 快手 96,687 行 · 行为 | 665 / 657 | 93 / 61 | 300 |
| 快手 · 画像 | 4,545 / 4,496 | 255 / 258 | 500 |
| 快手 · 概览 | 4,641 / 4,535 | 731 / 750 | 1,000 |

- 连接级 SQLite 映射上限 256 MiB，按需选列并批量聚合。无表结构变更，无跨请求的统计结果缓存。接口组的进程峰值工作集由 871.6 降至 494.3 MiB。原始时间、样本版本和摘要见 `before.json`、`after.json`。
- Chrome 从切换数据源到六项指标和趋势图画布出现后再等两帧，每次只有一个概览请求。清华两次从 3,430 / 3,470 降至 550 / 531 毫秒，VK 从 1,550 / 1,461 降至 330 / 264，快手从 4,953 / 4,825 降至 950 / 815。初次打开清华由 3,813 降至 814 毫秒。见 `before-switch.json`、`after-switch.json`。
- 清华全量 CSV 共 139,527,521 字节，SHA-256 为 `fcce10f74d4d5559295142a13c98afba2f01aeeda9d6d0a217673fffdd45e6c4`。文件完全一致。单独进程含 TestClient 缓冲，54.81 秒降至 8.55 秒，峰值工作集从 1,600.8 降至 521.0 MiB。见 `before-csv.json`、`after-csv.json`。
- 真实 HTTP 连续三次全量导出分别为 8.62、8.60、8.68 秒。服务峰值工作集维持 373.6 MiB，完成后工作集分别为 262.3、258.9、258.8 MiB，见 `repeated.json`。360 像素深色页面核对了计时、传输百分比与成功提示，文件哈希相同。每批 2,048 行，超过 4 MiB 的生成文件使用临时磁盘。浏览器仍需接收完整文件，长期并发与更大规模压力测试留给 DEV-016。

在项目根目录复测时用新的输出文件名。脚本只读打开指定数据库，所有请求都在临时副本执行。

```powershell
.\.venv\Scripts\python.exe scripts/benchmark_workbench.py --database backend/data/pulselens.db --output .runtime/api-run.json
.\.venv\Scripts\python.exe scripts/benchmark_workbench.py --database backend/data/pulselens.db --dataset shortvideo --export --output .runtime/csv-run.json
```
