# MySQL 1.7 使用与恢复指南

本阶段为现有分析系统增加独立 MySQL 实机验证。默认工作台继续使用原 SQLite；项目私有 MySQL 使用本机已安装的 MySQL 8.4.11 二进制、独立数据目录和端口，不修改现有 `MySQL84` 服务的配置、账户或数据。

当前数据仍为94,386个事件、1,000位用户、53,809个视频、25条历史/当前模型实验和4项正式研究。迁移与恢复的结果见[完整实测记录](mysql-verification.json)，日常复核见[只读验收记录](mysql-runtime-verification.json)，实例初始化、授权与启停见[实例证明](mysql-instance-verification.json)。各记录的 `status`、执行时间和检查项决定其实际验证范围；不要把旧记录或正在执行的步骤当作本次全部通过。

## 本机入口

在项目目录 `E:\codex\短视频系统2.0\demo_2` 操作：

| 用途 | 入口或地址 | 作用 |
| --- | --- | --- |
| 原SQLite工作台 | `start.cmd`、[8000工作台](http://127.0.0.1:8000) | 未设置其他 `DATABASE_URL` 时使用原SQLite |
| 私有MySQL服务 | `mysql-start.cmd` | 仅启动或复用本项目3337端口实例 |
| MySQL工作台 | `mysql-demo.cmd`、[8011工作台](http://127.0.0.1:8011) | 读取已迁移的 `pulselens_verify`，打开浏览器 |
| MySQL只读复核 | `check-mysql.cmd` | 检查结构、精度、协议、查询与已保存研究 |
| MySQL逻辑备份 | `mysql-backup.cmd backup` | 生成新的数据库ZIP和独立receipt |
| 停止MySQL工作台 | `mysql-demo.cmd stop` | 仅停止MySQL应用profile |
| 停止私有MySQL | `mysql-stop.cmd` | 核对实例身份后优雅关闭3337服务 |
| 停止SQLite工作台 | `stop.cmd` | 仅停止默认应用profile |

```powershell
.\mysql-start.cmd
.\mysql-demo.cmd start --no-browser
.\check-mysql.cmd
.\mysql-demo.cmd status
```

默认 `check-mysql.cmd` 逐字段比较SQLite与MySQL的六张表，报表历史可在两套工作台分别增长；同一次只读检查仍核对MySQL七表前后完全不变。合法新导入或新实验会使固定副本验收失败，不能通过自动刷新哈希隐藏变化。一次性 `--exercise` 证明在发布清单内固定；新机器重做演练需三个空库、新的备份目录及报告输出，例如 `--output .runtime/mysql-reports/fresh-exercise.json`，不要覆盖原实测证明。

省略 `--no-browser` 会打开浏览器。MySQL应用和SQLite应用分别记录在 `.runtime/server-mysql.json` 与 `.runtime/server.json`，启停相互独立。启动器核对目录、profile、端口、实例UUID及进程身份；已有profile仍活跃时，不会通过改端口覆盖其记录。

停止时先运行 `mysql-demo.cmd stop`，再运行 `mysql-stop.cmd`。只停止数据库会使MySQL应用暂时无法查询，不会把它自动切回SQLite。不要用结束所有Python或mysqld进程的方法停止项目服务。

私有实例分配三个数据库：`pulselens_verify`保存演示副本，`pulselens_restored`用于已验证的恢复副本，`pulselens_rollback`用于空库恢复及故障回滚测试。查看另一副本时，先停止MySQL应用，再显式选择：

```powershell
.\mysql-demo.cmd stop
.\mysql-demo.cmd start --database pulselens_restored
```

`check-mysql.cmd`默认核对 `pulselens_verify`，因此切回该库后再执行默认验收。如更改应用端口，也应先停止该profile，再启动并让验收指向同一端口：

```powershell
.\mysql-demo.cmd stop
.\mysql-demo.cmd start --database pulselens_verify --port 8012 --no-browser
.\check-mysql.cmd --base-url http://127.0.0.1:8012
```

## 备份与恢复

创建备份：

```powershell
.\mysql-backup.cmd backup
# 或选择一个尚不存在的输出文件
.\mysql-backup.cmd backup --output .runtime\mysql-backups\my-backup.zip
```

此入口备份 `pulselens_verify`，与浏览器当前查看哪一个副本无关。默认生成带时间和随机后缀的新文件，同时写入 `.zip.receipt.json`。终端输出归档路径、归档SHA256、receipt路径与七表语义摘要，不输出连接密码。已有备份或receipt不会被覆盖。

恢复前，从备份创建时保存的可信输出或receipt取得SHA256；不要只依赖ZIP内部自报的校验值。将下面两个占位符替换为实际文件和64位十六进制SHA：

```powershell
.\mysql-backup.cmd restore "备份文件的实际绝对路径.zip" --sha256 "备份创建时的SHA256" --target pulselens_rollback
```

目标必须为空。完整验证已经填充的 `pulselens_restored` 不应再被重复恢复；工具会明确拒绝非空目标，也不会自动清空、覆盖或删除旧数据。`pulselens_rollback`在成功的故障回滚测试后应保持空表，仍须以实际状态为准。通用迁移工具支持显式提供另一已准备好的空目标，连接从本机环境变量读取，具体参数见：

```powershell
.\.venv\Scripts\python.exe scripts\database_transfer.py --help
```

ZIP只包含七张应用表的逻辑数据、字段声明、主键、SQL空值标记、行数和哈希。它不包含CSV版本、模型NPZ、研究目录、MySQL账户权限、服务器设置、二进制日志或AUTO_INCREMENT历史计数。完整项目迁移还需保留 `backend/data/versions/`、`backend/data/experiments/`、`backend/data/studies/` 和原始数据追溯材料。复制MySQL物理数据目录前必须停止数据库；在线逻辑备份由工具的一致性只读事务完成。

## 日常验收与首次演练

`check-mysql.cmd`默认只读：检查MySQL的DOUBLE/JSON/InnoDB/utf8mb4结构、与SQLite源对应的值、冻结评价协议、页面接口、保存研究和报告读取，并核对前后数据库状态。它不会运行模型或重新生成研究。

该验收绑定本次94,386事件、25实验和4研究的交付副本。后续合法导入新版本、在某一副本新增实验或改变数据时，应重新约定对照和评审基准；校验失败先定位差异，不自动把两库改成一致，也不自动刷新[交付清单](release-baseline.json)。

`check-mysql.cmd --exercise`是一次性完整迁移、备份、恢复、故障注入和导出验证，要求三测试数据库为空且输出目录尚不存在。现有交付已经含迁移和恢复副本，日常操作应使用默认只读模式，不要为重复看到通过结果清空这些数据库。完整演练的CSV/Excel导出会在MySQL测试库新增导出记录，SQLite源保持独立。

## Windows路径与账户

本机曾出现：原中文路径下已经初始化的InnoDB文件无法打开，使用ASCII目录别名后启动成功。当前明确建立的junction为：

```text
C:\Users\26766\.codex\visualizations\2026\11\12\01a1d028-08a8-7781-96ed-03045afa8c91\pulselens-mysql-local
  -> E:\codex\短视频系统2.0\demo_2\.runtime\mysql-local
```

全部数据库字节仍在 `demo_2` 内。配置保存该别名，后续 `mysql-start.cmd` 自动复用；它不会替换全局盘符，也不会覆盖指向其他位置的已有目录或junction。该路径属于本机，不能直接作为另一台机器的通用路径。

换机时优先选择全路径为ASCII且自己可写的项目目录；或选择一个已有、可写、全路径为ASCII的父目录，为新的本地实例显式传入尚不存在的别名名称：`mysql-start.cmd --path-alias "实际ASCII别名路径"`。父目录须预先存在。配置会核对当前checkout与junction实际目标，旧机器的绝对路径配置不能直接冒充新实例。此实测规避方案不等于证明所有中文路径均不受支持，也不能仅凭本机ACP936推断失败原因；MySQL的相关限制见[官方Windows说明](https://dev.mysql.com/doc/refman/8.4/en/windows-restrictions.html)。

私有配置与初始化日志保存在忽略版本控制的 `.runtime/mysql-local`，由本机日常账户 `mx\26766` 创建并保持私有访问。应用使用仅获三库权限的账户，不使用root处理页面请求；临时bootstrap SQL在账户验证后删除。不要为解决运行账号不同而向所有用户开放该凭据目录，也不要把密码或完整连接URL放进截图、论文、提交或验证JSON。

连接使用私有CA验证TLS；当前本地自签证书不校验主机名，不能描述为已完成公网证书主机名验证。3337仅绑定回环地址，MySQLX关闭；默认SQLite仍可独立使用。VK尚未导入、源重建仍待上游核验，MySQL存储与恢复一致不代表新增推荐收益。设计与论文案例见[MySQL设计说明](mysql-design.md)，整体材料见[交付索引](delivery-index.md)。
