# 第三十二阶段 · 锁定环境与恢复保障

2026-12-26，`feature/stage32-recovery-readiness` 从 `main` 的 `c319c98398740df6e9afd512d6dffa7b756cca9b` 建立，任务登记 `bac2001`。菲比已复核并同步阶段 31。本轮验证了**本机干净锁定安装与源码还原**。缺少符合条件的异盘目标，数据仍在同一物理盘。以下日志路径相对于 `.runtime/stage32/`。

## DEV-104 隔离锁定环境

1. 从本地新 bundle 的 main 检出到全新 `clean/`，安装前无虚拟环境或 node_modules。系统已有 CPython 3.14.0 x64、Node 24.20.0。按 Python 锁的 SHA-256 核对阶段 13 留存的 35 个 wheel，按 npm 锁中的 integrity 核对适用于 Windows x64 的 39 个缓存包，全部匹配，见 `precheck.json`。
2. 仅在子进程设置 `PIP_NO_INDEX=1`、`PIP_FIND_LINKS` 指向原项目 `.runtime/stage13/wheels` 的绝对路径、`PYTHONNOUSERSITE=1` 和 `npm_config_offline=true`。将原项目 `.cache/npm/_cacache` 复制到干净检出的同名位置，npm 缓存和临时文件均指向隔离目录。在 `clean/` 运行 `.\setup.cmd -Locked -Python E:\python\python.exe`，成功完成哈希锁定安装、pip check、npm ci 与 Vite 构建。无须联网下载。依赖已在本机缓存，未验证全新机器或完整离线安装。
3. `installed.json` 核对 35 个 Python 包的版本及安装目录、39 个前端包版本，全部与锁一致。隔离环境不可见系统包，原开发环境及两份锁文件未改。构建 `ebc542d1b73b46714193` 与原开发版挂载目录不同，源码与资源摘要分别一致，资源 SHA-256 为 `d41773522740fb9cf49b8b55be56111e93913f1b3f7c895d028ddac85e5a8c8c`。见 `setup.log`、`npm-ls.log`。
4. `frontend.log` 记录工作台路由、实验室路由与报告下载 12/12。`backend.log` 和 `limited.xml` 记录构建复用与失效、健康接口、分页筛选、不可用来源与空结果 5/5。Starlette 测试客户端沿用 httpx 有一条弃用提示。仅使用测试临时目录与合成样本，未启动真实服务、训练或重跑完整回归。

## DEV-105 源码检查点与磁盘

新目录位于项目父目录的 `本地备份/PulseLens-20261226-stage32-c319c98/`。保留原 `PulseLens-20261226-main-checkpoint/`。两个目录均在 E 盘。

| 文件 | 核验结果 |
| --- | --- |
| `source-history.bundle` | 19,196,956 字节，SHA-256 为 `8912d411dc2ab9b191f0eee95c76d9e16970cc1677fbedae9f2fb2648b624146` |
| `index.json` 与 `evidence/` | 收录 49 个引用条目（含 HEAD）、主线提交数及 36 份阶段 29～32 证据的路径、字节和摘要。保留关键日志及 JSON，完整截图仍在原阶段目录 |
| `snapshot-manifest.json` | 原独立备份清单副本，SHA-256 为 `419efb290ef6eab023ba3ed71e04bcaa3905a40276df78675b3f31c2238301d2`。实际数据仍在旧检查点 `checked-backup/`，159 文件共 2,618,756,660 字节。全量核验沿用阶段 31 的 `backup.json` |
| `SHA256SUMS.txt` | 逐文件复核通过。清单自身 SHA-256 为 `42842bd33a17419ccfb65244c3f432f088e8bd2dce59dc19ba8e96a9aebe44f1`，另见 `receipt.json` |

创建时 `git bundle create … --all` 纳入的引用与 `git show-ref --head` 一致。HEAD、main、origin/main 和阶段 31 分支均为 `c319c98`，保留 `v1.31.0` 与阶段 27 候选标签。阶段 32 分支当时也指向该基点，后续本地文档提交未收入此包。`git bundle verify` 确认历史完整，见 `verify.log` 和 `heads.txt`。用 `git clone --no-local --branch main` 从该文件还原，main 有 65 个可达提交，`git fsck --full --no-dangling` 通过，检出目录保持干净。无需访问远端。

`storage-map.json` 记录 Windows 的分区和磁盘映射。E 是 NVMe 磁盘 1 分区 2。C、D 分别是 NVMe 磁盘 0 的分区 3 和 5，该盘同时标记 Boot 和 System。D 虽有空间，仍属于系统物理盘。未向 C 或 D 转存备份。阶段 27～30 的 4 份隔离数据及 1 份指定独立备份保留，新增完整数据副本 0，清理 0。

## DEV-106 交付清单更新

- [x] 本机已用锁定环境从当前 main 的源码检查点完成构建和有限验证。原开发环境的 17 项版本差异仍保留，日常环境与交付验证环境分别管理。
- [ ] **异盘恢复**　接入与 E 不同且不承载系统的本地物理盘，重新核对磁盘编号、系统标记、空间和权限。向新目录各复制一次新检查点及原 `checked-backup/`，按上述摘要和文件清单逐项校验。用 [恢复步骤](HANDOVER.md#配套备份与恢复) 在全新副本演练还原、启动、三源读取、停服和回退。所需原始数据另按来源说明准备。
- [ ] **QA-001**　仍需独立机器实际安装和验收。本轮缓存复用不能证明其他机器的软件源、驱动、权限或离线依赖齐备。
- [ ] **正式发布**　仍需选择目标版本、另建并评审新正式清单，按同一交付物核验文件、服务及页面，取得所有者授权。保留 1.31.0 正式基线和阶段 27 候选。完整离线安装、移动端及答辩暂缓。
