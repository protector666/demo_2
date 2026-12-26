# 第二十九阶段 · 跨页面分析流程

2026-12-26，`feature/stage29-cross-page` 从 `main` 的 `04f4a6d` 接续。收尾时仅本地提交，随后菲比独立核验并合并同步至 `48f0098`。沿用 1.32.0-rc.1 包版本，保留第二十八阶段分支、1.31.0 发布基线与第二十七阶段冻结候选。下文证据相对于本机 `.runtime/stage29/`。

## DEV-094 研究地址

原地址已有来源、周次或日期、分类、曝光方式、阈值、群体、日志搜索与分页排序、画像、报告分区和概览变化指标。原实验室只恢复数据源，研究位置和对照留在组件里。

新地址仅在推荐实验室解析研究参数。清华 9 个入口和 5 个专项、VK 10 个入口、快手 6 个入口按各自允许值解析。旧地址仍进原默认页，错误或跨源分区回退。可直接打开并刷新下列本地片段。

- `#experiments?lab=studies&study=ablation`
- `#experiments?dataset=vk_lsvd&week=25&lab=protection`
- `#experiments?dataset=kuairand_pure&lab=recall`

核对 `route.log` 的 15 项路由和兼容测试。首次刷新 VK 专题发现数据源信息尚未就绪时提前请求，出现一次 422。已改为等待元数据，再按对应快照读取。

## DEV-095 模型对照

清华矩阵保留协议、A/B 顺序、准确性目标、可选目标和前沿开关。训练种子从已核验的 A 实验读取。实验记录另存最多四个勾选项。实验编号只在当前版本、快照摘要与协议指纹一致的凭证分组内解析。过期、重复或混合协议的选择显示原因，须主动选择当前默认值。策略矩阵拒绝跨种子组合。原诊断与实验记录保留原有比较边界。

实测从音乐分类和 80% 阈值进入清华矩阵，选种子 7、更换 B、选择 Precision 和耗时，刷新并进入效果诊断，再回到概览和矩阵。矩阵请求只传期望版本、种子和实验编号，刷新前后请求内容一致。首次勾选恢复测试发现核验尚未完成时对比条提前出现，已隐藏未核验的对照和操作。见 `cross-error.png`。

## DEV-096 返回定位

同源侧栏往返保留最近研究位置，切换数据源清除记忆。研究页明确提示筛选保留范围。常规筛选仅供回到行为分析使用，不改变冻结实验。页面切换时在当前浏览器历史条目登记滚动位置及唯一触发控件。返回时等待异步列表渲染，再按控件与视口的相对位置定位。键鼠操作、弹窗或超时会结束恢复。未找到唯一触发控件时仅恢复位置。当前不保存训练草稿、案例弹窗、专题内部所有二级选项或跨浏览器访问记录。

## DEV-097 本机验收

- 功能提交 `0d55544`。本轮 `npm.cmd --prefix frontend test` 通过 167 项，`.\.venv\Scripts\python.exe -m pytest backend/tests scripts/tests -q -rs` 通过 489 项和 17 个子测试，Windows 跳过一项 POSIX 权限测试，Starlette 客户端有一条弃用提示。见 `release-frontend.log`、`regression.log`、`release-build.log`。未重跑无关算法和上一阶段性能测量。
- 本阶段 Chrome 合计 58 个场景。构建 `f38d39d0ec0067c6bc90` 的三源七页、深浅主题、画像、变化分析返回和 VK 导览共 51 个，见 `pages-dims.json`、`sources-dims.json`、`guide-dims.json`。最终构建 `65aa1e0de4aaf5a7c974` 修复实验记录核验期间的提前展示，跨页专项通过 7 个，见 `cross.cjs`、`confirmed-dims.json` 与同前缀截图。验证两条记录重新勾选、过期编号阻断、三源刷新无失败请求，以及行为明细第 2 页按时长升序进入画像后返回，原按钮重新获得焦点，滚动位置恢复至 621 像素。早期脚本误读片段参数和标签匹配不精确的试跑已排除。
- 复用已恢复的第 29 阶段隔离库执行 `check.cmd --offline --database .runtime/stage29/checked/demo_2/backend/data/pulselens.db --output .runtime/stage29/original.json`，相对 1.31.0 为 2/3，逻辑表及数据库通过。文件差异较上轮 70 项增加 `frontend/src/components/KuairandReport.vue`，用于携带原筛选。正式构建未变。按最终隔离构建和本轮文件核对，离线 3/3、在线 27/27，见 `accepted-manifest.json`、`accepted-delta.json`、`accepted-offline.json` 和 `accepted-live.json`。
- 指定备份清单 SHA-256 为 `419efb290ef6eab023ba3ed71e04bcaa3905a40276df78675b3f31c2238301d2`。服务启动和凭证相关操作可能写入，故从独立备份恢复一个真实隔离副本 `.runtime/stage29/checked/demo_2/backend/data`，159 个文件、234,231 条行为。重连后沿用同一副本。见 `verified.log`、`restore.log`。停服后对比清单、文件集合、字节和 SHA-256 的结果见 `data-audit.json`。仅当全部相同才将上述数据目录列为候选，本轮未删除任何数据。其他阶段与正式库均保留。
- 只做本机验证，QA-001、移动端与答辩继续暂缓。后续[第三十阶段](STAGE30.md)仅处理稳定性收尾。
