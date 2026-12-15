# 第六阶段 · DEV-016 本机验收

2026-12-15 · `feature/stage6-acceptance` · [任务板](ROADMAP.md#当前进度)

**结论**　本机验收通过。保留开发候选版本 `1.32.0-rc.1`。QA-001 的异机安装仍待完成，正式发布暂缓。保留原 `1.31.0` 发布清单、构建及报告，未合并到 `main`，未打标签或推送。

## 版本与验收边界

- 第三、四、五阶段对应本地提交 `82c0702`、`2e32f22`、`83a37e9`。按各阶段留档补丁逐次核对 Git 文件树，累计 69 个文件。通过 `git log -1 -- docs/STAGE6.md` 定位本次记录的提交。
- 本轮运行记录均保存在本机 `.runtime/stage6/`。数据库、快照、实验、导出回执、浏览器下载和运行日志不进入 Git。所有实际导入、训练、导出、迁移及恢复操作使用副本。以下结果只覆盖本次三个样本和单机环境。来源质量限制仍见 [README](../README.md#数据说明)。
- 原始发布清单 SHA-256 为 `7c09ac52c55d925e7df5f8ede728502af531fd263322c768490c7df0aabde4d8`。运行 `check.cmd --offline` 得到 2/3。数据库完整性、七张逻辑表均通过，文件校验列出 60 个开发差异，见 `release-check.json`。其中 59 项涉及分支改动，交付索引一项在接管时已有差异。本轮新增的原清单差异为两份后端测试文件。
- 以原清单为基础，在独立目录纳入已核对的源码、测试、文档和开发构建。候选清单共 615 项，含 61 项变更、78 项新增、3 项旧构建资源移出。变更中另有一项为候选构建入口。逐文件路径与 SHA-256 见 `validated-delta.json` 和 `validated-manifest.json`。离线 3/3、在线只读 27/27，见 `validated-offline.json`、`validated-live.json`。正式清单保持原样。

## 回归与安装

| 范围 | 结果 | 本机记录 |
| --- | --- | --- |
| 后端、脚本、研究测试 | 453 项和 27 个子测试通过，Windows 跳过 POSIX 权限测试 | `regression-final.log` |
| 干净副本同一套测试 | 452 项和 27 个子测试通过，另跳过依赖外部原件的分类字典校验 | `fresh-final.log` |
| 前端 | 工作区和干净副本各通过 94 项 | `frontend.log`、`clean-ui.log` |
| 启动与停止 | 17 个启动归属和 12 个停止场景通过，进程与网络操作均模拟 | `launcher.json`、`stop.json` |
| 本机从 Git 还原 | 独立虚拟环境安装、依赖检查、构建、真实启动和停止通过，首页 HTTP 200，服务实例与启动记录相符 | `clean-install.log`、`clean-final-health.json` |

使用 Windows、Python 3.14.0、Node.js 24.20.0。先从第五阶段文件树解包安装，再同步第六阶段 Git 文件树并复测。外部原始数据未复制到安装目录，空 `DATABASE_URL` 使用 SQLite。工作区与干净副本的前端资源摘要均为 `aab38a5e198ad7d9af7b53b7013b11d713e41edfd26b16938ac1b8895123a687`。构建 ID 包含本机挂载目录，两处各自匹配 `workbench.identify`，见 `builds.json`。保留一条 Starlette 测试客户端弃用提醒。

首次独立运行暴露了分类测试对仓库外 `Gemini_job/categories_cn_en.csv` 的依赖。现在始终测试临时字典的缺失、层级解析和单字节变化。原件存在时另按正式审计摘要校验，工作区实测已通过。业务接口仍拒绝缺失或被改动的原件。

## 三源业务与界面

核对当前版本 CSV 的 SHA-256，逐项复算重复行为、已知点赞分母、按日或周留存、用户历史和活跃期。再从数据库独立统计下表，与下载的概览工作簿及趋势总量相核。见 `verified-snapshots.json`、`verified.json`、`reports.log`。

| 数据源 | 在用版本 | 记录 | 用户 | 观看超过 3 秒 |
| --- | --- | ---: | ---: | ---: |
| ShortVideo | `v2-94db86a7e0a9738b389eb196` | 94,386 | 1,000 | 69,798 |
| VK-LSVD | `v2-eb544ef0f5c5a29653f014b4` | 43,158 | 1,000 | 31,017 |
| KuaiRand-Pure | `v2-90042fc3133749260725472c` | 96,687 | 1,000 | 47,296 |

- Chrome 在 1440、768、390、320 像素下遍历七页，后两档使用深色主题。28 个状态均未见页面横向溢出、受检控件裁切、错误提示或请求失败。见 `finalui-pages.json`。
- 实测筛选保存、空结果、条件恢复和下载。11 行明细按自选列与排序对照预览、CSV、XLSX 和原始查询。实验 CSV 为训练前的 25 条。趋势 PNG 为 1434 × 568，分块校验通过。真实取消 XLSX 后历史仍为 13 条，另通过模拟 503 自动重试、500 请求编号提示与手动恢复。见 `stage6-reports.json`、`stage6-faults.json`。
- 在独立副本上实跑 ShortVideo 的 ItemKNN、混合推荐和多样性重排，K 为 5，种子为 0。刷新后恢复任务、配对差值、案例、参数复用与活跃分组切换通过。见 `browser-final.json`。研究协议与历史复算范围见[第四阶段](STAGE4.md)。

## 双库与恢复

在独立的本机 MySQL 实例中，从 SQLite 七表备份迁入空库，再从 MySQL 备份还原到第二个空库。三份七表逻辑摘要相同，均为 `8f0171c8b376e12ea77074da7bac435319821475e2d2997dafd897916de64651`。包含 234,231 条行为、3 条数据源、4 个版本、25 条实验、1 个任务、5 条研究和 9 条报表记录。模拟恢复中断后七表行数均为零。错误摘要、非空目标、时间字段精度降为 FLOAT 均被拒绝。见 `drill.json` 与 `migration/` 下两份回执。恢复范围为数据库，快照和条件文件等另行保管。

首轮对照发现 SQLite 与 MySQL 的时长散点抽样不同。固定种子按位置抽样，查询没有固定顺序。修复后仅对时长分析按事件 ID 升序读取，补充正反顺序输入的 750 条回归样本，确保同一筛选下 700 个散点一致。分组及相关性仍使用全量筛选数据。

- 逐位核对 1,309,719 个非空双精度数值，另核对 564,154 个空值。ShortVideo 冻结协议指纹保持 `690793b0b1b3dfb9140023daf3fe8fa5aaa586f53fccf341892d58a6e9ad2005`。
- 最终三源各 17 项，共 51 项一致。每源涵盖 13 项接口结果、两种文件数据及各自的历史恢复条件。接口摘要将浮点数保留至小数点后 9 位，CSV 对照解析后的行，XLSX 对照数据工作表。ShortVideo 关键词命中 11 行，VK 第 1 周 1,506 行，快手 2022-05-08 随机曝光加关键词命中 8 行。临时实例已停止。见 `dual-final.json`。

## 压力与复测

在项目目录使用独立临时 SQLite、版本目录与回执目录运行。输出路径须选用新文件。

```powershell
.\.venv\Scripts\python.exe scripts/verify_workbench_load.py --rows 200000 --workers 4 --output .runtime/load-next.json
```

合成 200,001 条，按上限检查 200,000 条，排除 2,000 条负时长，发布 198,000 条。取消后无法发布，预览不改变生效版本，重复发布被拒绝。4 个线程发起 24 次首、次、末页查询，重复页摘要稳定。CSV 共 122,848,351 字节，逐行核对 ID、观看值与版本，未重未漏。见 `load.json`。

另用 4 个线程经本机 HTTP 持续读取三份真实数据副本 120 秒，共完成 1,951 次请求。三源各自的首、次、末页重复响应摘要一致，逐次核对数据源和页内数量。请求中位数 159.6 毫秒，P95 为 264.6 毫秒，见 `sustained.json`。

本次预览 17.13 秒，发布 20.00 秒，查询中位数 1.50 秒、P95 为 1.64 秒，导出含回读 13.23 秒。进程峰值 1,971.7 MiB，包含测试客户端缓冲，机器同时运行其他验收任务。大文件处理仍需预留内存。三源常规接口复测与整表导出见 `perf.json`、`csv.json`。已修复性能脚本写入调用者报表回执目录的问题。以上数值仅描述本机实测，不能据此承诺公网并发容量。

## QA-001 异机待办

在另一台具备 Git、Python、Node.js 和依赖安装条件的 Windows 机器上，把已核验的 `stage6.bundle` 放到空目录。该包只含 Git 历史和跟踪文件。使用新目录，先比对交接的 SHA-256，保留本次命令输出。

```powershell
Get-FileHash .\stage6.bundle -Algorithm SHA256
git clone --branch feature/stage6-acceptance .\stage6.bundle PulseLens
Set-Location PulseLens
git rev-parse HEAD
.\setup.cmd
.\.venv\Scripts\python.exe -m pip check
.\start.cmd -Port 18687 -NoBrowser
```

服务启动后在另一终端进入同一目录执行以下检查。

```powershell
Invoke-RestMethod http://127.0.0.1:18687/api/health
(Invoke-WebRequest http://127.0.0.1:18687/ -UseBasicParsing).StatusCode
.\stop.cmd
```

核对 HEAD、版本 `1.32.0-rc.1`、`ui_ready`、首页 200、空数据引导和正常停止。构建 ID 应与本机 `.\.venv\Scripts\python.exe backend/app/workbench.py` 的输出相同。记录机器与依赖版本、日期、日志及差异。验收通过后再更新 [QA-001](ROADMAP.md#第二阶段)，另行决定正式版本号、发布清单与上传范围。
