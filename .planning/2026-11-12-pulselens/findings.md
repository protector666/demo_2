# Findings
- Phase18 independent recount:94386events/95335memberships/contribution94386;36confirmed level1 roots+unknown=37buckets.118events carry nonroot selfreferencing IDs215(93),541(23),1879(2), dictionary levels2/2/3; retain partial unknown weight59 and do not rewrite history. This was not contradicted by old expanded-row hierarchy matching: root semantic level is a separate check. Both databases matched exactFraction recount for full/date/primary-category/empty and both export formats. AllSQLite/MySQL7table digests and93immutablefiles unchanged after UI/downloads. BrowseractualCSV54034B SHA c4b7331263aa613fa9dea09859a63476a203bed544dc56f34fa8e6a0525b8abd;XLSX17218B content andmetadata matched, ZIP timestamp bytes may differ by export. DownloadMedia took363s despite20s options; do not repeat blocking downloads. Mobile axis label overlap fixed with compact k+hideOverlap and table own460px scroll area.
- Phase18: current analytics groups only the primary category. Full root_ids/category_paths and known_fields are stored. Add a separate root-level analysis endpoint/component so the default overview and frozen research remain intact. Existing shared filters select primary category; the new UI/export must explicitly name that selection scope.
- 参考对话支持双数据集、指标追溯、时长偏差和实验复现，已保存docs/reference-conversation.md。
- 本地CSV834754018字节，约4084374物理数据行；前100000行只有16001唯一交互，152用户，13416视频。
- 同次观看多标签/分类展开，必须先去重。watch_time>duration可能重播，不直接删除。
- click未定义，不等于watch_time>3，默认CTR不可用。
- VK-LSVD只有链接，无本地日志；不会自动下载全量或伪造统计。
- Python3.14和Node24，项目内.venv已安装后端依赖，高级算法需可选环境。
- 一手来源与详细数据语义见docs/data-research.md。

