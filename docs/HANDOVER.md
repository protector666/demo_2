# 接手 PulseLens

从 `demo_2/` 工作。先看[项目现状](PROJECT_STATUS.md)，再查[项目任务板](ROADMAP.md#当前进度)。本轮从[锁定环境与恢复保障](STAGE32.md)进入。保留[概览与体验对照](STAGE28.md)及[候选交付与研究结论](CANDIDATE.md)。原 1.31.0 产品与论文材料见[正式交付索引](delivery-index.md)。带日期的 `PROJECT_HANDOFF_2026-11-21.md`、`NEW_CHAT_PROMPT.md` 和 `.planning/` 保存历史背景，当前接管版本见项目现状。

## 接续开发阶段

收到「执行下一阶段任务」或同义请求，先核对[当前进度](ROADMAP.md#当前进度)与[执行记录](ROADMAP.md#执行记录)。以任务板固定编号为准，直接接续上次中断的阶段，或在上一阶段已验收后执行下一阶段。每次按一个阶段推进，逐项记录已完成内容、验收结果和剩余工作。用户明确指定范围时以最新要求为准。

- 已有部分成果时先复核可复用范围，仅补未完成项。记录缺少的环境或资源，继续同阶段可独立开展的工作。
- 交接前把当前分支、证据路径、未解决的问题及下一次的首个操作写回任务板。若中断时尚未来得及写回，先核对工作区与本机验收文件，避免重复导入、训练或发布。
- 研究路线和早期对话仅供参考。阶段推进、验收和是否发布分别记录。论文、答辩和演示视频暂缓。

## 数据快照复用与清理规范

2026-12-26：已验证并清理第15～26阶段 `checked/demo_2/backend/data` 下12份完全一致的数据副本（159文件/份，共1,908文件、31,425,079,920字节）；保留各阶段代码、报告、日志、截图等证据，以及第27和28阶段完整验收副本。独立检查点位于项目父目录下 `本地备份/PulseLens-20261226-main-checkpoint/`，其中 `DUPLICATE-CLEANUP-20261226.txt` 是清理凭据，`checked-backup/` 是已验证的数据备份，`source-history.bundle` 保留合并前 Git 历史。该备份在同一磁盘，不能代替异盘备份。

- 每次任务先确定数据版本、文件清单及其摘要。若数据未改变且验证只读，复用已有的已验证快照，不能直接操作正式运行库。需要启动可能写入的服务、导入、训练、生成报告或恢复试验时，使用阶段专属隔离副本；不得以可写链接/硬链接替代真实隔离。只在确需变更数据快照时生成新版本。
- 从 `demo_2` 校验当前独立备份（不生成副本、不改写数据）：

  ```powershell
  .\.venv\Scripts\python.exe scripts/workspace_backup.py verify --bundle '..\本地备份\PulseLens-20261226-main-checkpoint\checked-backup' --sha256 419efb290ef6eab023ba3ed71e04bcaa3905a40276df78675b3f31c2238301d2
  ```

- 如确需独立写入副本，在确认对应版本与协议后使用同一脚本的 `restore` 子命令，保留相同 `--bundle` 与 `--sha256` 参数，加上 `--output` 指向本阶段尚不存在的独立 `backend/data` 目录；该命令会核验内容与恢复时间戳。不要覆盖现存目录。若数据版本不同或备份不可用，停止复用并先确认正确来源，不从其他阶段猜测补齐。
- 阶段结束时记录输入快照摘要、代码提交、复算条件、验收日志、报告和独有数据变化。对不再需要的数据副本，先停写入进程、逐文件核验清单/大小/SHA-256，与独立可恢复副本完全一致才列入清理候选，经所有者授权后仅清理确切重复数据路径并记录回执。不能匹配或含新数据的目录保留；不删除整个阶段目录、原始数据、正式运行库、冻结候选及历史验收证据。第15～26阶段若确需复验，先按上述清单恢复独立副本，不重新长期保存12份相同数据。

## 第三十二阶段接管点

2026-12-26，`feature/stage32-recovery-readiness` 从 main 的 `c319c98` 建立，仅本地提交。菲比复核时先在 `demo_2` 查看 `git status -sb`、`git log -3 --oneline` 和 `git diff --stat main...HEAD`。保留 91 个未跟踪展示文件。

- 核对[阶段 32](STAGE32.md)与 `.runtime/stage32/` 下的 `receipt.json`、`installed.json`、`storage-map.json` 和测试日志。干净检出 `clean/` 使用独立虚拟环境，来源为本地 bundle，未配置 GitHub 作为该副本的来源。
- 恢复当前基点用项目父目录 `本地备份/PulseLens-20261226-stage32-c319c98/source-history.bundle`，先核对[独立摘要](STAGE32.md#dev-105-源码检查点与磁盘)与 `git bundle verify`。数据仍用旧检查点的 `checked-backup/`。新目录仅附快照清单。两者均在 E 盘，D 与 C 共用系统盘，异盘保障待补。未清理、推送、合并或发布。

## 第三十一阶段接管点

2026-12-26，`feature/stage31-delivery-readiness` 从 `main` 的 `b066392` 建立。DEV-101～103 已由菲比核验并合并同步至 `c319c98`。下列为当时记录。先在 `demo_2` 核对 `git status -sb`、`git log -3 --oneline` 和 `git diff --stat main...HEAD`，保留 91 个未跟踪展示文件。

- 对照[本机交付清单](STAGE31.md)与 `.runtime/stage31/` 的 `inventory.json`、`backup.json`、`original.json`、`plan.json`、`tests.log`、`launcher.json` 和 `stop.json`。本机开发环境可见系统包，锁定安装另用干净目录。旧检查点的源码包不含当前 main。
- 本轮未启动服务，未增加或清理阶段数据。保留阶段 27～30 副本与指定独立备份。QA-001 仍部分完成。复核后由所有者决定是否安排发布前检查，不自动发布或推进新阶段。

## 第三十阶段接管点

2026-12-26，`feature/stage30-stability` 从 `main` 的 `48f0098` 建立。DEV-098～100 已本机验收，功能提交 `35b41ed`，后经菲比独立复核并合并同步至 `b066392`。下列为当时的交接步骤。

1. 在 `demo_2` 执行 `git status -sb`、`git log -3 --oneline` 和 `git diff --stat main...HEAD`。保留 91 个未跟踪展示文件。对照[第三十阶段](STAGE30.md)与 `.runtime/stage30/` 下的 `actual-dims.json`、`edges-dims.json`、`original.json` 和 `data-audit.json`。
2. 重点核对同名控件取消定位、重复协议阻断、核验失败隐藏勾选及重试恢复。服务已停，保留第 27～29 阶段副本和本轮临时副本。清理、推送、合并及发布均须另行授权。本阶段就此结束。

## 第二十九阶段接管点

2026-12-26，`feature/stage29-cross-page` 从 `main` 的 `04f4a6d` 接续。收尾时仅本地提交，后由菲比核验并合并同步至 `48f0098`。以下为当时的交接记录。

1. 先在 `demo_2` 运行 `git status -sb`、`git log -3 --oneline` 和 `git diff --stat main...HEAD`。保留未跟踪展示目录。核对[本轮记录](STAGE29.md)与 `.runtime/stage29/` 的证据。
2. 在清华矩阵更换种子、对比模型和目标准确性，刷新后进入诊断。核对筛选返回、过期链接提示、行为明细进入画像后退。VK 和快手直达片段见本轮记录。地址保留选择，不包含模型结果。
3. 服务使用本阶段专属恢复副本。再次操作前核对 `data-audit.json` 和备份摘要，清理仍须单独授权。保留上轮快照及正式基线。下一步只建议在验收后按实际反馈决定是否补充专题内部视图恢复。

## 第二十八阶段接管点

2026-12-26，`feature/stage28-overview` 从 `bfed9d4` 接续。DEV-090 至 DEV-093 已完成，功能提交 `4105e66`。最初只同步同名功能分支；2026-12-26 经所有者确认，`main` 已快进到阶段28验收提交 `0655e8f` 并同步 GitHub，原 1.31.0 发布基线及阶段27冻结候选标签仍保留。沿用包版本，通过 Git 分支、提交与构建标识区分开发界面和冻结候选。

1. 从 `demo_2` 执行 `git status -sb`、`git log -3 --oneline` 与 `git rev-list --left-right --count "HEAD...@{upstream}"`。保留未跟踪的展示素材。先看[任务板](ROADMAP.md#当前进度)、[本阶段验收](STAGE28.md)和[逐轮数据](stage28-performance.json)。
2. 本机运行 `.\start.cmd` 查看新版。对照页 `.runtime/stage28/comparison.html` 可以切换三源及拖动查看。真实数据副本位于 `.runtime/stage28/checked/demo_2/backend/data`。复查先选清华近似完播率，核对全期、两期和共同用户，再从「查看变化分析」下钻返回。
3. 上轮稳定候选留在 `feature/stage27-delivery`。复核该版本请在独立的 `bfed9d4` 检出目录按[冻结说明](CANDIDATE.md#复核清单)操作。当前开发树与旧锁定清单存在预期差异，切勿用新结果刷新旧清单。
4. 下一步建议第二十九阶段聚焦跨页面分析流程。先列出已支持的路由状态，优先补齐研究分区、模型对照、返回焦点与滚动位置。保留实验协议与行为筛选的边界。异机安装、移动端、答辩和正式发布继续暂缓。

## 第二十七阶段接管点

2026-12-25，`feature/stage27-delivery` 从 `4951d9b` 接续。DEV-086 至 DEV-089 已完成，[本机验收记录](STAGE27.md)与[交付候选](CANDIDATE.md)为当前入口。本阶段已获本地提交和上传新分支授权。保留 main、正式构建、展示素材、源数据与历史报告。

1. 在 `demo_2` 执行 `git status -sb`、`git log -3 --oneline`、`git rev-list --left-right --count "HEAD...@{upstream}"`，核对分支和未跟踪展示素材。锁定清单随末次提交保存，不写入自身摘要。
2. 本机记录在 `.runtime/stage27/`。已有恢复副本时执行 `.\.venv\Scripts\python.exe scripts/verify_candidate.py --data .runtime/stage27/checked/demo_2/backend/data`。若缓存缺失，先执行 `.\.venv\Scripts\python.exe backend/app/workbench.py`。正式清单与开发工作区有 70 个历史差异路径，不据此覆盖基线。
3. 需要展示研究结论时，打开 VK 推荐实验室的「研究导览」。首位共现可作后续实验对照，按需前移越过损失上限，默认策略保持不变。复用已验证的三份报告，无需重复训练。
4. 功能开发与本机收尾结束，暂不追加例行算法阶段。下一步优先在具备独立 Windows 环境且用户恢复 QA-001 后，验证锁定安装、启动与恢复。正式发布另行评审。异机、移动端和答辩仍暂缓。

## 第二十六阶段接管点

- 2026-12-24 已完成 DEV-082 至 DEV-085。先在 `demo_2` 执行 `git status -sb` 与 `git log -4 --oneline`。工作分支 `feature/stage26-vk-protection` 从 `a74ca0a` 接续，预设 `3761a0f`，实现与汇总 `db1aaea`，随后为验收交接提交。本轮用户指定本地提交并上传 [GitHub 功能分支](https://github.com/protector666/demo_2/tree/feature/stage26-vk-protection)，包含第二十五阶段历史。比对 `git rev-parse HEAD` 与 `git ls-remote --heads origin feature/stage26-vk-protection`。保留 main、原始数据、历史报告与 91 个未跟踪展示文件。下方旧阶段推送状态仅代表当时。
- 启动方式不变。先看[本轮验收](STAGE26.md)、[预设方案](protection-plan.json)与[匿名结果](protection-results.json)。VK-LSVD → 推荐实验室 → 收益保护。选择窗口和策略行，再核对兴趣触发及联合验收条件。原目录保护按实际丢失次数判断，新获命中不能抵扣。
- 新抽 2,400 人，1,987 人出榜，1,715 人评分。首位共现 20% 为基准，按需第九位相对基准新增目录净增 9 次，原目录净减 12 次，总净减 3 次。原目录毛损失 20 次，超过 4 次上限。三批 3.926 秒。四组均未达标，默认策略保持不变。更严格的事后诊断总净增 2 次，仍超限，不能据此改判。
- 本机证据在 `.runtime/stage26/`。先核对 `replay.log`、`prior-replay.log`、`independent.log`、`split.log`、`probe.log`、`accepted-offline.json` 和 `accepted-live.json`。下载 `final-report.json` 规范化摘要以 `54ee20e9f174422a` 开头。缺少本地逐人榜单可从原始周文件按[复算步骤](STAGE26.md#复算步骤)重建。
- 项目核心功能、推荐研究和本机验收已具备交付候选依据。下一轮尚未立项。建议先收尾，整理成果入口与复算索引，冻结候选范围，避免默认继续扩展算法。唯一未完成项是部分完成的 QA-001，须等用户恢复异机验证。开发版 `1.32.0-rc.1`，正式版 `1.31.0` 不变。移动端、答辩与正式发布继续暂缓。

## 第二十五阶段接管点

- 2026-12-24 已完成 DEV-078 至 DEV-081。先在 `demo_2` 执行 `git status -sb`、`git log -4 --oneline`。当前 `feature/stage25-vk-rerank` 从 `8a7ac9b` 接续，预设方案 `a4a603e`，实现与匿名报告 `0ccb07e`，随后为交接提交。本轮用户指定仅本地提交，未推送。远程仍保留上一阶段分支。请保留 91 个未跟踪展示文件。
- 启动方式不变。先看[本轮验收](STAGE25.md)、[方案](rerank-plan.json)和[结果](rerank-results.json)。VK-LSVD → 推荐实验室 → 个性化重排。先选主比较看三个窗口，再对照同源前移的命中得失。预算页可下载匿名报告。
- 新抽 2,400 人，1,963 人出榜，1,705 人评分。首位共现 20% 相对共现 20% 的全期 NDCG@10 增加 0.3465 个百分点，三批 3.422 秒，三个窗口差值区间均高于零。77 人下降，其中 54 人每窗命中集合相同。两组固定前移均增加 7 个新增目录命中，却净损失 17 和 22 个原目录命中。默认策略未改。
- 核对 `.runtime/stage25/` 的 `replay.log`、`independent2.log`、`decompose.log`、`accepted-offline.json` 和 `accepted-live.json`。下载 `final-report.json` 的规范化摘要以 `b5298253624272e3` 开头。缺少本地榜单时按[复算步骤](STAGE25.md#复算步骤)从周文件重建。
- 下一轮尚未立项。建议以首位共现 20% 为对照，先预设触发条件与可接受的原目录损失，再用新用户复核仅在有充分兴趣证据时前移到靠后位置的效果。首位 40% 仍属探索。当前开发版 `1.32.0-rc.1`，原 `1.31.0` 清单和构建保持不变。QA-001、移动端、答辩与正式发布暂缓。

## 第二十四阶段接管点

- 2026-12-24 已完成 DEV-074 至 DEV-077。先在 `demo_2` 核对 `git status -sb`、`git log -4 --oneline`。当前分支 `feature/stage24-vk-quota` 从 `dceaa4d` 接续，预设方案 `65cc583`，实现与结果 `49cdbd0`，随后为验收交接提交。按用户要求将含第十四至二十三阶段历史的当前分支同步到 [GitHub](https://github.com/protector666/demo_2/tree/feature/stage24-vk-quota)。比对 `git rev-parse HEAD` 与 `git ls-remote --heads origin feature/stage24-vk-quota`。保留 main、原发布版本和 `docs/showcase/PulseLens-截图与可编辑清单/` 下 91 个未跟踪文件。下方旧阶段的推送状态仅反映当时情况。
- 启动方式不变。先看[验收记录](STAGE24.md)、[方案](quota-plan.json)和[匿名报告](quota-results.json)。VK-LSVD → 推荐实验室 → 召回名额，先选热度＋作者与共现 20%，再看窗口、目标去向与分项成本。
- 新抽 2,400 人，1,942 人出榜，1,661 人评分。主比较前 200 召回率提高 3.1039 个百分点，NDCG@10 提高 0.2935 个百分点。新旧索引输出相同，三批从 9.210 降至 3.801 秒。主比较达到 6 秒预算与收益条件。净增 75 次命中来自原目录，两侧新增目标各命中 8 次。首两窗的 NDCG 区间含零，全期仍有 126 人下降。未切换默认策略。
- 先核对 `.runtime/stage24/` 下的 `replay.log`、`independent.log`、`overlap.log`、`accepted-offline.json`、`accepted-live.json`。最终下载 `updated-report.json` 规范化摘要以 `c4127efc07e48b81` 开头。恢复副本和逐人输出仅本地保留。缺少榜单时可从原件按[复算步骤](STAGE24.md#复算步骤)重建。
- 后续尚未立项。建议先锁定新留出用户及按窗退化标准，预设共现 20% 为对照，拆开首位共现和第 11–50 位重排的收益，跟踪新增目标净命中。开发版本 `1.32.0-rc.1`，保留 `1.31.0` 正式清单。QA-001、移动端、答辩和发布继续暂缓。

## 第二十三阶段接管点

- 2026-12-24 已完成 DEV-070 至 DEV-073。先在 `demo_2` 运行 `git status -sb` 与 `git log -4 --oneline`。当前分支 `feature/stage23-vk-retrieval` 从 `89f0870` 接续，预设方案 `f24c291`，实现和报告 `1fc0d13`，随后为交接提交。第十四至二十三阶段仅本地。保留 `docs/showcase/PulseLens-截图与可编辑清单/` 下 91 个未跟踪文件。
- 先看[验收记录](STAGE23.md)、[预设方案](retrieval-plan.json)和[匿名结果](retrieval-results.json)。启动方式不变。VK-LSVD → 推荐实验室 → 多路召回。原样本目录诊断按用户、视频、窗口计数，合并上轮三种子。新样本单独比较六种策略，先看新增目标去向，再切换八种配对。
- 原双侧未命中者的 5,828 个目录外目标中，扩大历史仅找回 1,125 个。新抽 2,400 人，1,927 人出榜，1,651 人评分。固定热度后仅扩目录未改变前 200。三路联合相对扩目录热度，前 200 召回率提高 3.3929 个百分点，NDCG@10 提高 0.5793 个百分点。三批 8.313 秒，基准覆盖率不足，未改默认模型。新增可达 1,590 个目标，三路联合最终命中其中 6 个。
- 先查 `.runtime/stage23/` 下的 `replay.log`、`independent.log`、`accepted-offline.json`、`accepted-live.json`。最终下载 `final-report.json` 的规范化摘要以 `a511127a6ec934f7` 开头。原始逐人结果在 `measured/`，保留本轮及前期文件。缺少旧榜单时按[复算步骤](STAGE23.md#复算步骤)由原件重建。
- 后续尚未立项。建议针对原目录内收益和新目标低转化，锁定达到覆盖门槛的对照，复核混合名额分配、共现索引成本与退化用户。旧窗口仅可作探索，独立验证另留用户。开发版 `1.32.0-rc.1`，原 `1.31.0` 正式清单与构建不变。QA-001、移动端、答辩、发布与推送暂缓。

## 第二十二阶段接管点

- 2026-12-23 已完成 DEV-066 至 DEV-069。在 `demo_2` 核对 `git status -sb` 和 `git log -4 --oneline`。当前分支 `feature/stage22-vk-budget` 从 `4b304b8` 接续，预设 `cf6c96e`，实现与匿名报告 `7acbdf7`，随后为交接提交。第十四至二十二阶段未推送。保留 `docs/showcase/PulseLens-截图与可编辑清单/` 下 91 个未跟踪文件。
- 查阅[验收记录](STAGE22.md)、[预设方案](budget-plan.json)及[报告](budget-results.json)。启动方式不变，VK-LSVD → 推荐实验室 → 未命中与预算。原样本切换目标次数和去重人数，新样本核对预算、得失和不同训练时点。两页用户不能合并。
- 上轮 1,307 人双侧未命中，36,558 次目标判断中目录外与召回失败合占 88.41%。全体评分者分配移除 596 次，救回 290 次。新抽 2,400 人，出榜 1,946 人，评分 1,669 人。按需仅首窗训练三批累计 4.57 秒，比约束热度全期 NDCG@10 低 0.0388 个百分点，95% 区间含零，未达最低收益要求。每窗重训两种方案均超 9 秒。
- 先核对 `.runtime/stage22/` 下的 `replay.log`、`independent.log`、`old-final.log`、`accepted-offline.json`、`accepted-live.json`。下载 `final-report.json` 的规范化摘要以 `e421071446cd8e04` 开头。保留两阶段 `measured/` 目录和旧报告。缺逐人榜单时，可用 VK 原件与配套副本按[复算步骤](STAGE22.md#复算步骤)重建。
- 后续尚未立项。建议先核对目标在更广历史样本中的可见性，再试作者或共现召回。只用截止周前已知信息，在新用户上同步评估可达率、召回率、出榜指标与计算预算。周次已查看。默认策略、正式 1.31.0 和开发版 1.32.0-rc.1 保持不变。QA-001、移动端、答辩、发布与推送暂缓。

## 第二十一阶段接管点

- 2026-12-23 已完成 DEV-062 至 DEV-065。从 `demo_2` 执行 `git status -sb` 和 `git log -5 --oneline`。分支 `feature/stage21-vk-fusion` 从 `16cd9a5` 接续。预设方案 `c93f6e2`，实现 `96932cf`，持平拆解 `b0cdd68`，随后为交接提交。第十四至二十一阶段未推送。保留原有 `docs/showcase/PulseLens-截图与可编辑清单/` 下 91 个未跟踪文件。
- 查阅[第二十一阶段验收](STAGE21.md)、[预设方案](fusion-plan.json)及[最终报告](fusion-results.json)。开发工作台启动方式不变。VK-LSVD → 推荐实验室 → 热度融合。切换历史分组和预测窗口，选择基准与对照，展开复核单窗分布。顶部固定全期主比较。
- 新抽 2,400 人，出榜 1,921 人，有效配对 1,648 人。同为三批累计 45 秒上限，约束融合用时 13.46 秒，约束热度 0.32 秒。全期 NDCG@10 差 +0.3577 个百分点，末窗区间含零。提高 169 人，下降 102 人，持平 1,377 人，其中 1,307 人两边均无命中。分组和双侧未命中仅作诊断。
- 优先核对 `.runtime/stage21/` 下的 `checked-replay.log`、`checked-independent.log`、`accepted-offline.json`、`accepted-live.json`。最终下载文件为 `releaseQA-report.json`，规范化摘要以 `006729776f5b8fa8` 开头。初版 `measured/report.json` 未含持平拆解。保留 `measured/` 的三份榜单和计时，`enriched/` 为追加诊断后的汇总。跨机器可用配套副本和 VK 原件按[复算步骤](STAGE21.md#复算步骤)重建。
- 下一阶段未立项。建议先重放双侧未命中者的历史候选、检索、融合与分配，再预设最小收益和更紧预算，验证低成本个性化。现有周次已查看。不能将新用户解释为独立未来时间。默认策略、正式 1.31.0 和开发版号 1.32.0-rc.1 未变。QA-001、移动端、答辩、发布与推送继续暂缓。

## 第二十阶段接管点

- 2026-12-23 已完成 DEV-058 至 DEV-061。在 `demo_2` 核对 `git status -sb` 和 `git log -4 --oneline`。分支 `feature/stage20-vk-cadence` 从 `bd882b4` 接续。方案 `ae4603e`，实现和匿名报告 `295dd25`，随后为交接提交。第十四至二十阶段均未推送。原有 `docs/showcase/PulseLens-截图与可编辑清单/` 下 91 个未跟踪文件保留。
- 先看[第二十阶段验收](STAGE20.md)、[预设方案](cadence-plan.json)与[匿名报告](cadence-results.json)。启动方式不变。VK-LSVD → 推荐实验室 → 重训间隔与挤出。切换周次和全期，检查预算与近期热度集中度，再到“新视频挤掉了什么？”按种子复核上轮的命中得失。两个入口分别使用本轮和上轮样本。
- 第 12 周起，五次出榜统一保留新视频第 4、9 位。新抽 2,600 人、出榜 2,153 人、全期按 1,952 人配对。每 4 周比每 2 周重训少用 22.57 秒，全期 NDCG@10 低 0.6630 个百分点。近期热度得分较高，但末窗推荐位的 97.10% 集中在十个视频上。集中度为事后诊断，未据此更换默认策略。
- 优先核对 `.runtime/stage20/final-replay.log`、`final-independent.log`、`accepted-offline.json`、`accepted-live.json`。最终下载报告摘要以 `de57f401c2c8bc71` 开头。初版 `verified-report.json` 尚无集中度明细，日常查阅以 `docs/cadence-results.json` 为准。保留 `.runtime/stage19/refresh/` 的两组榜单、`.runtime/stage20/measured/` 的五次出榜与计时、原件和所有历史报告。复算见[操作步骤](STAGE20.md#复算步骤)。
- 下一阶段尚未实施。建议先核对推荐集中度和命中来源，再用未参加前期研究的用户对比近期热度与个性化融合，预设覆盖和集中度约束，保留等预算对照。不可把已看的周次当成独立未来窗口。开发版 `1.32.0-rc.1`，原 `1.31.0` 正式清单与构建不变。异机安装、移动端、答辩、发布和推送继续暂缓。

## 第十九阶段接管点

- 2026-12-23 已完成 DEV-054 至 DEV-057。进入 `demo_2`，先运行 `git status -sb` 和 `git log -4 --oneline`。分支 `feature/stage19-vk-refresh` 从 `63a895a` 接续，预设方案 `f6a1f9e`，实现和报告 `ab9b185`，随后为本地交接提交。第十四至十九阶段均未推送。保留原有 `docs/showcase/PulseLens-截图与可编辑清单/` 下 91 个未跟踪文件。
- 先读[第十九阶段验收](STAGE19.md)、[预设方案](refresh-plan.json)及[匿名报告](refresh-results.json)。启动命令不变。VK-LSVD → 推荐实验室 → 动态更新对照。切换到“仅重训，限旧目录 → 重训并更新目录”，核对末窗可达率与得分差值区间，再按目标和用户分别查看未命中。
- 另抽 4,800 人，3,899 人统一出榜。第 17–20 和 21–24 周分别评价 3,079、3,085 人。目标包含目录外视频。末窗整套更新提高 0.1853 个百分点，整批中位数从 2.74 增至 21.54 秒。同模型放开目录的末窗差值区间含零。只更新目录还包含第 4、9 位补位规则，不能单独归因于目录。未换默认策略。
- 本机先查 `.runtime/stage19/` 的 `verified-replay.log`、`independent.log`、`accepted-live.json` 和 `accepted-offline.json`。报告规范化摘要以 `09c4a201f286a2f1` 开头。重放见[复算步骤](STAGE19.md#复算步骤)。保留 `refresh/lists-16.json`、`refresh/lists-20.json`、原始 VK 文件和历史凭证。
- 下一阶段尚未实施。建议先以本轮榜单拆解新视频命中与旧视频挤出，再排除已有工作台、第十八和十九阶段用户，锁定相同预测时点下的不同更新间隔，比较累计成本和收益。相同周次仅作新用户复核，暂无最优更新频率结论。
- 当前开发版 `1.32.0-rc.1`。保留原 `1.31.0` 清单和构建，异机安装、移动端、答辩、发布及推送继续暂缓。

## 第十八阶段接管点

- 2026-12-23 已完成 DEV-050 至 DEV-053。进入 `demo_2`，运行 `git status -sb` 与 `git log -4 --oneline`。本轮从 `229cbcf` 建立 `feature/stage18-weekly-drift`，先提交方案 `008dd95`，再提交实现、测试和匿名报告 `36a748f`，随后是交接文档。第十四至十八阶段只在本地。保留 `docs/showcase/PulseLens-截图与可编辑清单/` 下的 91 个未跟踪文件。
- 先读[第十八阶段验收](STAGE18.md)、[预设方案](weekly-plan.json)和[结果](weekly-results.json)。启动方式不变。清华 ShortVideo → 推荐实验室 → 稳定性复核 → 跨窗决策 → 为什么多数人得分持平。2,139 人同分，其中 2,137 人均未命中。第十七阶段收益下界没有满足研究门槛，原判定保留。
- VK-LSVD → 推荐实验室 → 同用户跨周复核。排除工作台原 1,000 名用户，另抽 8,000 人。2,657 人三窗均有目标。固定榜单后，末窗与首窗相比，BPR 相对热门的差值增加 0.360 个百分点，两种模型的绝对分数都下降。切换到训练期相关视频 2–9 个的组，末窗 495 人均未命中。两个来源分别解释，不合并成绩或更改默认模型。
- 先检查 `.runtime/stage18/` 的 `verified-replay.log`、`independent.log`、`sparse-replay.log`、`accepted-offline.json` 与 `accepted-live.json`。VK 报告规范化摘要以 `6fab0cfb4cc047f1` 开头。日常查阅无需重训。复算需要原始 VK 周文件、排除快照及清华旧榜单，详见[复算步骤](STAGE18.md#复算步骤)。保留第十六至十八阶段的隔离目录和所有原始实验。
- 下一阶段尚未实施。建议先在历史周内确定新的 VK 用户，排除工作台及本轮用户，预先锁定滚动更新和冻结方案。分别测量候选能覆盖的目标比例、相同候选上的排序差异、更新耗时。沿用已看过的周次时只能称新用户复核。若需确认清华原结论的跨月稳定性，再补同源、更晚、带可靠时间和稳定匿名 ID 的日志。
- 当前开发版 `1.32.0-rc.1`。保留 `1.31.0` 正式清单和构建。异机安装、移动端、答辩、发布与推送继续暂缓。

## 第十七阶段接管点

- 2026-12-23 已完成 DEV-046 至 DEV-049。进入 `demo_2`，运行 `git status -sb` 和 `git log -4 --oneline`。当前分支 `feature/stage17-window-validation` 从 `3be2580` 建立，先锁定规则 `0c5dba1`，实现与匿名报告 `14615b8`，随后是接管文档提交。第十四至十七阶段只在本地。保留 `docs/showcase/PulseLens-截图与可编辑清单/` 的 91 个未跟踪文件。
- 先读[第十七阶段验收](STAGE17.md)、[原方案](window-plan.json)与[匿名结果](window-results.json)。启动方式不变。清华 ShortVideo → 推荐实验室 → 稳定性复核 → 跨窗决策。点击「09-19 · 种子 2026」核对唯一负差值。临时试算不改写判定或下载报告。
- 4,500 个新用户 ID 分到三个互斥日期组，2,254 人符合评估条件。三窗等权 NDCG@10 提升 0.107 个百分点，95% 区间下界 +0.048，低于预设 +0.100。8/9 个组合改善，预算 9/9 达标。保留默认策略。门槛是离线研究假设。日期与人群同时变化，无法单独测量时间漂移。
- 本机先核对 `.runtime/stage17/verified-replay.log`、`independent.json`、`accepted-live.json`，报告摘要应以 `73b652e684dc0597` 开头。一般查阅无需训练。复算见[操作步骤](STAGE17.md#复算步骤)。保留第十六阶段整个抽样池、清华重建来源和五个历史快照。缺少对应文件时先检查备份及摘要。
- 未排定新的开发阶段。已用日志仅覆盖一周，按本轮排除口径剩余 234 个候选 ID。再次做独立验证前先核对新增时段、用户来源及反馈时间。不要把已查看的三个窗口用于调参后再称作新证据。开发版仍为 `1.32.0-rc.1`，原 `1.31.0` 正式清单和构建保留。异机安装、移动端、答辩、发布和推送暂缓。

## 第十六阶段接管点

- 2026-12-23 已在本机完成 DEV-042 至 DEV-045。进入 `demo_2` 后先运行 `git status -sb` 和 `git log -4 --oneline`。分支 `feature/stage16-model-reliability` 从 `0d2d54d` 建立，评分前锁定方案 `eb26a5f`，实现和实测汇总 `50dde15`，其后一笔为接管文档。保留原有未跟踪的 `docs/showcase/PulseLens-截图与可编辑清单/`。第十四至十六阶段只在本地，未推送。
- 先读[第十六阶段验收](STAGE16.md)、[方案](reliability-plan.json)和[匿名汇总](reliability-results.json)。启动入口不变。清华 ShortVideo → 推荐实验室 → 稳定性复核。主比较为多行为 BPR 减热门的留出 NDCG@10。三个种子都为正，但 487 人配对区间跨零，不支持换模。历史结果和同机耗时均单列。
- 本机检查 `.runtime/stage16/verified-replay.log`、`independent.json` 和 `accepted-live.json`。下载重放摘要应以 `fa665804fc5b7e3e` 开头。常规查看无需重训。需要复算时按[操作步骤](STAGE16.md#复算步骤)使用隔离副本和配套快照。缺少重建来源、旧凭证或独立样本时，先核对备份与摘要，勿将另一份样本冒充本轮留出。
- 当前没有已立项的新阶段。若继续研究，先明确最小有意义收益、计算预算和可用的新时间窗口或用户池。本次留出已查看，后续用于调参时须另设独立验证。开发版 `1.32.0-rc.1` 与正式版 `1.31.0` 保持分开。异机安装、移动端、答辩、正式发布和远程推送均暂缓。

## 第十五阶段接管点

- 2026-12-22 从 `feature/stage14-analysis-integrity` 的 `2802065` 建立 `feature/stage15-model-decisions`。实现与测试在 `dd43c96`，验收和接管说明另作一笔文档提交。先在 `demo_2` 运行 `git status -sb`、`git log -3 --oneline`，核对本分支、文档提交与未跟踪的 `docs/showcase/PulseLens-截图与可编辑清单/`。不要把展示目录带入提交。
- [第十五阶段](STAGE15.md)已完成。工作台启动方式不变。清华 ShortVideo → 推荐实验室 → 策略选择。种子 42 默认对照热门与 BPR 观看基线，切换至 7、2026 时用各自的观看基线。先核对版本与协议，再看 95% 区间、收益与失败，或点模型名看凭证。VK 与快手保留各自入口。
- 本机核对 `.runtime/stage15/verified-replay.log` 与 `verified-independent.json`。其他工作区没有这些文件时，在有配套 SQLite 与快照的开发副本重新导出矩阵，运行[只读复算](STAGE15.md#导出与复算)。不需要重训或重新导入。代码版本仍为 `1.32.0-rc.1`，正式 1.31.0 清单和原构建均保留。
- 第十四、十五阶段均未推送。尚无已排期的下一阶段任务。建议先确定独立验证窗口、固定策略和同机计时范围，再讨论是否追加实验。用户暂缓异机安装、移动端和答辩，未授权发布、推送或替换默认模型。

## 同步与本地清理

GitHub 功能分支已同步至第十三阶段。第十四阶段的本地保留项和清理边界见[本机记录](STAGE14.md#同步与清理)。早期验收报告中的测试库、安装副本和候选目录是当次环境，部分已经清理。核对历史结果时查阅对应清单和验收 JSON。需要复跑时从对应提交重建隔离目录。

## 开始和结束一次开发

1. 在 PowerShell 进入 `demo_2`。运行 `git rev-parse --show-toplevel` 核对仓库位置，`git status -sb` 查看分支和修改，`git log -1 --oneline` 查看最近一次存档。
2. 在任务板写明本次目标、影响的页面或数据源和验收条件。首次提交后，给一个独立任务建一个分支，例如 `git switch -c fix/report-download`。前端、数据与研究任务可在不同对话进行，写入同一份文件时由一个任务负责。
3. 日常启动用 `.\start.cmd -NoBrowser`，在本机 8000 端口打开工作台。依赖准备和 API 开发见 [README](../README.md)。验收命令示例为 `.\check.cmd --offline --output .runtime/my-task-01-offline.json`，每次选新的文件名。在线验收使用同一命令去掉 `--offline`，输出另存。当前候选版差异见[候选验收](ROADMAP.md#候选验收)。
4. 下班或换对话前，记录任务号、分支、实际改动、测试结果和遗留问题。有提交时写上提交号。下一次只需说「执行下一阶段任务」。

## 查看本地存档

- 首次存档包含后端、前端、研究与验证脚本、依赖清单、启动脚本、说明文档和选定的展示素材。`git ls-files` 可查看已跟踪文件。以后提交前用 `git ls-files --others --exclude-standard` 查看新增候选，用 `git diff --cached --stat` 复核暂存内容。
- `.gitignore` 本身也列在 1.31.0 发布清单中。其已有规则排除运行目录、数据库目录、虚拟环境、依赖和构建产物。[补充忽略规则](git-local-excludes.txt)在本仓库的 `.git/info/exclude` 生效，另行排除本机配置、私钥、数据库副本、成片与图册包。`.gitattributes` 保留原始换行字节，避免 Windows 检出文件时改变发布哈希。
- **在新克隆或重新初始化的仓库中**，首次查看候选文件前，在仓库根目录运行下面的 PowerShell 命令一次。它保留已有的本地排除规则。`git check-ignore -v -- .env.local` 可核对规则来源。下次评审发布清单时可将通用规则并入 `.gitignore`。

```powershell
$excludeFile = git rev-parse --git-path info/exclude
Add-Content -LiteralPath $excludeFile -Value (Get-Content -Encoding utf8 docs/git-local-excludes.txt) -Encoding utf8
```

- 本仓库已设置所有者指定的 Git 署名 protector 和邮箱。用 GitHub Desktop 查看历史时，在「File → Add Local Repository」选择已有的 `demo_2`，然后在 History 中打开「保存 PulseLens 1.31.0 接管快照与项目管理规范」。对外发布另行确认。

## 配套备份与恢复

以下用于标准 SQLite 目录。先停工作台、导入、训练和生成报表的进程。指定一个不存在的备份路径。备份包含行为数据与研究资料，应保存在受控位置。示例使用本机演练目录，正式备份另存异盘，清单摘要单独保存。

```powershell
$python = '.\.venv\Scripts\python.exe'
$tool = 'scripts/workspace_backup.py'
$bundle = '.runtime/backup-example-01'
$receipt = & $python $tool create --data backend/data --output $bundle --category-file ../数据集/Gemini_job/categories_cn_en.csv
if ($LASTEXITCODE) { throw "备份失败" }
$digest = ($receipt | ConvertFrom-Json).sha256
$digest
& $python $tool verify --bundle $bundle --sha256 $digest
if ($LASTEXITCODE) { throw "备份校验失败" }
& $python $tool restore --bundle $bundle --sha256 $digest --output .runtime/recovery-example-01/backend/data
if ($LASTEXITCODE) { throw "恢复失败" }
```

- 以后恢复时，`$digest` 使用当时单独保存的值。目标必须是全新路径。将 `--output` 指向新项目副本下尚不存在的 `backend/data`。新副本先准备依赖，恢复后用该副本的 Python 运行[迁移预检](DEVELOPMENT.md)，再启动并验证三源。示例的 `.runtime/recovery-example-01` 仅供演练，默认启动器不会自动使用它。若有问题，停止副本并回到原工作目录。不要将文件覆盖到正在使用的目录。
- 工具使用 SQLite 在线备份接口读取本地文件，采集 `versions`、`experiments`、`studies`、`report-receipts`（含分析报告）、`analysis`、`content-benchmarks`、`kuairand-benchmarks` 和 `kuairand-controls`。可选的 `--category-file` 加入与审计记录一致的清华分类字典。字典已在数据目录时自动包含。没有字典时可省略该参数，根分类功能将受限。恢复后优先使用原工作区字典，缺失时才读取有相同摘要的恢复字典。
- 工具核对文件清单、SQLite 完整性、活动样本行数和数据库引用。清单还保存库外文件的原始修改时间，恢复时逐一还原。使用能保留这些时间精度的目标文件系统。Windows 新目录继承目标父目录权限，备份前核对父目录的访问范围。旧版本 9 条无回执记录按原表摘要识别。未保存模型的实验单独计数。无数据库索引的独立分析报告只能验证已采集的文件。采集之前已被移走的报告无法从数据库找回。
- 若要运行完整的 Gemini 来源验收，还需从原件单独复制 `interaction_filtered.csv`、`categories_cn_en.csv` 和 `字段描述.xlsx` 到新项目同级的 `数据集/Gemini_job/`，保留修改时间并对照 [Gemini 审计记录](gemini-source-catalog.json)核验文件大小和摘要。仅带回分类字典可以使用根分类分析，不能据此确认三份外部原件仍在。
- 不包含其他原始数据集、浏览器偏好、本机凭据、下载文件或自定义外置目录。使用外置根目录时，先在独立位置按标准布局汇集同一时点的文件。MySQL 另按[专用备份与恢复流程](mysql-guide.md)处理数据库，并同步保存库外产物。核验和适用范围见[第十三阶段](STAGE13.md)。

## 从备份恢复

1. 打开工作区下的 `本地备份/PulseLens-接管-20261125/`。其中 `demo_2/` 和 `数据集/` 与工作目录保持相同相对位置，`SHA256SUMS.txt` 逐项记录副本文件摘要。恢复时先复制到新的空目录。保留原备份供回查。
2. 在该副本的顶层运行以下 PowerShell 核对所有成员。任一缺失或不一致都会报出相对路径。

```powershell
foreach ($line in Get-Content -Encoding utf8 -LiteralPath 'SHA256SUMS.txt') {
    $hash, $relative = $line -split '  ', 2
    if (!(Test-Path -LiteralPath $relative -PathType Leaf) -or
        (Get-FileHash -Algorithm SHA256 -LiteralPath $relative).Hash -ne $hash) {
        throw "备份校验失败：$relative"
    }
}
```

3. 从恢复出来的 `demo_2` 按 README 准备 Python 和 Node 依赖。`setup.cmd` 会重建前端，复核原发布时请将备份的 `frontend/dist/` 复制回工作副本。核对[离线验收](PROJECT_STATUS.md)并启动 SQLite 工作台，查看三个数据源的行数、快手冻结实验和报告下载。备份按源码快照保存，Git 提交历史从首次提交开始。
4. MySQL 使用独立实例和凭据，按[项目 MySQL 指南](mysql-guide.md)生成逻辑备份及外部 SHA 收据，并在空目标库演练恢复。另存私有配置时使用个人控制的安全位置。将备份转存异盘后，在任务板登记日期和校验结果。
