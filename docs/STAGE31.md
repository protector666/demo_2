# 第三十一阶段 · 本机交付就绪清单

2026-12-26，`feature/stage31-delivery-readiness` 从 `main` 的 `b06639230b24d94eafcbd8511159c05d8f248e4d` 建立，登记 `bcdd5f3`。**本机材料可供复核，正式发布条件尚未满足。** 本轮仅调整说明，证据在本机 `.runtime/stage31/`，不会随 Git 迁移。

## DEV-101 版本与证据

| 对象 | 本轮只读核对 | 使用边界 |
| --- | --- | --- |
| 开发版 | 本地 main、origin/main 与阶段 30 分支均为 `b066392`。工作台按当前源码和缓存核出构建 `46a1f93d0e701bcf4f72`，资源摘要前缀 `d4177352` | 包版本仍为 `1.32.0-rc.1`。按[阶段 30](STAGE30.md)核对功能，尚无覆盖当前开发版的新正式清单 |
| [冻结候选](CANDIDATE.md) | 标签 `checkpoint/stage27-1.32.0-rc.1` 与阶段 27 分支为 `bfed9d4`。从正式清单和[候选锁](candidate-lock.json)重建摘要 `5fd9fef42164…`，与留档一致。阶段 27 隔离目录 843 个列入清单的文件逐一匹配 | 资源摘要前缀 `dbc948cb`。候选校验脚本要求冻结源码和配套构建，当前 main 的资源无法通过此锁 |
| [1.31.0 正式基线](delivery-index.md) | `v1.31.0` 指向接管提交 `01d61f5`。[清单](release-baseline.json)与标签内版本一致，摘要 `7c09ac52c55d…`，原 frontend/dist 6 个文件匹配 | 索引里的健康版本只适用旧版。接管时索引已含演示链接，标签本身无法保证全量字节一致，见[接管差异](PROJECT_STATUS.md) |

**证据盘点**　`inventory.json` 记录本地 Git 引用、清单、报告、依赖差异和本机路径，核对脚本为 `audit.py`。未联网刷新远端引用。