## 2026-11-13 恢复阶段发现
- 独立物理行探测：前200000物理行有199941行严格CSV解析为28列；59行严格解析失败；首批失败行均恰好28个字面字段且只有1个双引号。支持标题未闭合引号造成跨日志吞入的判断。
- 保守策略：严格28列+字段验证优先；仅唯一可验证的固定字段/标题边界才恢复，保留字面引号并canonical转义，含歧义者隔离。恢复结果仍标记reconstructed_pending_validation，不宣称上游已认证。
- 完整原件SHA256 eb0ff7e8c3cf3991dc6337aa7a4bef7d92ecb7fea0afa44fb1a8435708abf674；不写原始文件。
- 实际恢复4083546行、隔离828、暂定649093键；原小时733657行与epoch小时不同，不能只因差异删除，保留原值并标记。
- 当前seed42完整用户cohort为94386事件/1000用户/53809视频；点赞1623、关注403、收藏418、显式负反馈23。来源仍待上游核验，CTR禁用。
- 最终快照v2-94db86a7e0a9738b389eb196；原件、恢复CSV、恢复清单、隔离文件和事件CSV均有哈希绑定，旧实验保持历史版本。
- 48后端+6研究测试和独立来源/指标/浏览器/启动验证通过。MilestoneB统一评估是后续工作；Parquet/DuckDB、MySQL实际服务、深度模型本轮未完成。
- Phase8后续已完成B的3个本地模型范围：全部暖用户多目标评估；测试正例9302=非暖284+冷目录6102+训练已见14+重复0+目标2902，排除顺序互斥。
- 当前PopularRecall.4942%、KNN.0410%、BPR42.5283%、7.2919%、2026.6295%，种子均报告；BPR主种子配对区间跨0，收益不稳定。旧协议和未适配RecBole不得混排。
- 新任务固定不可变版本，单实例每DB、单训练线程、cap3未完成；重启中断失败，不声称断点训练。模型文件npz无pickle，复现包绑定训练/评估源码和环境。
- Phase9四臂固定488用户/2902目标/40624候选，原raw训练49768事件/49757对，duration23306/23304、multi49807/49795、combined23497/23494。
- 时长和结合均保留4个0正例+12个1正例测试用户，不能按新标签重定义资格；移除正例仍留训练已见/负候选排除，不转成负例。
- 新study严格区分training seeds42/7/2026与bootstrap1729；root初稿覆盖bug已通过新不可变汇总清单修正，模型未改。
- 1.3结果未显示一致收益，后续需匹配正例量或固定更新步数控制，不能把不同梯度量的变化归因为时长信息或因果去偏。
- 1.4匹配964用户正例对数后，duration目标Recall均值0.5056% vs等量随机0.5630%，combined0.5182% vs0.5873%；NDCG目标0.2601%/0.2819%，控制0.3920%/0.3791%。全部12逐种子指标差值CI仍跨0。没有稳定时长信息筛选收益，不把均值高低作为显著优势。
- 匹配的是训练正例去重对23304/23494，明确反馈1173/1676对强制保留；事件数可不同。结合组2026对照由验证选10轮/234940更新，目标30轮/704820更新；三种子控制标签与优化共同变化，不能独立估计掩码方差或声称等更新因果效应。
- 正式1.4清单42c575f51dc34c559f9257babea29e08 SHA73d05ca8fa49065373a1f028ca5d38b7f3dd90cc364ac2a4d707d633e6efedf9，默认库25实验2研究；QA初始汇总4d4cf45c0e9f4e07b466e98ca532f959仅QA保留。六模型不重训，原19记录/父研究保持；下一阶段类别/作者多样性重排需验证集选参并报告权衡，来源仍待上游核验。
- 1.5已完成重排。训练元数据40624项目全部根/作者已知无冲突，39根类别；metadataSHA8dee486b1e29c1df7d6c94133dab50ea84482b9bac9f2b730d894d3898efa7ae。验证514/测试488用户并集647，3seed全目录Top100独立核对1941次。λ42=.2、7/2026=.5，只测选中配置；类别ILD均值.905957802→.990566181、作者唯一.995286885→1。作者基线接近上限，不能把微小作者变化夸大。
- 1.5测试Recall均值.0048324516→.0054096133、NDCG.0043607917→.0045097071，seed42/2026NDCG降、7升；全部6准确性CI跨0，无稳定收益结论。95%NDCG门槛仅验证规则，未知相似度0是约定，固定分母多样性目标不直接奖励未知。
- 正式f8cf213fb0b9480dabaf6fa2c343c79e SHA866b0023b779ff8999aedcfab26c32f45ae6bb2a0245ae0f32467566b9d217ef，default25原实验/3研究，旧2研究不改，zero新训练；173测试+4变异+完整独立检查通过。源码与配方计算前冻结；只读核验器优化后完整检查不降级。历史1.4proof保留并另证历史兼容。Next=用户活跃度/时长等分组稳健性及论文实验报告。
- 1.6分组已完成。活跃度分位[1,11,32.5,85.25,936]，用户55/107/141/185；目标数1/2-5/6+用户103/206/179；训练目录时长中位数分位[2.702,17,57.2135,140.87025,1734.92]，时长用户223/276/316/358重复、目标564/665/762/911互斥共2902，未知0。分组metadataSHAb2c4b12...。
- 1.6全部66非空分组逐种子准确性区间包含0；16常数差值指标例/6未观察命中指标例需单独警示，即使n>=30也不证明零总体效应。时长子集维持完整Top10与K，分母/IDCG按子集重新计算；三种子不当三倍独立用户。未知空组6指标行null，不伪造零；目标数是事后诊断，未多重校正，不声称公平/因果/线上收益。
- 正式f7da01c37cdf482ab5475233b2a55ad0 SHAeb314c4c33ff5a66ec2fce24a619a11774811ac81efd0f618ee6ca2cfe62096f，recipee91efa8d7180aa592e5d2c2b45fb2fcdbbbb5f479990c4e29fd3933025f671dc；父f8cf...保持，25原实验/4研究。208测试+4变异+全部7911明细与报告/CSV核对通过，无新训练/推理；源码冻结前完成修正，报告复制docs/thesis-experiment-report.html/md字节与不可变原件一致。Next=验收与论文/答辩交付。

