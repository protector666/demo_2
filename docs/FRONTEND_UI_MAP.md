# 前端 UI 文件索引与优化流程

核对日期：2026-11-17，当前项目1.14.0。前端使用Vue 3、Vite、ECharts和lucide-vue-next。用户选择的清透/深色混合界面已经应用。

## 建议流程

1. 确定视觉方向与优先页面：字号、信息密度、配色、导航和图表阅读层级。建议先以分析概览做一页样板。
2. 修改全局框架与样式：侧栏、顶部栏、筛选区、按钮、表格、弹窗、明暗主题和断点。
3. 将样板应用到七个页面及其子组件，保留指标名称、分母、来源与研究限制的可见性。
4. 在开发服务验证交互、深色模式、桌面/手机、空数据、加载和错误状态。
5. 运行前端测试、生产构建和项目验收，确认历史数据摘要及研究产物；完成审查后再冻结下一版本清单。

## 全局框架、样式与入口

| 文件 | 职责 |
|---|---|
| [App.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/App.vue) | 主框架、侧栏、导航、顶部栏、标题、全局筛选、主题按钮、提示与指标抽屉；七页映射也在这里 |
| [style.css](E:/codex/短视频系统2.0/demo_2/frontend/src/style.css) | 全局字体、颜色变量、间距、布局、卡片、按钮、表格、抽屉、深色/展示模式及响应式断点 |
| [workspace.css](E:/codex/短视频系统2.0/demo_2/frontend/src/workspace.css) | 1.14主题变量、紧凑导航、统一字号/间距、连续指标、表格与手机断点；全局视觉优化优先修改这里 |
| [chart-theme.js](E:/codex/短视频系统2.0/demo_2/frontend/src/chart-theme.js) | 从主题变量解析图表颜色；只适配外观，保留原始观测、dataset与formatter |
| [data-quality.css](E:/codex/短视频系统2.0/demo_2/frontend/src/data-quality.css) | 来源提示、恢复/版本/导入等数据质量相关区域样式 |
| [experiment-evaluation.css](E:/codex/短视频系统2.0/demo_2/frontend/src/experiment-evaluation.css) | 实验任务、评价证据、协议和配对比较样式，由实验页引入 |
| [main.js](E:/codex/短视频系统2.0/demo_2/frontend/src/main.js) | Vue挂载入口，引入全局样式 |
| [index.html](E:/codex/短视频系统2.0/demo_2/frontend/index.html) | HTML页面入口、标题与站点图标引用 |
| [favicon.svg](E:/codex/短视频系统2.0/demo_2/frontend/public/favicon.svg) | 浏览器标签图标 |
| [DESIGN.md](E:/codex/短视频系统2.0/demo_2/frontend/DESIGN.md) | 现有视觉定位、颜色、字体与布局说明 |

部分组件和Data.vue含有自己的`<style scoped>`，修改全局CSS后也应检查这些局部样式。CSS目前不少规则集中在长行，优化时可按模块整理格式。

## 七个页面

| 页面 | 文件 | 主要内容 |
|---|---|---|
| 分析概览 | [Overview.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/pages/Overview.vue) | 指标带、趋势、行为结构、分类表现和洞察 |
| 数据管理 | [Data.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/pages/Data.vue) | 数据源、导入、恢复、版本、文件目录及Parquet分析 |
| 行为探索 | [Behaviors.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/pages/Behaviors.vue) | 行为明细、筛选、表格与分页 |
| 用户画像 | [Users.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/pages/Users.vue) | 用户分群、用户列表和画像详情 |
| 推荐实验室 | [Experiments.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/pages/Experiments.vue) | 实验执行与比较、内容基线、VK基线及多样性研究 |
| 时长偏差研究 | [Bias.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/pages/Bias.vue) | 时长诊断、阈值、消融及匹配比较 |
| 报表中心 | [Reports.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/pages/Reports.vue) | 导出选项、历史报表和稳健性/分组研究 |

## 全部22个界面子组件