- 历史记录 `.runtime/entry-contrast-{offline,live}.json` 和 `.runtime/stage{27,29}/accepted-{offline,live}.json` 分别匹配各自清单，均为 3/3、27/27。阶段 30 的 169 项前端测试及 7＋10 个桌面场景已由菲比复核，场景 JSON 和 17 张截图在位。本轮未重跑这些验收。
- 阶段 27 的 quota、rerank、final 下载 JSON 分别与当前召回名额、首位共现、收益保护报告逐对象一致，三个复算日志保留。快手 `kua.zip` 15 项 CRC 通过。未重训或复算。
- [指定独立备份](HANDOVER.md#数据快照复用与清理规范)清单 SHA-256 为 `419efb290ef6eab023ba3ed71e04bcaa3905a40276df78675b3f31c2238301d2`。本轮 `workspace_backup.py verify` 通过 159 文件、4 快照、234,231 行行为，见 `backup.json`。25 个实验中 20 个可核验，5 个历史实验缺模型凭证。9 条旧报表缺回执，无法据此恢复条件。三份外部 Gemini 原件大小、时间戳和摘要匹配，需另行携带。
- 本轮用 `.\check.cmd --offline --database .runtime/stage30/checked/demo_2/backend/data/pulselens.db --output .runtime/stage31/original.json` 只读复用阶段 30 数据。对 1.31.0 为 **2/3**，SQLite 完整性与七表不变通过，文件检查失败。71 个差异路径和阶段 30 相同，详见 `original.log`。README 本轮有更新，同一路径仍可能有新字节变化。

## DEV-102 本机使用与回退

| 检查 | 本轮结果与证据 |
| --- | --- |
| 依赖 | Windows x64、CPython 3.14.0、Node 24.20.0、npm 11.19.0。pip check、现有依赖无索引解析预演、npm 顶层依赖检查通过，见 `environment.log`、`requirements.log`。现有 .venv 可见系统包，35 个锁定包中 17 个版本不同，不满足 `-Locked` 前置条件 |
| 启停 | `launcher.json` 17 项、`stop.json` 12 项通过，脚本摘要与当前文件一致。模拟进程和 HTTP，未实际启停工作台 |
| 恢复 | `tests.log`、`tests.xml` 记录迁移、临时小样本备份恢复与候选清单测试 13 项通过，Starlette 客户端有一条弃用提示。阶段 30 库只读预检无待建表、列或索引，见 `plan.json`。未全量恢复 |

**以下为复现顺序，供授权后在独立工作目录执行。**

1. 先核对目标 Git 提交、配套数据清单及单独保存的摘要。默认 SQLite 需确认没有指向其他库或产物目录的 `DATABASE_URL`、`PULSELENS_*_ROOT` 覆盖。本轮未发现这些设置。`.env.example` 是模板。已有可用依赖可跳过安装，新目录按[锁定安装](DEVELOPMENT.md#锁定安装与自动化检查)准备独立环境，需可用软件源或齐全的依赖缓存。
2. 按[备份与恢复](HANDOVER.md#配套备份与恢复)先 verify，再 restore 到新副本尚不存在的 `backend/data`，保留原时间戳。执行 `.\.venv\Scripts\python.exe scripts/inspect_migration.py --database backend/data/pulselens.db`。若预检异常，停在副本排查。空库启动会尝试导入本地样本，不能替代指定快照。
3. 在该副本运行 `.\start.cmd -NoBrowser`，检查 `http://127.0.0.1:8000/api/health` 的 ok、版本、sqlite、ui_ready 及构建标识。跨目录比较用资源摘要。核对 `/api/datasets` 三源均 ready、各 1,000 人，清华 94,386、VK 43,158、快手 96,687 行。本轮仅用只读 SQL 核对行数，见 `rows.json`。如改用 `-Port 8010`，同步更换访问地址。
4. 在同一目录执行 `.\stop.cmd`，确认对应实例已停。失败回退时保留问题副本，回到原工作目录及其配套数据和配置。需要回到旧版时另取对应提交和同版备份，避免旧代码直接使用新版库。检查点 `source-history.bundle` 的 HEAD 为 `0655e8f`，其中 main 为 `01d61f5`，无法单独恢复当前 main。

## DEV-103 发布前检查

以下保留阶段 31 当时的验收状态。菲比已复核并合并同步至 `c319c98`。随后[阶段 32](STAGE32.md)补齐该提交的源码检查点与本机干净锁定安装，异盘、独立机器和正式版本验收仍待完成。

- [x] 本机材料和三套版本可区分，现有备份可读。按 `.runtime/stage*/checked/demo_2/backend/data` 计 27～30 共 4 份，另有 1 份指定独立备份。本轮新增完整副本 0，清理 0。独立备份仍在同一磁盘。
- [ ] **P0 版本与验收**　选定交付提交及版本，复核全部差异、配套构建和数据，生成另存的新清单，按同一交付物通过离线、在线与关键页面验收，取得所有者发布授权。
- [ ] **P0 恢复保障**　准备可恢复到目标提交的源码、受控异盘数据及独立摘要，在新目录验证还原、启动、三源、停服与回退。Git 不携带本机证据、数据、历史构建和私有配置。
- [ ] **P0 可移交性**　补齐 [QA-001](ROADMAP.md#第二阶段) 的独立 Windows 机器验证，使用目标版本及实际依赖来源，留存安装、构建和核验日志。此前本机干净环境记录仅作参考。离线安装能力未经验证，若承诺离线交付还需准备并实测完整依赖包。
- **暂缓**　移动端、答辩、可选 MySQL 与训练环境另行验证。本轮未部署、打包、发版或新增标签，未改变推荐策略。