- 2026-11-15 Phase13真实验收发现Windows跨账号可读性缺陷：mkdtemp的私有DACL随rename进入正式目录，Sandbox发布账号可读而日常mx\26766被拒绝；单纯重启无效。父目录既有Authenticated Users/Users策略正常，普通mkdir继承可用。新增共享artifact_paths仅修复4处发布路径，数学与原产物SHA未改。
- 已登记26目录中23受影响、83文件共79文件复制替换，原目录保留.runtime/permissions-backup-*；Set-Acl因SeSecurityPrivilege不可用，采用内容哈希验证的普通继承目录逐项替换，无需添加权限主体或修改owner。最终包含隐藏项的全成员审计、日常账号83文件与4新发布样例均通过。修复脚本拒绝reparse/越界/子目录并保留逐目录回退，不是整批事务。
- 只读GET也可能有副作用：versions保存当前快照、通用reports/export追加记录。最终验收器避开两者，CSV/Excel另在隔离fixture核对。固定发布清单不自动刷新；最初草稿正确拒绝修改过的4个保存实现，修复评审后才冻结310文件最终版。
- 1.6.1正式17在线检查/38HTTP请求与3离线检查通过，7表逻辑哈希从首次失败到结束一致，25实验4研究9导出0任务。119后端通过1POSIX跳过，13工具+7PowerShell通过；研究54/前端53沿用历史验证未重跑。清单SHA888ca828e566c3d4b2c8989ded421ede6f9c25db27db02dda8434d5da541ebf0。

- Phase14 MySQL实机已完成：现有MySQL84/3306不变，借官方8.4.11二进制在项目创建loopback3337独立实例。主机mx26766私有凭据、限3库账号、CA验证TLS（hostname核验关闭）、UUID/datadir/父子进程身份核对。原中文数据路径启动InnoDB失败，已授权ASCII junction成功，数据仍在demo2/.runtime/mysql-local；不宣称ACP936本身为根因。
- 真实兼容缺陷1：SQLAlchemy Float在MySQL默认FLOAT，binary32模拟93,653事件时间改变、最大64秒，54883时间点降4267。9列改MySQL DOUBLE变体且真实结构门禁拒旧FLOAT；SQLiteDDL不变，755,113数值单元IEEE64精确一致，协议690...保持。
- 真实兼容缺陷2：MySQL8.4.11原生JSON文本数字parser导致20模型行少量float1ULP，首次完整迁移严格hash失败且rollback。JSON_OBJECT/ARRAY+SQL DOUBLE叶子31问题案例、全部25模型记录精确，仍是nativeJSON numeric；新hook覆盖应用直接列映射/batchinsert/单行update，未支持命名JSON bind/inline-multi形态failclosed。所有旧研究、模型、CSV不改字节。
- 7表逻辑backup保留JSON SQLNULL/JSONnull、bool、float64、Unicode/PK排序，来源RO一致事务，外部archiveSHA+内层member/schema/typehash校验先于target写；空目标+InnoDB/utf8mb4/DOUBLE/nativeJSON门禁，DML一事务；实际第二behaviorbatch注入后7表全零，DDL不假称原子回滚。MySQL备份/恢复/真实重启两个副本全摘要一致，SQLitesource7表始终相同。日常check-mysql严格6表对照+本身7表前后不变，reporthistory允许独立+2。
- 最终169backend pass1平台skip、33script pass、17start+12stop隔离pass；12MySQL API项、通用CSV/XLSX、source-boundHTMLZIP、用户backup/非空restore拒绝/profile换port和DB拒绝均实测。新baseline343files295144545bytes SHA40126f5902a51e6f18cf5212b783c60060cf5baa1b04d971290cad09a74063f1，generic17live+3offline通过。源数学与前端不改不重跑；无生产训练/排名/新研究。1.7.0 SQLite8000与MySQL8011同时运行。