| 文件 | 界面职责 |
|---|---|
| [Chart.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/Chart.vue) | ECharts公共封装、默认颜色/字体/提示框、主题与尺寸适配；各页仍可通过option覆盖 |
| [DataState.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/DataState.vue) | 加载、错误、空数据状态 |
| [Pagination.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/Pagination.vue) | 分页控件 |
| [SourceQuality.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/SourceQuality.vue) | 全局数据来源与质量提示 |
| [ActionsSummary.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/ActionsSummary.vue) | 行为动作摘要 |
| [CategoryAnalysis.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/CategoryAnalysis.vue) | 根分类多标签图表、表格与导出 |
| [RecoveryPanel.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/RecoveryPanel.vue) | 恢复记录、隔离与来源证据 |
| [DatasetVersions.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/DatasetVersions.vue) | 数据版本列表、详情和恢复确认 |
| [CohortImport.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/CohortImport.vue) | ShortVideo样本导入表单与状态 |
| [VkImport.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/VkImport.vue) | VK导入表单与状态 |
| [GeminiSource.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/GeminiSource.vue) | 原始文件目录、字段搜索与来源信息 |
| [ParquetAnalysis.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/ParquetAnalysis.vue) | 全量Parquet独立分析与筛选 |
| [ExperimentRunner.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/ExperimentRunner.vue) | 实验启动、进度、取消与任务信息 |
| [EvaluationEvidence.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/EvaluationEvidence.vue) | 评价协议、划分、分母和证据详情 |
| [PairedComparison.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/PairedComparison.vue) | 模型配对比较与区间 |
| [StudyRunner.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/StudyRunner.vue) | 研究任务执行、进度和取消 |
| [AblationStudy.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/AblationStudy.vue) | 消融研究面板 |
| [MatchedStudy.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/MatchedStudy.vue) | 匹配比较研究面板 |
| [DiversityStudy.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/DiversityStudy.vue) | 多样性研究面板 |
| [RobustnessStudy.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/RobustnessStudy.vue) | 稳健性与分组结果面板 |
| [VkBenchmark.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/VkBenchmark.vue) | VK官方划分基线结果与报告 |
| [ContentBenchmark.vue](E:/codex/短视频系统2.0/demo_2/frontend/src/components/ContentBenchmark.vue) | 1.13内容TF-IDF基线、暖用户/低历史协议、分组与报告 |

## 交互与数据辅助代码

| 文件 | 职责 |
|---|---|
| [store.js](E:/codex/短视频系统2.0/demo_2/frontend/src/store.js) | 页面/筛选/主题状态、数据查询、刷新、下载与提示 |
| [api.js](E:/codex/短视频系统2.0/demo_2/frontend/src/api.js) | API请求、数值/日期格式化等 |
| [quality.js](E:/codex/短视频系统2.0/demo_2/frontend/src/quality.js) | 来源质量和能力说明 |
| [experiments.js](E:/codex/短视频系统2.0/demo_2/frontend/src/experiments.js) | 实验比较与指标显示辅助 |
| [studies.js](E:/codex/短视频系统2.0/demo_2/frontend/src/studies.js) | 研究结果、协议与区间显示辅助 |
| [matched-studies.js](E:/codex/短视频系统2.0/demo_2/frontend/src/matched-studies.js) | 匹配研究显示辅助 |
| [diversity-studies.js](E:/codex/短视频系统2.0/demo_2/frontend/src/diversity-studies.js) | 多样性结果显示辅助 |
| [robustness-studies.js](E:/codex/短视频系统2.0/demo_2/frontend/src/robustness-studies.js) | 分组和区间图显示辅助 |
| [gemini-source.js](E:/codex/短视频系统2.0/demo_2/frontend/src/gemini-source.js) | 文件目录、字段检索和来源状态显示辅助 |
| [vk-benchmark.js](E:/codex/短视频系统2.0/demo_2/frontend/src/vk-benchmark.js) | VK结果与能力限制显示辅助 |
| [dialog.js](E:/codex/短视频系统2.0/demo_2/frontend/src/components/dialog.js) | 对话框焦点和键盘行为 |

## 开发与构建

确保后端8000运行，在PowerShell执行：

```powershell
Set-Location 'E:\codex\短视频系统2.0\demo_2\frontend'
npm.cmd run dev
```

开发地址为[http://127.0.0.1:5173](http://127.0.0.1:5173)，`/api`代理到8000；修改源码后热更新。

完成修改后执行：

```powershell
npm.cmd test
npm.cmd run build
```

[package.json](E:/codex/短视频系统2.0/demo_2/frontend/package.json)定义命令和依赖；[vite.config.js](E:/codex/短视频系统2.0/demo_2/frontend/vite.config.js)定义端口、代理及构建。

[frontend/dist](E:/codex/短视频系统2.0/demo_2/frontend/dist)是构建生成目录，8000/8011工作台使用这里的产物。UI开发修改`src`和`public`后构建，直接编辑dist会被下一次构建覆盖。`node_modules`是依赖目录。

现有前端测试位于[frontend/tests](E:/codex/短视频系统2.0/demo_2/frontend/tests)。测试和构建后应检查浏览器实际渲染，再进行项目版本验收；旧1.13清单保留，1.14按审查后的文件重新冻结。后续源码变化需要相同的审查与验收流程。
