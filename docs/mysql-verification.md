# 1.7 MySQL实机与恢复验收

本阶段把MySQL连接配置推进为实际可运行的独立副本。默认SQLite工作台仍在8000；独立MySQL 8.4.11使用3337，MySQL工作台使用8011。源数据仍为保守重建待上游核验，不新增模型训练、排名推理或研究成绩。

## 实际结果

| 检查 | 结果与证据 |
| --- | --- |
| 实例隔离 | 安全初始化、限三个数据库账号、CA验证TLS、私有凭据、UUID/目录/进程核对；未改原MySQL84/3306，见[实例证明](mysql-instance-verification.json) |
| 完整迁移与恢复 | 94,386行为、2来源、25实验、4研究、2版本、0任务、9原导出记录，七表类型化摘要完全相同，见[全流程](mysql-verification.json) |
| SQL精度 | 9列共755,113个非空数值单元逐个binary64精确一致。旧FLOAT模拟会改变93,653个事件时间、最大64秒，实际结构要求DOUBLE |
| JSON精度 | 首次迁移严格比较失败并回滚；原生JSON构造函数使31问题数值及全部25模型记录精确一致，见[探针](mysql-json-probe.json)、[最终写入层DML探针](mysql-json-dml-probe.json) |
| 评价协议 | 从MySQL重建原时间划分和目标协议，指纹仍为 `690793b0b1b3dfb9140023daf3fe8fa5aaa586f53fccf341892d58a6e9ad2005`；未重跑模型 |
| 故障回滚 | 先插入来源表及500行为，在行为第二批前确实注入故障，七表插入量全回到0；DDL空表保留，未冒称DDL可回滚 |
| 非法恢复 | 错误外部SHA与非空目标均拒绝，恢复副本保持不变；实际FLOAT结构也被门禁拒绝 |
| 应用功能 | 12项MySQL接口检查覆盖指标/分母/分页/用户/空态/四类研究/HTML与ZIP/前端入口；通用CSV与Excel实际导出，新增2条记录仅在MySQL演示库 |
| 重启持久性 | 真实关闭与重启，服务器UUID保持、进程PID变化，演示库与恢复库全摘要均保持，SQLite七表不变，见[持久性证明](mysql-durability-verification.json) |
| 日常复核 | [最终只读验收](mysql-runtime-verification.json)严格比较SQLite与MySQL六表，并核对MySQL七表检查前后不变；两工作台的导出历史允许独立增长 |
| 用户命令 | 新备份生成成功、向非空库恢复被拒、活跃MySQL profile换端口/换数据库被拒，原实例和所有权文件不变，见[命令实测](mysql-command-verification.json) |

完整后端测试169项通过，1项POSIX专用检查按平台跳过；脚本单元测试33项通过；PowerShell启动17项与停止12项隔离用例通过。停止先核对完整进程集合再操作，跨端口记录覆盖变异已被捕获。证明见[启动](mysql-profile-launcher-verification.json)、[停止](mysql-stop-profile-verification.json)及[变异](mysql-profile-mutation-verification.json)。研究数学与前端源代码未改，沿用此前已保存的独立数学/视觉证明，不把它们说成本轮重跑。

验收器输出仅允许JSON报告，拒绝覆盖数据库、私有配置、基线及已固定输入。未支持的命名JSON绑定/内联多值等浮点写法在SQL前拒绝，不静默退回有损JSON解析。当前应用和迁移使用的直接列映射、批量插入、单行更新路径均已验证。

## 材料与边界

操作命令、空目标恢复、换机、私有账号和Windows ASCII目录别名见[MySQL指南](mysql-guide.md)，精度及事务方案见[设计说明](mysql-design.md)。备份只含七张应用表，不含模型、CSV、账户、服务配置、二进制日志或AUTO_INCREMENT历史计数；仍须保留不可变文件目录。凭据没有写入报告，证书主机名校验关闭而CA校验开启，范围限定本机回环实例。

迁移执行期间补充了验收器输出保护和日常六表比较，最终冻结版本另完成全量只读复核与单元测试。全流程JSON中的verifier文件SHA在写报告时采集，不冒称为加载时源码快照；最终写入层版本由带源码SHA的DML探针核对。旧模型、研究清单和数据快照字节保持原样，固定发布清单见[release-baseline.json](release-baseline.json)。