- Phase15 VK源全部29SHA匹配固定官方版本；metadata19627601视频/10000000用户主键唯一，4044900交互join完整，duration5..180无零/缺失，timespent1..255，255全源3454行。全源唯一user-item对4044900（此子样本无重复），仍逐行保留而不依赖这一偶然性质。
- 用户池仅train分片，SHA256(seed:user_id)选1000用户再保留27周全部可用记录；43158=39558+1867+1733，超预算整体拒绝。官方只有周次，无精确时间、类别、真实评论或关注；打开评论区/作者点击保留context，缺失反馈known=false不当负例。source_row_ids用JSON定位对象避免schema迁移；VK路径绝不进入会合并字典的旧event_schema.merge。
- 固定官方文件字节核验与平台业务真值/曝光完整性分开；upstream_verified仍false。255边界42及超过视频时长7807不裁剪、不武断全称重播。原ShortVideo研究只归其原快照；VK现有精确时间研究入口不可用，下一阶段固定官方split候选目录/过滤/相关标签/暖冷用户协议再跑独立基线。
- SQLite与MySQL单独导入会因MySQL自增计数历史不同导致行为ID不一致；本轮增量同步显式复制已发布SQLite主键并检查冲突，事务内全量6表typed摘要验证，保留reports独立历史。实际原source和target非VK精确保持，未修改另一恢复库或系统MySQL。
- 当前1.8固定清单359文件，评估数学/20模型/4研究产物保持。最终UI长文件名+SHA移动为上下布局，29项390px测量无重叠，noBOM UTF8中文运行记录在WinPS5显式Encoding UTF8后身份核验正确。详见task_plan Phase15和docs/vk-release-verification.json。
Phase16 findings: old Recommender ItemKNN reverses and truncates recent50 history; unsafe to reuse with NULL-time VK. New order-invariant binary-support cosine ranker uses all distinct train positives, sorted summation, neighbors20/50/100 validation-only. Officialsplit protocol keepsNULL time, fulltraincatalog15685, frozenalltrainseen forvalid/test, warm>=2. Positive holdout exclusion is mutually exclusive;test1318=20nonwarm+632colditem+0seen+0duplicate+666eligible,288users. No platform-general inference from selected catalog/warm users. Two pairedCIs include0 despite higher ItemKNN point estimate. Typed study list must expose registered manifestSHA for release acceptance, not only score summary; first candidate rejection caught this, rootfixedAPIandtest before correctedfinalinventory. Independent sorted-list reconstruction verified1788fullrankings/sourcecoords/bootstrap with1.74e-18numericerror. No exacttimestamps, crosssourceIDs or copiedShortVideo scores. Guide documents evidenceZIP excludes sourceCSV;preserve SHA-bound immutableCSV separately. Current1.9 live18/offline3/MySQL13 checks passed; rootselfreview without delegation.

## Phase17 inventory 2026-11-16
- Gemini_job contains interaction_filtered.csv (already ShortVideo), categories_cn_en.csv, 字段描述.xlsx, and VK-LSVD; no third independent log found. 数据集2网址.txt points to the same VK repository.
- Taxonomy:826 rows,820 distinct IDs; six IDs have conflicting English translations but consistent Chinese names/hierarchy. Original files remain unchanged.
- Raw header28 columns includes undocumented click; workbook28 descriptions includes effective_view absent from raw header. Existing derived watch>3 rule must be distinguished from source columns; click semantics/CTR remain unverified.
- Recovery manifest counts4,083,546 retained expanded rows,828 quarantined. Full recovery is not equal to94,386 active cohort events.
- Read mistakes corrected: plan resides under demo_2/.planning (parent does not have it); docs roadmap is next-stage-roadmap.md; SQL table is not dataset. Read-only API used for dataset metadata.

Phase17 outcome: structural taxonomy coverage is100% of retained expanded rows only, not platform/exposure coverage. Duplicate IDs differ only in English names. All5source hashes verified independently; currentcohort provenance binds raw+recovered+recoverymanifest. Runtime checks explicitly metadata_only; no livehash/authenticity claim. Directattachment endpoint and observed anchor downloadMedia provide reviewable browser export without blocking download events. Existing source7tables and93 immutable files preserved.


