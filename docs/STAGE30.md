# 第三十阶段 · 路由与对照稳定性

2026-12-26，菲比已核验并同步阶段 29。接续时本地 `main`、`origin/main` 和 `feature/stage29-cross-page` 均指向 `48f009809628b9e60cc3d94aa68692fd5efa15af`。从 main 新建 `feature/stage30-stability`，登记 `0557667`，功能及测试 `35b41ed`。以下证据均在本机 `.runtime/stage30/`，不随 Git 迁移。

## DEV-098 路由与返回

- 原先只在离开页面时检查控件唯一性，恢复时取首个匹配项。现在每次恢复均复核唯一性、可见性和禁用状态。若后续渲染使匹配失效，只撤销恢复逻辑设置的焦点，按原纵向位置滚动。保留原有 6 秒上限、弹窗及用户操作中断机制。
- 行为明细第 2 页按时长升序进入画像后退，延迟列表 500 毫秒仍回到原按钮。浏览器内将另一行改成同一返回键，焦点退出，位置保持 621 像素。刷新后唯一按钮重新聚焦。见 `actual-return.png`、`edges-duplicate.png`、`edges-refresh.png`。
- 清华概览选音乐和 80% 阈值，切换 VK 后地址只保留来源。后退恢复清华筛选，前进并刷新仍在 VK 深色概览。浅色切换、VK 第 25 周保护专题和快手召回刷新通过。沿用原筛选及换源逻辑，未扩展专题内部状态。

## DEV-099 对照核验

- `baseline.log` 记录旧解析器接受重复协议和失效分区附带错误编号。现在两类链接均提示无法恢复，等待用户主动重选，未发矩阵请求。无对照的旧分区仍回退默认页。新增路由测试覆盖规范化往返、混合协议和跨源忽略。
- 凭证请求失败时实验会归入历史组，原勾选绑定仍可能显示链接里的编号。现在历史组不显示勾选，地址保留。浏览器拦截核验请求，延迟后返回 503（含自动重试），加载和失败期间无对比条，失败后无勾选。恢复真实接口并点击重新核验，两项勾选与地址均恢复。模拟空凭证时出现空态，重新核验后矩阵正常。见 `edges-failed.png`、`edges-retry.png`、`edges-empty.png`、`edges-recovered.png`。
- 真实清华矩阵选种子 7、更换 B、选择 Precision 和耗时，刷新请求一致，诊断保留 A/B 顺序，往返概览保留分类，过期编号阻断。未修改研究指标、种子策略或默认模型。

## DEV-100 本机验收与边界

- `npm.cmd --prefix frontend test` 169/169，`.\.venv\Scripts\python.exe backend/app/workbench.py` 构建 `46a1f93d0e701bcf4f72`。见 `frontend.log`、`build.log`。桌面 Chrome 1440×960 使用同一构建，`cross.cjs actual` 7 个真实场景，`edges.cjs edges` 10 个检查点（含上述模拟）。`actual-dims.json`、`edges-dims.json` 及同名前缀截图显示页面无横向溢出，每页一个主标题、一个活动导航项，未捕获页面异常。
- 停服后执行 `check.cmd --offline --database .runtime/stage30/checked/demo_2/backend/data/pulselens.db --output .runtime/stage30/original.json`。相对 1.31.0 通过 2/3，SQLite 完整性及七张逻辑表通过。固定文件检查失败，71 个差异路径与阶段 29 一致。此次改动的源文件及测试均为正式清单以外的后续新增文件，详见 `metadata.log` 及 Git 差异。未替换 1.31.0 清单、标签、原构建或阶段 27 冻结候选。阶段 29 的开发清单 3/3、在线 27/27、Python 回归均属历史证据。本轮仅前端变动，未重跑后端、训练或研究复算。
- 独立备份 `checked-backup/manifest.json` 的 SHA-256 为 `419efb290ef6eab023ba3ed71e04bcaa3905a40276df78675b3f31c2238301d2`。服务可能写入，故从备份按清单逐文件校验并复制至本阶段唯一临时目录 `checked/demo_2/backend/data`，未使用链接。此次用 `restore.py` 复制文件，浏览器检查后才按清单补齐 158 个非数据库文件时间戳，未验证依赖时间戳的导入或缓存流程。后续恢复请直接使用交接规范中的 `workspace_backup.py restore`。见 `verified.log`、`before.json`、`metadata.py`、`metadata.log` 和停服后 `data-audit.json`。159 个文件共 2,618,756,660 字节，集合、大小与 SHA-256 全部一致。
- 按 `.runtime/stage*/checked/demo_2/backend/data` 统计共 4 份（27～30），另有 1 份指定独立备份。保留阶段 29，本轮仅将阶段 30 临时数据列为清理候选，须另行授权。未删除文件。保留 91 个未跟踪展示文件。阶段收尾时仅本地提交。随后菲比独立复核，并合并同步至 `b066392`。QA-001 异机安装、移动端、答辩与正式发布暂缓。
