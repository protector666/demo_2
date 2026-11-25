# Gemini 文件目录验证

2026-11-16，1.10。当前入口为“数据管理 → 清华 ShortVideo → Gemini_job 文件怎么用”。

原始日志已接入；分类 CSV 和字段说明 Excel 是配套文件。本轮完成独立离线审计、目录 API、当前版本来源绑定、字段检索与 JSON 文件下载，没有新增导入或训练。

实际结果：全量保留展开记录 4,083,546 行，全部匹配分类 ID 与层级；分类表 826 行、820 个 ID，6 个 ID 的英文译名冲突。原始 28 列缺少 click 定义；说明独有 effective_view，系统明确标为观看超过 3 秒派生口径。当前样本仍为 94,386 个事件、1,000 位用户、53,809 个视频。

- [完整审计目录](gemini-source-catalog.json)：五项输入 SHA256、分类计数、冲突条目、来源与说明字段差异。
- [独立复核](gemini-catalog-independent-verification.json)：不导入应用代码，使用 csv 逐行检查全部恢复记录、原件哈希与字段差异，同时核对 SQLite 在线 API。
- [浏览器验证](gemini-catalog-browser-verification.json)：桌面、手机、检索、空结果、源隔离与 MySQL 页面检查；视口已复原。
- [实际下载比对](gemini-catalog-download-verification.json)：浏览器保存 9,906 字节 JSON，与 SQLite、MySQL 的目录及下载接口一致。
- [处理指南](gemini-data-guide.md)：已有处理范围和后续多标签分摊、Parquet 分析层、独立冷启动评估路线。

测试结果为后端 234 通过、1 项 POSIX 专用跳过，前端 72 通过，脚本 41 通过，PowerShell 启动身份检查 17 通过、停止配置检查 12 通过，构建通过。下载接口最终变更以 7 项相关后端测试再次验证，没有重跑历史模型。

页面只检查文件大小与修改时间，明确将 SHA256 描述为审计时的字节记录。输入缺失或变化、来源不匹配、报告格式错误均有专门用例。当前 93 项不可变文件及七张 SQLite 逻辑表与上一版交付一致，MySQL 历史导出记录保持其独立范围。

新版固定清单审查和在线只读验收结果另存 `gemini-catalog-release-verification.json`，不将验证输出写入被校验的输入清单，避免循环自校验。