Phase18 final finding: stored root_ids can contain selfreferencing nonroot IDs215/541/1879 despite all expanded rows matching dictionary structure. Root-only aggregation must validate dictionary level, preserve partial unknown mass and name primary-category filter scope. Online94,386events =>95,335memberships and94,386fractionalcontribution;unknown118events/59weight,fullyunknown0. Newanalysis andexports are readonly/versionbound;allhistoricalmath,artifacts andbothDB7tables preserved.1.11 accepted;next=boundedParquet full-source analysis,do not refit legacy models for UI QA.

Phase19 design: installedPyArrow26.0.1 matches official26docs;DuckDB/Polars absent,FirecrawlCLI absent -> officialwebfallback. RecoveredCSV includes source_line/byteoffset/length/rawSHA and35columns. Keep expanded strings lossless, disk-sort raw rows by normalizedeventkey+sourceorder, feed complete groups into existingnormalize preserving historicalNA semantics. Avoid per-row pandas merging across4M rows. E:240GBfree. Private online DBs remain unchanged;1.11 inventory/tablecheckpoint saved.

Phase19 fullbuild complete: pq1-8ebbb4d99aca5eff7ffef7c0 manifest2fe2429b9ca8477de224ff59079bfc8cea6e61fbbf85746f725eeb05054a4e70;4,083,546expanded ->649,090accepted events+3,434,430duplicate contributions+26rejected expanded from3feedback-conflict keys. Original828quarantine bytes retained.8datepartitions,23members331070255B,peakbatch11643,peakgroup1872. Private sortingSQLitedeleted. Browser fullquery7054users139094videos,likes12571,rootmemberships654787/contribution649090/unknownrelations709. Data page globalfilters are disabled by design; newpanel now has localdate/category/threshold controls and invalidatesstalequery results. No globalfilter semantics changed.


Phase19 final：完整来源仍是“保守恢复保留来源”，不是完整平台曝光；649093暂定键中3个反馈冲突键涉及26行，应与原828结构隔离区分。磁盘外部排序后把完整事件交给旧normalize，既保留分块边界分类又避免逐行pandas成对合并开销；保持pd.read_csv缺失值语义才使94386cohort所有字段精确一致。实际batch11643而目标10000是保持完整事件的合理扩张，必须记录峰值和单事件上限。全量7054用户139094视频、根覆盖654787/贡献649090/未确认根关系709。状态页metadata-only与查询selected-file SHA验证分开说明。1.12全部验收通过，在线样本/旧研究分母保持。

Phase20 actualfitcomplete: ct1-fde16dc20c0b1e5c0dabc545;40,624catalog/12,000features/itemNNZ997147/profileNNZ753530/68zeroitemvectors/12zerotrainprofiles.12members34,309,568B. Warmtest488users2902targets retains690793...protocol;contentRecall.0037140164/NDCG.0034018104 vsdistinct-userPopularity.0049419399/.0034064806, both pairedCIs cross0. Newlow-historyfingerprint7166aa7258013ac17d3fbbe4a4faeed4510e0b66cf98afedbd73dcebc088ba8b has518users3033targets;16newusers89targets,3zeropositive5targets,11onepositive37targets,488warm2902targets.19zero-profileusers fallbackpopularity. Allfrozenmathsourcesunchanged duringactualfit. UI/API being wired readonly; no SQL registrations/queue runs. Independent verifier must rebuild training metadata/vocabulary/DF/IDF andvalidateallnumericvectors (1e-12), then reconstructfullcatalogrankings from verifiedcanonicalmodelweights andcheckallrows/CI. Do not refit production model for QA.

