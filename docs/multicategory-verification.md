# 1.11 多分类统计验证记录

2026-11-16。新增根分类多标签统计，实际入口为分析概览中的“查看根分类多标签统计”。默认旧主分类图不变，没有新导入、训练、排名推理、模型或研究记录。

| 项目 | 结果 |
|---|---|
| 后端完整回归 | 246 通过，1 项 POSIX 专用跳过，其中新增统计测试 12 项 |
| scripts unittest | 41 通过 |
| 前端既有回归 / 最终构建 | 72 通过 / 成功 |
| Windows 启动 / 停止隔离检查 | 17 / 12 通过 |
| 隔离变异 | 去掉 1/m、去掉 known 判断均被测试捕获，生产文件未改 |
| 独立重算 | SQLite 和 MySQL 各 4 组筛选，逐桶全部计数、六类反馈权重和率均一致 |
| 导出 | 同组筛选 CSV/Excel 全量对照通过；空筛选仍有来源、版本和定义 |
| 浏览器 | 全样本、主分类“生活”5358事件、未来日期空结果、VK不支持、MySQL面板通过 |
| 手机 / 桌面 | 390px页面scrollWidth375，1280px页面scrollWidth1265；表格在自身区域滚动 |
| 实际下载 | CSV 54034字节，Excel 17218字节；37桶内容、版本和总贡献94386均核对 |
| 控制台 / 视口 | 无 error；临时视口覆盖已恢复 |
| 历史保护 | SQLite七表、MySQL七表与开发前分别一致；93项不可变产物保持原字节 |

独立脚本 [verify_categories.py](../scripts/verify_categories.py) 不导入应用聚合函数，从不可变事件CSV用Fraction逐事件核对权重守恒，检查全样本、2022-09-16、主分类、空事件集合。结果见 [SQLite证据](multicategory-independent-sqlite.json)、[MySQL证据](multicategory-independent-mysql.json)。Excel压缩包的创建时间可能随下载变化，因此下载内容逐字段核对，不能要求不同时刻生成的整个zip字节相同。

实际数据为94386事件、95335分类覆盖、94386分摊贡献。118条部分未知根关系（ID215/541/1879的字典层级为2/2/3）进入未知桶，未知贡献59，完全未知0条。分类字典核对SHA256，未改原始分类或存储关系。详见[口径说明](multicategory-guide.md)及[自查](multicategory-review.md)。

验收采用审查后的新清单，不通过刷新旧清单掩盖变更。开发前399文件的1.10已接受清单保存在 `.runtime/release-baseline-1.10-accepted.json`，SHA256为 `9fdfffdc2c4cfbcf4871fc299dbfaae7b27acc24e50efb3b47665d3914a40e5c`。候选在线/离线结果另存 `.runtime/multicategory-acceptance-live.json`、`.runtime/multicategory-acceptance-offline.json`；最终版本证明另存 `multicategory-release-verification.json`，不纳入自己的清单输入，避免循环校验。

工具过程中的非产品问题：主机账户私有MySQL配置与服务停止需要正常受审执行；组合长shell曾无输出退出，拆为单独启停/测试后成功。独立脚本初稿将HTTP头当作大小写敏感，已规范为小写。浏览器导航初期定位控件过早，稳定状态下核对通过。下载工具实际等待约363秒，随后核对了本地实际文件，没有重复下载。手机首版横轴刻度重叠，已用k千位刻度和hideOverlap修复并保存最终截图。

![桌面统计](multicategory-desktop.jpg)

![手机统计](multicategory-mobile.jpg)

本阶段只支持根分类与当前在线cohort，尚未实现自选细分类层级或全量Parquet查询。VK不提供分类、CTR语义未核验、原有研究收益区间包含零等既有边界保持。
