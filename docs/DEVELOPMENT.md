# 工作台开发指南

## 启动与依赖

在项目根目录运行 `.\setup.cmd`。它创建或复用 `.venv`，按 [Python 依赖](../backend/requirements.txt) 安装基础环境，并按 [前端锁文件](../frontend/package-lock.json) 执行 `npm ci`。使用 Python 3.11 或更高版本，以及 Node 20.19+（20.x）或 22.12+。LightGBM 排序使用独立的[可选依赖](../research/requirements-lightgbm.txt)，图和序列模型的研究环境见[研究说明](../research/README.md)。

日常启动使用 `.\start.cmd`。在隔离目录中测试安装时先核对环境变量，防止连接原数据库。`DATABASE_URL` 缺失或为空时使用当前项目的 `backend/data/pulselens.db`。启动器可能首次初始化本地数据，测试导入、实验、恢复及报表生成时使用副本。

```powershell
.\start.cmd -NoBrowser -Port 8010
Invoke-RestMethod http://127.0.0.1:8010/api/health
.\stop.cmd
```

开发前端可另开终端执行 `npm.cmd --prefix frontend run dev`，默认代理到本机后端 8000。日常构建执行 `.\.venv\Scripts\python.exe -X utf8 backend/app/workbench.py`。工作台自动复用或更新 `.runtime/ui` 的构建，保留发布版 `frontend/dist`。构建标识包含服务端源码和挂载目录，跨目录比对时应核对资源字节。

## 锁定安装与自动化检查

在新工作目录用 64 位 CPython 3.14 和满足前述条件的 Node，使用以下命令复现本机候选环境。运行前确保目标目录没有依赖系统包的旧虚拟环境。已有开发目录可以继续用常规安装和不带 `-Locked` 的检查命令。

```powershell
.\setup.cmd -Locked
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check_development.ps1 -Locked
```

- [基础依赖](../backend/requirements.txt)给出跨环境的版本范围。[Windows 锁文件](../backend/requirements-win314.lock)限定 CPython 3.14 x64 的 35 个直接及传递依赖，安装校验下载的 wheel 哈希。已有安装不会因为本次命令自动重验所有已安装文件。首次复现使用干净环境。LightGBM 和 RecBole 沿用各自的环境。
- [检查脚本](../scripts/check_development.ps1)依次运行 pip 依赖检查、离线解析、npm 顶层依赖检查、后端与研究测试、前端测试、启动器归属测试和开发构建。任一步失败即停止。每次在 `.runtime/checks/<运行编号>/` 生成独立的 Pytest XML 和启动器记录。测试时避免设置指向正式服务的数据库或产物环境变量。发布清单与真实页面另按[验收记录](STAGE13.md#本机验收)复核。
- 更新锁时，在目标平台用空目录执行 `python -m pip download --only-binary=:all: -r backend/requirements.txt -d <目录>`。核对每个 wheel 的 METADATA 中的名称和版本，用 `python -m pip hash <文件>` 取摘要，审查包和版本差异后更新锁。在另一空目录重新安装、测试并对照三源指标。前端沿用 `frontend/package-lock.json` 和 `npm ci`。
- SQLite 升级前运行 `.\.venv\Scripts\python.exe scripts/inspect_migration.py --database backend/data/pulselens.db`。它只读查看拟建表、待补行为列和索引，不能替代备份或数据一致性校验。旧结构先在副本验证。MySQL 按[专用说明](mysql-guide.md)处理。

## 代码位置

| 关注点 | 文件与职责 |
| --- | --- |
| 路由与数据源 | [App.vue](../frontend/src/App.vue) 管理框架、来源和全局筛选。[store.js](../frontend/src/store.js) 处理读取生命周期、过期响应、下载与取消。 |
| 样式与图表 | [workbench.css](../frontend/src/workbench.css) 定义共享布局。页面样式优先限定在组件内。[Chart.vue](../frontend/src/components/Chart.vue) 处理主题、尺寸和图表输出。 |
| 分析和报表 | [analysis_scope.py](../backend/app/analysis_scope.py) 验证筛选。[behavior_query.py](../backend/app/behavior_query.py) 统一 SQL 顺序和条件。[report_tables.py](../backend/app/report_tables.py) 定义字段，[report_routes.py](../backend/app/report_routes.py) 组织预览与导出，[report_writer.py](../backend/app/report_writer.py) 分批写表。 |
| 条件与历史 | [reports.js](../frontend/src/reports.js) 负责字段名称和方案校验。[report_history.py](../backend/app/report_history.py) 写入条件文件和数据库记录。[export_control.py](../backend/app/export_control.py) 在生成与发布之间处理取消。 |
| 训练 | [experiment_jobs.py](../backend/app/experiment_jobs.py) 固定版本、提交编号与任务状态。[第四阶段](STAGE4.md) 给出同协议评价及重现实验命令。 |

## 修改约定

- 接口和 Python 字段用 `snake_case`，Vue 组件用 PascalCase，JS 函数和状态用 camelCase。新增报表字段时同时核对空表、预览、CSV 和 Excel 的列名、顺序与缺失值。保持源 ID 为字符串，周次 0 和有效数值 0 都必须保留。
- 只读请求通过 [api.js](../frontend/src/api.js) 的 `request` 发起，默认单次读取 30 秒，写入 180 秒。组件卸载或筛选变化时取消旧请求。后台任务按已保存的编号重新查询，避免因确认响应丢失重复执行。下载采用独立的流式处理。
- 自定义筛选方案按浏览器、来源、版本及报表类型分开保存。服务端默认将条件文件写到版本根目录的同级 `report-receipts`，可以用 `PULSELENS_REPORT_ROOT` 指定独立目录。文件含原查询词，请与数据库同等保管，勿提交到 Git。历史记录通过内容摘要校验并绑定数据库行，旧记录或文件丢失时只能查看摘要。
- 失败与慢请求的应用日志包含请求编号、方法、路由模板、状态和耗时。默认 Uvicorn 访问日志可能包含 URL 查询参数，分享排错材料前请去掉查询词和用户标识。临时导出文件关闭后不保留，导出历史表示服务端已生成文件，不能证明下载完成。

## 本地核验

```powershell
.\.venv\Scripts\python.exe -m pip check
npm.cmd --prefix frontend ls --depth=0
npm.cmd --prefix frontend test
.\.venv\Scripts\python.exe -m pytest backend/tests scripts/tests research -q
.\check.cmd --offline --output .runtime/local-review.json
```

检查最后一条命令的逐项结果。原 1.31.0 文件与开发分支不同，报告中应保留文件差异和两项数据库检查，不覆盖原清单。接口约定见 [API](api-contract.md)，进度见[任务板](ROADMAP.md#当前进度)，原始版本说明见[历史归档](history/research-through-1.31.md)。