Phase20 COMPLETE（2026-11-17）：1.13.0训练期字符TF-IDF内容基线及独立低历史诊断已交付。内容版本ct1-fde16dc20c0b1e5c0dabc545，manifest SHA256 1cf154169c1ed9cfd37be0080c3a77a4851c5e478244b5656b280b1613519816；单次拟合40624候选/12000特征，12成员34309568B。原暖协议488用户/2902目标、低历史518用户/3033目标；准确性差值区间均跨零，无稳定优势；低历史30用户当前零命中，小样本/[0,0]不能说明总体无差异，冷视频仍排除。独立40624文档/12000特征/964画像数值最大误差1.11e−16，并从已独立验证的规范权重严格检查698用户完整目录排名和4122评价行、总体/分组区间。260后端通过1平台跳过/72前端/43脚本/构建/17启动12停止；真实隔离相关掩码变异被捕获。桌面1280与手机390、协议/明细/VK隔离/两库/报告/ZIP接口SHA/无控制台错误通过，视口恢复。481文件698630349B清单 a456472e6e15ca713c7bed4ecf755b2ba3dd2bb30516c05eb61c713fb956db35，19在线/3离线/13MySQL只读验收通过，1.12清单保留。两库七表、旧93模型/研究/版本及24Parquet文件不变；没有旧模型重训、在线全量导入或SQL实验/研究新增。旧8011记录PID被WPS复用，原归属门禁正常拒绝；只归档过期JSON后由原启动器启动，没有终止WPS或动3306。最终证明 docs/content-release-verification.json SHA256 87e0ddccf9457503d6335f99917608bf21b188157a12b790a526358de874a753。8000/8011均1.13.0。内容产物需在七表备份之外单独备份；原handoff历史文档保持，新入口README与docs/content-guide.md。

Phase21 research: primary references Linear2026 interface refresh/Insights, Grafana dashboard practices and IBM Carbon visualization. Three layouts frozen in docs/ui-design-options.md. Firecrawl absent; built-in web search used. Snapshot captured readonly from8000:94386events/1000users/7dailyrows,73.9495%effective/33.3895%completion, current content study warm488/low518. First preview renders and chart/page/protocol/summary interactions pass. Tool caveats: full-page CUA screenshot unsupported; regular screenshots work but must capture after a fresh state call because images can lag state. Computer skill path initial lookup was wrong; corrected to bundled skill. Production sources unchanged.

Phase21 COMPLETE（2026-11-17）：用户要求先做多个UI预览由其选定。已检索Linear2026/Insights、Grafana实践、IBM Carbon第一方页面，设计说明docs/ui-design-options.md。交互预览位于线程可视化目录pulselens-ui-directions.html（3方案：清透工作台/深色研究台/蓝白叙事），共享真实7天94386事件、1000用户和原内容研究暖488/低历史518数据；提供概览/实验室、趋势指标、协议、摘要和方案切换。1100桌面、390/320手机实际浏览器无横向页面溢出，表格容器内滚动、无控制台错误；4张效果图保存docs/ui-*-desktop.jpg与ui-story-mobile.jpg，视口恢复、临时tab与8774服务已关闭。Node语法/数据检查、原481文件全哈希与3项离线验收通过；1.13清单和生产源/dist均未变。docs/ui-preview-verification.json记录验证。额外renderer --check因GBK/参数组合/python3缺失无法使用，已以Node语法检查和浏览器实测替代，未计作通过。等待用户选方案或组合后再开始正式UI改造；不自动替用户选主题。

Phase22 desktop1280: compact196pxnav,6KPIband and2column content results/methods render without overflow; warm488/2902 remains. Actual screenshot exposed old .app.dark --purple specificity and hardcoded #9aa5b7 KPI footnotes. Fixed dark token alias explicitly and footnote muted contrast before final build. Original production UI still has source disclaimer and all frozen evidence.

Phase22 browser review: all7light page headings/panels show, no overflow. Visible leaf text sizes12pxminimum after using supported DOM reads. Initial read-only audit used unsupported global parseFloat; replaced with size strings. User-profile action raced async page load; inspect fresh state and wait for actual page heading before next action rather than retrying blindly. Dark-token and KPI contrast fixes verified.

