# 1.14 工作台界面指南

用户选定结合“清透工作台”和“深色研究台”，现已应用到七个正式页面。

## 使用

SQLite入口：http://127.0.0.1:8000/#overview；MySQL入口：http://127.0.0.1:8011/#overview。沿用原start.cmd和mysql-demo.cmd启动方式。

顶部月亮/太阳按钮切换明暗模式，偏好沿用原浏览器存储；旁边的展示按钮隐藏侧栏。紧凑文字导航保留所有七页。日期、分类、官方周次、导出、实验和数据版本入口继续按原有能力开放。

浅色采用青绿与雾灰，强调连续指标和可读正文；深色采用冷蓝与分层背景，适合查看研究表格。正文14px、表格13px，辅助文字及图表标注至少12px。图表与图例随主题同步，观看率与行为结构的语义颜色保持一致。

内容研究将Recall条形对比、完整指标、配对区间放在主区，用户、目标、训练候选、特征与拟合次数放在方法区。切换低历史协议后，分母由488用户/2902目标切换为518用户/3033目标；图形和表格同步使用同一冻结结果。两个协议仍无稳定准确性优势证据。

手机使用左侧抽屉导航。关闭时从键盘和辅助阅读中隐藏；打开后Tab/Shift+Tab循环，Esc关闭并返回打开按钮。切回桌面宽度时自动退出导航对话框。页面切换回到顶部；研究与明细宽表在自身容器滚动。

## 范围与结果

本次只调整呈现和导航体验，没有增加数据导入、训练、研究注册或排名推理。两个来源继续独立，VK仍使用官方周次和单独基线；ShortVideo内容结果不会出现在VK面板。

SQLite与MySQL七表、旧版本/模型/研究、Parquet与内容证据按哈希保护。内容研究仍是标准TF-IDF基线，目录覆盖增大不等于线上CTR或因果收益；来源核验限制继续保留在页面中。

实际效果：[浅色概览](workspace-light-desktop.jpg)、[深色研究](workspace-dark-desktop.jpg)、[手机研究](workspace-mobile.jpg)、[图表区](workspace-charts.jpg)。完整验收以[发布证明](workspace-ui-release-verification.json)为准。

## 后续维护

全局外观优先修改frontend/src/workspace.css；框架和交互在App.vue；图表外观在chart-theme.js与components/Chart.vue；内容研究布局在components/ContentBenchmark.vue。其他组件保留业务结构，已有局部CSS同步提升字号和主题背景。

定位文件见[前端索引](FRONTEND_UI_MAP.md)，取舍见[设计说明](workspace-ui-design.md)。没有安装新依赖。开发使用npm.cmd run dev，完成后运行npm.cmd test、npm.cmd run build，检查实际浏览器并执行新的清单验收。