Phase22 COMPLETE（2026-11-17）：用户选定“结合清透工作台和深色研究台的优点”，已应用至1.14.0正式七页。196px文字导航、浅青绿/深冷蓝双主题、连续指标和紧凑反馈带、正文14/表格13/辅助至少12px、图表显式配色适配、内容结果与方法分母并列。手机导航inert/aria-hidden、焦点循环/Esc返回、跨桌面断点退出、页面切换回顶部；原API与主题存储保持。320处旧字号机械提升，6旧SFC脚本模板不变、3旧CSS仅字体下限变化；37后端模块除main版本/能力外不变。76前端（4新增外观/原始数据保留）、260后端通过1平台跳过、43脚本、17启动12停止、实际颜色适配隔离变异捕获、最终构建通过；无新依赖。最终assets index-CL78IWa9.js/index-CzWvyQoG.css，Vue/ECharts vendor不变。浏览器22unique组合（7light1440/7dark1440/7light320/light390研究）+dark390、1280初检、双数据库、抽屉/导航焦点、空筛选恢复、展示/趋势、VK隔离通过，无控制台错误/整页横向溢出，视口恢复、初始浅色偏好恢复；Tab5保留工作台。暖488/2902、低历史518/3033及负结果限制保持。两库七表及130旧不可变项（93旧模型/研究/版本+24Parquet+13内容）全哈希不变，无导入/训练/排名推理/SQL研究新增。初始494候选保留，显式补入活跃frontend/DESIGN.md后495文件699100251B清单 dc24ab8462bd63b262f3da13067dafa8202c184dea82624503cb08f7a7a61d34 通过19在线/3离线/13MySQL只读验收；旧1.13档案a456472e6e15ca713c7bed4ecf755b2ba3dd2bb30516c05eb61c713fb956db35保留。最终证明 docs/workspace-ui-release-verification.json SHA256 fd2348db5bb96e2049a689e4bf08dd4d95257894345889740b710412356ca15f。8000/8011均健康1.14.0；入口与维护见docs/workspace-ui-guide.md及更新的FRONTEND_UI_MAP.md。当前授权UI合并任务完成，无待确认动作。

## Phase 23: Filter contrast and VK user profiles
- **Status:** complete (2026-11-18), local release 1.14.1.
- Global filters use themed option surfaces and desktop native customizable pickers with OS fallback. Official-week label has 12px clearance, including at 390px. Verified both open dark menus, click selection of week_00, reset, and light theme. Captured docs/vk-week-picker-dark.jpg and docs/dataset-picker-dark.jpg.
- VK detail now groups full filtered history by observed original video duration and adds anonymous author ID to the ordered official weeks. Independent SQLite counts for user 572292 match both live APIs: all 473 events [145,125,135,68], week 26 has 15 [5,2,6,2]. ShortVideo user 6398 still shows 游戏235/影视和短剧201. Captured docs/vk-profile-dark.jpg, browser errors 0 and viewport/preference restored.
- Sources independently checked: deepvk VK-LSVD Hugging Face item fields, KuaiRec 2.0 Zenodo 18164998 and KuaiRand-Pure metadata Zenodo 18159199. Both candidates recorded in docs/vk-dataset-guide.md. Search only requested, no download or import.
- 261 backend pass/1 platform skip, 76 frontend pass and build, 17 launcher, 19 live SQLite/3 offline/13 MySQL. 499-file acceptance digest 132c28634cdc32178776f4f1258f2fc9af92c672155a689c0a0d405f8e60fc26. Both seven-table states and 130 historical artifacts preserved. Evidence .runtime/vk-profile-release-verification.json, old baseline .runtime/release-baseline-1.14-accepted.json. Browser locator ran before async user listing was ready and was corrected by reading fresh state. An exploratory API assertion expected the entire all-weeks sample history to be one week and was replaced by independent SQL counts and descending-week checks.

## Phase 24 KuaiRand-Pure
- The three supplied files match official MD5. Full source has 2,622,668 log rows; deterministic seed-42 sample contains 96,687 rows across 1,000 users and 7,544 items. 52,608 standard / 44,079 random.
- 2,387 selected rows encode duration=0. Preserve them, calculate completion over 94,300 known ratios; at 90% threshold 11,814 positives. 743 date discrepancies retain raw date and use UTC+8 of time_ms for filters. Collections unknown; mixed is_click semantics prevent a combined video CTR.
- Independent archive/SQLite/API comparison matched all locators, IDs, millisecond values, actions, 96,572 classified and 95,499 captioned records. Profiles and distinct source types confirmed on desktop and mobile.

## Phase 25 KuaiRand exposure analysis
- Existing snapshots store the original exposure policy in source_row_ids[0].context.exposure_policy. One SQLAlchemy JSON path can project and filter it without rewriting the database or snapshot. The MySQL dialect compiles JSON_EXTRACT and JSON_UNQUOTE; the live app acceptance was SQLite.
- The two raw observation windows are 2022-04-09 to 2022-05-08 (standard 52,608; 51,617 known durations) and 2022-04-22 to 2022-05-08 (random 44,079; 42,683 known durations). Dates derive from the stored UTC+8 exposure day. Group counts, dates, watch mean and rate denominators agree with independent SQL.

## Phase 26 Shared exposure dates and daily comparison
- Aggregate 30 calendar days into 60 daily-policy rows. Missing observation groups retain zero counts and null watch and rate values. Shared window uses the intersection of actual observed dates, including the sparse category case where nominal bounds overlap but no dates are shared.
- Default window alignment uses 2022-04-22 through 2022-05-08 (17 shared days), with 10,940 standard and 44,079 random observations. It applies the earliest and latest shared dates as the existing global date filters. Observations in the resulting interval are aggregated by their own policy.

## Phase 27 KuaiRand randomized exposure ranking
- The UTC+8 2022-04-22 cutoff admits 41,668 earlier standard rows and 44,079 later random rows. Candidate lists retain earliest random exposure, remove earlier standard seen items and restrict to users with two distinct train videos, more than ten candidates and both label values. Actual sample has 844 evaluated users, 40,798 candidate pairs, 15,046 targets and 7,382 distinct candidate videos.
- Training-only video rate and category lift were reconstructed from SQLite with an independent implementation. Exact candidates, file/row/time provenance, all 1,688 Top10 rankings, coverage, per-user means and bootstrap intervals match the immutable evidence.
- Paired category-minus-video Recall delta -0.188 pp (95% CI -1.022 to +0.663 pp), NDCG delta +0.406 pp (95% CI -0.290 to +1.074 pp). Both contain zero. Benchmark is limited to observed random candidates and retained users.

## Phase 28 KuaiRand training-history diagnostics
- Fixed bins for distinct pre-cutoff standard exposures partition the 844 paired users into 129 (2–9), 276 (10–29), and 439 (30+). Candidate counts 4583/12020/24195 and targets 1900/4393/8753 recover the parent denominators.
- NDCG category-minus-video differences −0.666/+0.546/+0.633 pp. Independent SQLite group keys and a direct NumPy bootstrap verified every group mean, paired difference and all six confidence intervals. All six intervals contain zero.
- History export is linked to benchmark version, source snapshot SHA256 and protocol fingerprint. Cached counts are used only after checking the current snapshot bytes, and the parent ranking evidence is verified for GET and CSV.

## Phase 29 KuaiRand report center
- The report uses the registered ranking and history evidence for 844 users, 40,798 candidates, and 15,046 valid watch targets. It carries the pinned result identity and follows the experiment's cohort when dashboard filters change.
- The 803,952-byte archive includes a self-contained HTML document, three overall metric rows, six group metric rows, 844 per-user rows, the original benchmark ZIP and a checksum index. The standalone HTML and user CSV match the direct exports byte for byte.
- Browser testing opened the saved report with network access disabled. Acceptance detected a deliberately changed group CSV before reading its metrics.

## Phase 30 Dataset-specific workspace links
- The hash identifies the page and data source. All three supported sources round trip across all seven pages. Existing bare page links default to ShortVideo.
- Moving between pages keeps the in-memory filters for the same source. Switching sources clears source-specific filters, including when the browser restores a different source from history.
- Live Chrome testing verified direct entry, reload and history traversal, report and lab links, source links, mobile navigation and legacy and VK report entry points.
