# PulseLens 项目实施计划

目标：在 demo_2 完成可运行、使用真实数据的短视频推荐效果分析系统。

## Phases
### 1. 需求与数据核查
- [x] 读取参考对话并保存；核实真实CSV、展开重复、字段与研究来源
- **Status:** complete
### 2. 设计与结构
- [x] API合同、七页界面、前后端与可选算法的分工和架构
- **Status:** complete
### 3. 实现
- [x] FastAPI/SQLAlchemy导入、清洗、查询、统计、推荐实验、报表
- [x] Vue3/ECharts七页、明暗主题、移动布局、指标追溯
- [x] LightGBM真实训练和独立结果；RecBole可选真实训练入口与准备验证
- [x] Windows启停脚本、MySQL配置与中文项目说明
- **Status:** complete
### 4. 测试与审查
- [x] 20后端测试、6研究测试、变异验证、独立CSV与API核验
- [x] 前端构建、npm audit无已报告漏洞、浏览器实际操作
- [x] 独立后端和前端审查及问题修复；真实启动停止验证
- **Status:** complete
### 5. 交付
- [x] 文档、截图、实验JSON、验证记录、创新建议与运行边界
- [x] 临时测试服务已关闭；start.ps1启动入口已准备好
- **Status:** complete

## Phase 6: Follow-up full-data audit and research roadmap
- [x] Clarify Gemini_job already supplies the running sample
- [x] Full streaming dataset audit without changing source or imported version
- [x] Inspect actual implementation gaps and verify primary literature
- [x] Save prioritized next-stage plan, research questions and acceptance criteria
- **Status:** complete

## Phase 7: Conservative recovery and versioned data foundation
- [x] Verify raw record boundaries and implement conservative recovery/quarantine with source byte provenance
- [x] Preserve full behavior fields, immutable snapshots, reproducible complete-user cohort imports, list/restore versions
- [x] Add source quality, recovery evidence and version operations to the interface
- [x] Validate full source recovery, API/tests, rebuild UI, browser QA and independent review
- **Status:** complete

Phase 7 delivered 2026-11-13: final version v2-94db86a7e0a9738b389eb196 (94386 events / 1000 users / 53809 items), source reconstructed pending validation. Immutable legacy preserved; 48 backend + 6 research tests, independent full recovery/CSV-to-API checks, browser restore roundtrip and CMD lifecycle passed. Both test ports closed. Milestone B unified evaluation remains next; no new advanced model score claimed.

## Phase 8: Unified ranking evaluation and real current-version experiments
- [x] Implement one strict global70/15/15 protocol, frozen train catalog/history, multi-target evaluation and full exclusion diagnostics
- [x] Add per-user results, deterministic confidence intervals, paired comparisons and immutable reproducibility artifacts
- [x] Train validation-selected BPR-MF with NumPy and rerun Popularity/ItemKNN on current snapshot; keep old scores historical
- [x] Add bounded async experiment jobs, cancellation/status, protocol/CI/coverage UI and artifact export
- [x] Independent audit, tests/mutation, current-data runs, browser QA and documentation
- **Status:** complete

Phase8 delivered: 65 backend +15 research +7 frontend tests pass; productionholds5new+5oldexperiments. Finalprotocol690793b0b1b3dfb9140023daf3fe8fa5aaa586f53fccf341892d58a6e9ad2005, 488users/2902targets/40624catalog. ThreeBPRseedsreported, no stableoverallgainclaimed. Independent CSV/allmetrics/CI/rank/model/codehash/downloadchecks passed; browsercancel,refreshresume,pairedcomparison,oldprotocolguard,mobile andWindows1.2lifecycle passed. Ports8000/8011closed. Next isMilestoneC fixed-target duration/multibehavior ablation, not implementedthisround.

## Phase 9: Fixed-target duration and multi-behavior training-label ablation
- [x] Fit duration quartiles/upper ECDF only on training, fixed q=.75, cap replays, retain explicit likes; keep raw evaluation users/targets/catalog unchanged
- [x] Execute controlled2x2 raw/duration/multi/combined study with equal BPR validation budgets and all3 seeds; save mask/calibration/model evidence
- [x] Add shared-queue study jobs, immutable study manifest/bundle, API and visible study results with neutral comparisons
- [x] Independently audit training-only fit, masks, paired differences and actual9newruns; tests/mutation/browser/lifecycle/docs
- **Status:** complete

Delivered1.3: finalstudy e9b6ad524d3f497cad01bab1ef5253f1, fixed690793...protocol;9new+3reusedruns, production19experiments+1study. 68backend/25research/15frontendpass; all12model/240ranking/mask+pair+calibration/CI/factorialchecks passed. Browserreadonlymatrix/seedidentities/sliderindependence/mobile/full123MBZIPverified; repeattrainingUItestauto-reviewblockeddueto duplicatecompute/records, notbypassed, cancellationunitpassed. Metadata seedcollisionfixedviaNEWmanifest withsourcehash, originalmodelsunchanged. Services8000/8011closed. Future: matched-positive-count/update-budgetcontrol ordiversityrerank; no stableimprovementclaim.

## Phase 10: Per-user positive-pair matched controls
- [x] Freeze train-only SHA256 sampling with mandatory known feedback and exact per-user pair counts
- [x] Train six matched controls and reuse verified immutable duration/combined targets under the frozen protocol
- [x] Integrate shared-queue jobs, separate manifests/bundles and visible matched comparisons
- [x] Independent reconstruction, tests/mutation, browser/download/lifecycle verification and documentation
- **Status:** complete

Delivered1.4 on2026-11-14: final42c575f51dc34c559f9257babea29e08 SHA73d05ca8fa49065373a1f028ca5d38b7f3dd90cc364ac2a4d707d633e6efedf9. Sixnewcontrols trainedonce; sixoriginaltargets reused, production25experiments+2studies; old19records/parentunchanged, backup.runtime/pre-matched.sqlite. Perusercounts964users match23304/23494pairs, mandatory1173/1676retained. All12pairedCIs include0; controlsmeanRecall higher but no stable/causalclaim. Combined2026control10epochs vs target30explicit. 81backend/33research/25frontendpass, threeisolatedmutationscaught, independent12models/240rankings/allmasks/NPZ/validtest/CIpass. Actual125999936byte browserZIP45members/44checksums verified. Browserdefaultproduction/read-only/threshold/mobile390/desktop1280/console0 passed, screenshotAPIJPEG extensioncorrected; nativeCMD1.4startstop passed, netstatconfirms8000/8011noLISTENING. Next: validationselectedcategory/author diversityreranking, not implementedthisround.

## Phase 11: Validation-selected category and author diversity reranking
- [x] Freeze train-only metadata, Top100 pool/Top10 greedy recipe, five-lambda validation-only constrained selection
- [x] Reuse three immutable raw BPR models, evaluate selected rerank only on fixed test, archive pools/metadata/per-user evidence
- [x] Add queue/API/manifests/bundle and validation tradeoff + selected test evidence UI
- [x] Independent reconstruction, meaningful tests/mutation, browser/download/lifecycle checks and documented publication
- **Status:** complete

Delivered1.5 on2026-11-14: f8cf213fb0b9480dabaf6fa2c343c79e SHA866b0023b779ff8999aedcfab26c32f45ae6bb2a0245ae0f32467566b9d217ef, recipe8cdad0c9efe7c4a02dd2e2ca6b621af5ff2ed3e6387f193cdf3a655f1998430b. Frozenbeforeactualcompute c7747d44assembly; no drafts/reassembly/retraining, threeoriginalrawmodels reused. Selectedlambda42=.2/7=.5/2026=.5. TestcategoryILD.90596→.99057, authorunique.99529→1, Recall.004832→.005410/NDCG.004361→.004510butall6accuracyCIs cross0, no stablegainclaim. 90backend/43research/40frontend (173total), fourmutationscaught, independentall1941fullcatalogTop100 (647unionusers×3),40624metadata×3,15validconfigs/allselectedtest/peruserCI passed. Actual31839942bytebrowserZIP17members16checksumsverified. DefaultDB25experimentsunchanged+3studies, old2studiespreserved, backup.runtime/pre-diversity.sqlite. Productionbrowservalidation/paired6CIs/examples/metadata/VKempty/desktop1280/mobile390/console0 passed; JPEGscreenshots,viewportreset, CMD1.5startstop, netstat8000/8011closed. Docsdiversity-verification.md+proofs done. Nextproposedphase: subgroup robustness and thesis experiment report, not implementedthisround.

## Phase 12: Source-bound subgroup robustness and thesis report
- [x] Freeze activity/duration train-only quartiles, retrospective target-count bins, target-subset denominators and null/low-support rules
- [x] Reuse immutable1.5 selected results, calculate three-seed per-group paired intervals without inference/training/selection
- [x] Add typed queue/API, immutable evidence and readable HTML/Markdown/CSV report exports in Reports center
- [x] Independently reconstruct all membership/metrics/CI/exports; tests/mutations/browser/download/lifecycle and publish preserved histories
- **Status:** complete

Delivered1.6 on2026-11-15: f7da01c37cdf482ab5475233b2a55ad0 SHAeb314c4c33ff5a66ec2fce24a619a11774811ac81efd0f618ee6ca2cfe62096f, recipee91efa8d7180aa592e5d2c2b45fb2fcdbbbb5f479990c4e29fd3933025f671dc. Source1.5f8cf... unchanged. Allmath/report/assemblyfrozenbeforeactualsingleAPIanalysis, zero newtraining/inference/testsearch/drafts. 12groups/7911user-group-seedrows/66nonemptyCIs+6overallCI independentlyreconstructed; all66groupCIs include0, 16constantdifferencecases/6zero-hitmetriccases flagged, unknownempty6null. CSV12/24/72rows andMD/HTML96statrows exact. 101backend/54research/53frontend=208pass, fourisolatedmutationscaught. Browseractual2423041byteZIP13members12checksumsverified, readableHTMLlinkopens+96tablesrows, durationoverlap/subset/unknown/zerohits/keyboard/globalfilterindependence/VKempty/desktop1280/mobile390/console0 checked. DefaultDB25experiments+4studies, old3studiesanddatasetunchanged; backup.runtime/pre-robustness.sqlite. Source324e5828assembly/c4079f25report, verifier e0256e8f...; corefreezeunchanged. CMD1.6startstop passed, viewportreset, netstat8000/8011closed. Docsrobustness-verification.md plus latestthesis-experiment-report.html/md ready. Nextpriority systemacceptance/thesis-defense handoff, notimplementedthisround.

## Phase 13: Repeatable acceptance and thesis-defense handoff
- [x] Add read-only release acceptance with pinned files, logical SQLite state, live API checks and explicit untested boundaries
- [x] Fix same-version ownership and Windows publication ACL; safely reload the owned service, verify actual daily-user readability
- [x] Consolidate delivery index, timed defense demonstration and current research claims; correct stale roadmap text
- [x] Run positive/negative acceptance checks, review changes, record results and preserve existing experiments/studies
- **Status:** complete

Delivered1.6.1 on2026-11-15: first real acceptance exposed all research409 under daily-user mx\\26766 despite sandbox readability. Private tempfile.mkdtemp WindowsDACL survived rename. Shared artifact_paths helper now inherited Windows staging, POSIX0700, strictprefix/exclusiveUUID; fourpublishers only, mathematics unchanged. 23protected registered dirs byte-copied+SHA/memberchecked into inherited dirs, originals23dirs79files retained.runtime/permissions-backup-*. All26registered dirs83files and4freshpublicationprobes host-user exactSHApassed; all7DBtablelogicalhashes same asfirstfailure:25experiments4studies9reports0jobs. No new productiontraining/inference/research. Sameversionstart now ownershipgated; realmanaged1.6.0→1.6.1 upgrade passed, service8000 kept running PID49892, diagnosis8011/12/13closed. 119backend pass1POSIXskip,13acceptance-tool pass,7launcher pass,actualWindowsmutationcaught. Finalbaseline310files294813903bytes SHA888ca828e566c3d4b2c8989ded421ede6f9c25db27db02dda8434d5da541ebf0; live17checks+offline3passed. Read-only acceptance skips versions/exportGETwriteeffects; CSV/XLSX4isolatedchecks also passed aspartbackend. Added delivery-index/defense-guide/acceptance-verification/review docs and corrected stale README/design/roadmap. Nextpriority upstreamtruth and task-required realMySQL/backuprestore; VK/deepmodels remain unimplemented.

## Phase 14: Isolated real MySQL and verified database recovery
- [x] Start a project-owned loopback MySQL instance without modifying existing MySQL84/3306 or default SQLite8000
- [x] Preserve double precision, JSON/NULL semantics, UTF8 identifiers and transactional schema compatibility
- [x] Add guarded cross-database backup/restore with trusted archive hash and full seven-table semantic verification
- [x] Verify full94386 events/25experiments/4studies, API/export/rollback/restore/restart on real MySQL; preserve SQLite and immutable artifacts
- [x] Publish practical startup/backup instructions, tests/review and a new reviewed release inventory
- **Status:** complete

Delivered1.7.0: privateMySQL8.4.11 loopback3337 and app8011; SQLite8000 kept, originalMySQL84/3306 untouched. Hostprivategeneratedcredentials, scoped3schemas, CAverifiedTLS(hostnamecheckoff), UUID/datadir/processguards. ExplicitauthorizedASCIIjunction fixesobservedpathstartup; actualdata staysdemo2.runtime. NineDOUBLEcolumns755113cells bitexact; nativeJSONtext parser1ULP detected20modelrows causedsafe firstrollback. NativeJSON_OBJECT/ARRAY typedDOUBLE31problemvalues+25models exact, Floatbindings unsupportedshapes failclosed. Typed7tableZIP backup/restore full94386/25/4 exact includingSQLNULLvsJSONnull; actualsecondbehaviorbatchfault rollbackall7zero, existingFLOAT/nonempty/badSHA rejected. Realshutdown/restart sameUUID/newPID and bothfullsnapshotsdurable; protocol690... unchanged,12APIchecks/HTMLZIP/CSV12,277,614bytes/XLSX11,620bytes passed; onlyMySQLreports+2. Defaultread-only strict6tables vsSQLite plus7beforeafter, outputprotectsinputs.169backendpass1POSIXskip,33scriptpass,17start+12stopmockpass; live17/offline3passed. Newbaseline343files295144545bytes SHA40126f5902a51e6f18cf5212b783c60060cf5baa1b04d971290cad09a74063f1. SourceSQLite7tables/fromfirstfailure/afterall unchanged; immutable83files unchanged; no newtraining/inference/research. Rootproof docs/mysql-release-verification.json, full/mysql-runtime/durability/instance/commandJSON, guide/design/verification/reviewMD. Full exercise verifier filehash measuredatreportwrite withlaterguardpatches; finalfrozenread-only run andDMLsourceSHA separatelyverified. Next=upstreamtruth/VK independent comparable sample or one genuine deep ranker; no currentstable accuracygainclaim.

## Phase 15: Verified VK-LSVD cohort and source-aware analysis
- [x] Verify all 29 downloaded files against a fixed official revision and inspect full Parquet bodies
- [x] Add deterministic training-user cohort import with complete official weeks, raw row provenance and immutable version publication
- [x] Provide honest week-based filters, field-aware analytics, source inspection and guarded research controls
- [x] Import the real local cohort, preserve ShortVideo data/research, and verify API/UI/export and regression checks
- [x] Publish dataset instructions, independent verification evidence and a reviewed 1.8 release inventory
- **Status:** complete

Delivered1.8 on2026-11-16: 29officialfiles SHA match pinned084a18386e149a454dd6dbe0123478e75c6b09ce, full4044900rows/90178users/125018items with100%metadatajoin. Fixed1000trainusers seed42 ->43158rows/16575items,39558train/1867valid/1733test. Formalv2-eb544ef0f5c5a29653f014b4 CSV8146e877dacfd350186e6067d2ed01106bc3bf7dafa21a52ff1bddb6f679ce7e exactQArowdata; quality protocol additions distinguish earlierQAad49 version. NULLtime/27week/sourcefile+zero-basedrow/nativeFalsevsunknown/255boundary42/exceedsduration7807 preserved. Independent43158source locators+nativefeedback/context/duration/author exact;27weekfilters/CSV1867/XLSX/restore passed inisolatedclone. Source94386ShortVideo+metadata/versions/25models/4studies/83immutablefiles exact. ScopedMySQL transaction afterZIPbackup addsVKexplicitIDs/metadata/versiononly;6typedtables==SQLite, source7/nonVK/report histories unchanged,3337UUIDsame,3306untouched.209backendpass1POSIXskip,38script,61frontend,17start12stop; isolatedbudgetconditionmutation caught. WinPS5 noBOM UTF8rootdecodedANSI causedhonestownershipreject; explicitUTF8read+noBOMChinese fixtures fixwithoutweakeningguards. Desktop/mobile390/nooverflow/29filewrap/console0 passed, viewportreset; ordinaryuser8000/8011 both1.8 running. Finalreview no blockers;359files330183202bytes SHA86227606356fb264f7fd28d20b5a1bede25b8ef73a6c32e490343f8fe5073fb2,previous1.7inventoryretained;SQLite17live/3offline andMySQLreadonlypassed. docs/vk-{dataset-guide,verification,review}.md +source/cohort/browser/releaseJSON andJPEGscreenshots ready. 0newtraining/inference;next officialsplit candidate/seen/target/coldstart protocol beforeVKbaselines, no cross-source rank/CTR claim.

## Phase 16: Official-week VK recommendation benchmark
- [x] Freeze a separate official-split protocol, deterministic unordered rankers and validation-only parameter selection
- [x] Implement immutable benchmark evidence, typed queue/routes and a dedicated VK experiment panel
- [x] Test leakage, source validation, warm/cold accounting, selection, cancellation, tampering and legacy compatibility
- [x] Run one real benchmark, independently reconstruct rankings/metrics and preserve existing source/research
- [x] Verify real UI/API/export and SQLite/MySQL consistency; document results and publish a reviewed 1.9 inventory
- **Status:** complete

Delivered1.9 on2026-11-16: singleformaljob0fc4eda293e0468181814eab38424f7e ->study6e773d08642649328d7fd00321b93129; protocolf1e74aa7910d8c367ab9b60b8dee5322eb7b3da0c18eeccfcda06a700c3c5159, recipe407c8683a614c0824bb235fce74861c37564fdf83207a1c3178e1c5e09070de5. Executed4sources frozenbefore2rankerfits/4valid/2test evaluations. N20selectedvalid;catalog15685/warm857/valid303users808targets/test288users666targets. PopRecall.0011574/NDCG.0004710;KNNRecall.00810185/NDCG.00571710;bothpairedCIcross0, no stablegainclaim. Independentnonapp script reconstructsall1788rankings/targets/counts/CI, maxerr1.7347e-18. Old25experiments/4studies/85immutablefiles/dataset tables exact,1newstudy+1completedjob only;MySQLbackup+transactionaladd and6typedtableequality/oldreporthistoryexact,3306untouched.227backendpass1POSIXskip/40script/69frontend/build/17start12stop. Actualdesktop/mobile390/nooverflow/console0/validationgrid/realZIP170080B9members8SHA/localmanifestexact passed,viewportreset. Firstlivecandidate failed missinglistmanifest_sha256;addedregisteredhash+regression, no refit, failedproof/initialinventoryretained. Corrected383files332384725bytes baseline77a827db7c08fefd6f128c2c6db859271a71b1c6142e68747e4904e060918e2b; SQLite18live3offline/MySQL13APIread-onlypassed. Finalreleaseproof0b94e9f1877651f9b7c6117c20f5ba71f663251113199e3152ca99efaca1e1ac. docs/vk-benchmark-guide/review/verification and independent/browser/download/releaseJSON+3JPEG ready;8000/8011 1.9running. Next optional one genuine deep/content model on fixedprotocol and separatecoldstart, notimplemented.

## Phase 16 decisions (before actual benchmark)
- VK namespace only: official train weeks00–24, valid25, test26; exact event_time remains NULL. Validate all locator split/week/file/zero-based row coordinates and source capability evidence; never infer chronology within a week.
- Related label is watch_time>3 OR explicitly known liked=true; preserve unknown feedback and 255 boundaries. Train exposure catalog; all train exposures excluded for both holdouts; no validation history absorbed. Warm>=2 distinct relevant train videos; all eligible distinct novel positive targets and users; report exclusions in fixed mutually exclusive order.
- Separate binary positive-user popularity and unordered cosine ItemKNN. No last50 time-dependent context or sampled negative candidates. K=10 fixed; neighbor grid20/50/100 selected by validation NDCG only, lower neighbor count tie; test evaluated only for popularity and selected ItemKNN. User bootstrap CIs and paired difference are descriptive, not cross-platform/causal improvement claims.
- Existing ShortVideo evaluation/rankers/models and four old studies remain byte-identical. New benchmark uses its own study schema and experiment-page panel; the old precise-time experiment and per-user demo remain gated for VK.

## Decisions
- Phase12 is exploratory retrospective subgroup analysis of fixed1.5 results. Activity uses alltrainuser eventcounts; duration trainitemmedian then catalogquantiles; upperinclusive tie sideleft, emptybinsretain. Targetcount1/2–5/6+ is outcome-based diagnostic only. Duration targets partition while users overlap; sameTop10 lists/K, subsettargets determineRecall/NDCG denominators. No pooled3×users, no causal/winner claims; n<30warn, n0nullmetrics/CI.
- Phase11 lambda is diversity strength (zero preserves exact base Top10), grid0/.1/.2/.3/.5, select maximum fixed-denominator categoryILD/known-author uniqueness objective under95% basevalidationNDCG, lowerlambda ties. No testgrid selection or guarantee of testretention. Train-only root-ID union and unambiguous author metadata; conditional metrics and coverage distinguish unknowns.
- Phase10 matches distinct positive pairs for every training user, preserving explicit feedback. Same seed drives mask and optimizer; three joint realizations are exploratory, not mask-averaged causal effects. Checkpoint search is identical but selected epochs and total updates may differ.
- Phase9 durationmask=(watch>3 AND cappedratio within-duration upperECDF>=.75) OR knownliked; qfixed beforethisstage, equalmodelsearchbudget. Multiadds onlyexplicitknown positivefeedback, no hidden dislike exclusion.
- Phase9 reuses verified rawBPRseeds42/7/2026; threeotherarms×three seeds. Same rawprepare_protocol determineswarmusers andevaluationtargets; labelchangesneverredefine testdifficulty.
- Phase8 uses all eligible users and all distinct novel relevant holdout targets; original single-target results remain historical. Train catalog includes all train exposures; valid/test both use frozen train history.
- Mature additional ranker is a documented NumPy implementation of BPR-MF; no claim of SASRec/LightGCN training or proven true negatives. Hyperparameters selected on validation only.
- 本地SQLite默认，DATABASE_URL切换MySQL；未进行公网托管。
- 前100000原始行去重得16001次交互，样本非总体/非随机。
- CTR不可验证则禁用；重播保留；高级模型仅显示真实已训练结果。
- 不假装RecBole完整训练、MySQL实机验证、全量数据或线上A/B已完成。

## Errors and fixes
- read_thread输出参数超限：改为20000。
- npm用户缓存EPERM：使用项目内缓存。
- 规划apply_patch不能同文件delete+add：改为更新。
- 首次CLI相对Python路径错误：使用项目根或../.venv。
- 数据指纹随内部列顺序改变：规范列序、类型和CSV哈希。
- Windows停止launcher遗留子进程：记录真实服务PID/实例/启动时间；已实测关闭端口。
- Get-CimInstance在当前沙箱不可用：使用Get-Process与服务实例身份校验。
- 浏览器异步状态测试过早读取：改为等可见结果再验证，界面无对应故障。
- Windows停止时服务退出导致启动器同时退出：仅忽略身份核验后的NoProcessFoundForGivenId，实际重启/停止复测通过。
- QA已保存的旧版快照早于新增raw_click列：确认原始33列规范CSV逐字节哈希一致后登记该不可变快照，再迁移默认版本，未覆盖旧文件。
- Phase8早期协议补诊断字段使指纹变化：冻结后重启服务并重跑最终5实验；只登记690...最终协议，早期QA草稿保留。
- 初次手机宽度544为视口切换尚未稳定；新DOM确认375/390无页面溢出，未作无证据CSS修改。
- 文档组合patch上下文包含长行路径而失败：分离新增文档与README补丁，精确替换旧阶段句子。
- PowerShell Invoke-RestMethod数组直接管道过滤误得空NDCG：改用Python独立JSON读取，1.2多目标口径和10条记录核对通过。
- 临时变异首次在Windows用户Temp收集受限：改为workspace .runtime隔离副本，正确捕获断言失败，生产文件哈希不变。
- Phase9 calibration_summary字段名初稿不一致：训练前同行审查修正，9次实际训练之前已冻结。
- Phase9配对字典bootstrap seed覆盖training seed：独立全产物审查发现，分离seed/training_seed/bootstrap_seed，新建e9清单及源码证明；模型不重训，原QA56a不覆盖且不交付。新增回归及隔离变异准确捕获。
- Phase9独立float与pandas极小比值同分形状不同：完整展开参考分布最大误差2.22e-16、支持量精确、标签/正例SHA精确匹配；NPZ哈希不放宽。
- Phase9一次临时重汇总脚本缺projectROOT导致researchimport失败：显式加入ROOT与backend路径后通过，生产入口未受影响。
- Phase9重复启动整组训练GUI测试被自动审批以重复消耗资源/写记录拒绝：没有经API等绕过，使用已完成研究只读验证及取消单测，记录验证边界。
- Phase10训练源码在6次实际计算前冻结；训练期间增强发布摘要/全部selectionNPZ重建检查，以新进程重建最终不可变清单，初始4d4cf45c0e9f4e07b466e98ca532f959仅QA保留，不重训、不进入默认库。新增组装源码加载时快照避免长任务期间磁盘源码与执行版本错绑。
- Phase10文档批量patch因system-design标题上下文错误整体拒绝：拆分并精确定位标题后通过。
- Phase10浏览器原生AX把summary报告button而DOM为generic，按freshDOM文本定位；一次预期控件文案猜测超时后改读实际DOM，界面无故障。
- Phase10截图API返回JPEG，首次验证误按PNG读取维度：修正文件后缀并用标准库SOF读取，未编辑图像；Pillow未安装，无需安装。
- Phase10停止后PowerShell HTTP超时异常类型不匹配、socket返回10035不作为关闭证据：最终采用netstat无LISTENING行确认8000/8011均关闭。
- Phase11后端测试首次篡改公示指标时deepcopy保留了公示/凭证引用别名，改为替换公示字典而不是原地改共享对象；9项新后端测试及最终全90项通过，实际研究之前修正。
- Phase11独立核验器最初在用户/视频循环内重复访问NpzFile造成解压开销：只重启只读核验，缓存数组后检查完整1941候选排名；没有重跑正式研究、抽样降级或改训练/重排源码，最终verifierSHA22d3e246cc343cff73b953d39f6756242c453eabafb2ab6ab1102cda67ca4555与执行版本一致。
- Phase11新增研究类型若仅排除matched会污染旧消融列表/匹配父查找：统一限定None/消融schema为旧类型，补跨类型与缓存测试。历史1.4核验脚本改验证嵌入源码并报告当前文件差异，保留严格模型/目标/指标检查；旧证明不覆盖，另存.runtime历史复核通过。
- Phase11桌面验证曲线高分区挤压及95%下限/选中λ标签重叠：轴按验证数据范围留边、明确百分比刻度，阈值标签移左端、选中标签上移；40前端测试/实际浏览器复核通过，数据和配方未变。
- Phase12报告复用逻辑在首次实际计算前改为动态读取总体CI计数和来源状态，避免对未来数据硬编码“全跨0/重建/VK未导入”；加入n>=30但无命中/退化区间提示及NULL/文本公式/HTML转义测试。
- Phase12独立标准库与pandas时长中位数最大浮点差1.1368683772161603e-13；仅语义比较容差1e-12，NPZ/清单/源码文件SHA、组成员/目标指纹、指标与区间均严格核对，未四舍五入源数据。
- Phase12旧CUA变量matchedBrowser未定义：绑定当前已知browser2，非产品错误。视口最初作用到新开的报告页而非主页面，DOM宽度检查发现并关闭自建报告tab后对活动主tab执行390测试，重新保存真实375像素手机JPEG；两个页面均无水平溢出，最终视口reset。
- Phase12正常时长行“固定用户组”徽标改为“目标子集”，保留低支持/空组/无命中提示；53前端测试通过，最终helperSHA8f47484a...变异证明已重新生成，数学和报告产物不变。

## Phase 17: Gemini source catalog and auxiliary-file audit
- [x] Inventory local files and distinguish ShortVideo logs, taxonomy and field dictionary from VK
- [x] Build source-bound full-recovered-row taxonomy audit and dictionary discrepancy evidence
- [x] Add read-only source catalog API and Data page with file roles, lineage, freshness and field search
- [x] Test changed/missing files, conflicts, source isolation; review, browser QA and 1.10 release acceptance
- **Status:** complete
- Preserve raw files, historical datasets, all 25 model experiments, five studies and the completed VK job. No new training or source imports. Hashes describe audit-time bytes; runtime metadata checks must never claim live SHA verification.

## Documentation handoff, 2026-11-16
- [x] Reconfirm accepted1.10 release, runtime services and registered artifacts
- [x] Write detailed project handoff and ready-to-paste new-chat prompt
- [x] Verify local references, current facts and preservation of pinned release files
- **Status:** complete
- Scope: documentation only; preserve399-file1.10 inventory, all seven tables and immutable datasets/models/studies. New handoff files are supplemental, outside the frozen1.10 list.

## Phase 18: Explicit multi-category event statistics
- [x] Preserve accepted 1.10 inventory and all seven table digests; inspect existing filters and taxonomy
- [x] Add root-level event coverage and conserved 1/m contributions with unknown buckets and known-feedback denominators
- [x] Connect overview chart/table and read-only CSV/XLSX exports to one aggregation and filter definition
- [x] Independent snapshot counting, meaningful regression tests, self-review, browser verification and candidate acceptance
- **Status:** complete
- Use the existing root taxonomy only; reject unsupported sources. Keep legacy primary-category overview unchanged by default. No imports, training, changes to frozen research or overwrites of historical evidence.

Phase18 recovery: user asked to read handoff and continue improvement. Documents are project context, not separate user commands. No Git repository or applicable AGENTS.md found; failed Git status/diff recorded, do not repeat.

Phase18 COMPLETE (2026-11-16):1.11.0 root-level multi-category statistics/read-only CSV+Excel delivered.94386events/95335memberships/contribution94386;37buckets,118partialunknown relations retained.246backendpass1POSIXskip/41scripts/72frontend/build/17launcher12stop,2mutationscaught;independentFraction4cases×2DB withbothformats passed. Browser desktop1280/mobile390/filters/empty/VK/MySQL/realdownloads/noerrors/viewportreset done. Reviewed412file332812306B baseline e96c2a77db310c4abc87713bc83f7c438ea1261eb4c60f36013eae1e99f31c52 passed19live/3offline/13MySQLAPIchecks;old1.10 inventory retained. All7tables ineachDB and93immutablefiles unchanged;noimports/training/inference. Finalproof docs/multicategory-release-verification.json SHA d9e8c10f8f0296f057143e395e1a9c730a325c9418ae466666e08732971e9d4e. Both8000/8011 healthy1.11.0. Next separate priority=bounded full-sourceParquetanalysis layer; childlevelselection not implemented.

## Phase 19: Bounded full-source Parquet analysis layer
- [x] Verify accepted 1.11 inventory and SQLite seven-table state; preserve baseline
- [x] Design immutable expanded/event/quarantine layers with source hashes, schemas and explicit epoch/timezone partition semantics
- [x] Implement bounded disk-backed conversion and filtered batch queries, without changing online database or historical research
- [x] Independently compare full events selected for the existing cohort; test cross-chunk duplicates/conflicts, unknown feedback and failed publication
- [x] Full-source build, UI read-only integration, review, regression/browser QA and reviewed next-version acceptance
- **Status:** complete
- Preserve raw/recovered/quarantine and existing immutable snapshots; do not load full source into online SQL or present expanded rows as events. Reuse installed PyArrow26.0.1 after official-documentation checks, no new dependency unless needed.

Phase19 COMPLETE（2026-11-17）：1.12.0独立全量Parquet分析层已交付。分析版本pq1-8ebbb4d99aca5eff7ffef7c0，manifest SHA256 2fe2429b9ca8477de224ff59079bfc8cea6e61fbbf85746f725eeb05054a4e70。4083546恢复展开行→649090清洗事件+3434430重复展开贡献+26冲突拒绝行（3事件）；原828结构隔离字节保留。8日期分区、23成员331070255字节，最大批次11643/事件1872，排序库已删除。独立核对全部展开字段、全量事件键唯一、当前94386cohort全部字段；4种API筛选及两库结果完全一致。253后端通过/1平台跳过、72前端、41脚本、17启动/12停止、实际known分母变异、最终构建和浏览器通过；视口已恢复。451文件664094225字节清单 da6836abc6ae791631eef7c20401259c5776de088d22ddadbc956c1379e7b855 通过19在线/3离线/13MySQL验收；1.11清单保留。两库七表和旧93项产物保持。最终证明 docs/parquet-release-verification.json SHA256 cd1d0c1e918dd986d48720a2033954ee48e990b5c592406331f48263ea78a2cf。8000/8011均为1.12.0。无在线全量导入、旧训练或排名推理。下一独立阶段可考虑一个可复核内容/深度基线及冷启动协议，不能沿用旧分母声称提升。

## Phase 20: Frozen content baseline and low-history diagnostic
- [x] Preserve accepted1.12 inventory and seven-table checkpoint; inspect available runtime/data
- [x] Freeze train-only character TF-IDF/content-profile recipe and separate low-history evaluation denominator
- [x] Implement immutable model/evidence, meaningful tests and readonly UI/API; keep all historical math and SQL records
- [x] Fit one bounded deterministic content baseline once, evaluate alongside popularity; independently rebuild vectors/rankings/metrics/paired intervals
- [x] Regression, self-review, browser verification, preservation and reviewed next-version acceptance
- **Status:** complete
- Use the existing94386-event snapshot, train-only titles/tags, complete training catalog and frozen train history. Main comparison keeps the old warm-user protocol; expanded low-history diagnostic uses a distinct fingerprint and discloses cold-item exclusions. No new deep-model claim or retrospective heldout metadata for cold-video scoring. New study lives in a separate immutable content-benchmark directory with CLI execution and readonly UI; original25experiments/5SQLstudies remain unchanged.

Phase20 COMPLETE（2026-11-17）：1.13.0训练期字符TF-IDF内容基线及独立低历史诊断已交付。内容版本ct1-fde16dc20c0b1e5c0dabc545，manifest SHA256 1cf154169c1ed9cfd37be0080c3a77a4851c5e478244b5656b280b1613519816；单次拟合40624候选/12000特征，12成员34309568B。原暖协议488用户/2902目标、低历史518用户/3033目标；准确性差值区间均跨零，无稳定优势；低历史30用户当前零命中，小样本/[0,0]不能说明总体无差异，冷视频仍排除。独立40624文档/12000特征/964画像数值最大误差1.11e−16，并从已独立验证的规范权重严格检查698用户完整目录排名和4122评价行、总体/分组区间。260后端通过1平台跳过/72前端/43脚本/构建/17启动12停止；真实隔离相关掩码变异被捕获。桌面1280与手机390、协议/明细/VK隔离/两库/报告/ZIP接口SHA/无控制台错误通过，视口恢复。481文件698630349B清单 a456472e6e15ca713c7bed4ecf755b2ba3dd2bb30516c05eb61c713fb956db35，19在线/3离线/13MySQL只读验收通过，1.12清单保留。两库七表、旧93模型/研究/版本及24Parquet文件不变；没有旧模型重训、在线全量导入或SQL实验/研究新增。旧8011记录PID被WPS复用，原归属门禁正常拒绝；只归档过期JSON后由原启动器启动，没有终止WPS或动3306。最终证明 docs/content-release-verification.json SHA256 87e0ddccf9457503d6335f99917608bf21b188157a12b790a526358de874a753。8000/8011均1.13.0。内容产物需在七表备份之外单独备份；原handoff历史文档保持，新入口README与docs/content-guide.md。

## Phase 21: UI design alternatives for user selection
- [x] Research primary product/design references and record inspiration with links
- [x] Design three distinct layouts using the same frozen PulseLens research data
- [x] Build interactive previews, inspect desktop/mobile and preserve accepted1.13 inventory
- [x] Deliver alternatives and let the user select before implementing a production redesign
- **Status:** complete
- Scope is design research and concrete reviewable previews. Keep all production source, dist, baseline and data intact while selection is pending. No new training, imports or external data uploads.
- Tool note: Firecrawl CLI is absent; use built-in web search rather than installing tools. No Git repository, as established in previous phases; do not repeat Git diagnostics.

Phase21 COMPLETE（2026-11-17）：用户要求先做多个UI预览由其选定。已检索Linear2026/Insights、Grafana实践、IBM Carbon第一方页面，设计说明docs/ui-design-options.md。交互预览位于线程可视化目录pulselens-ui-directions.html（3方案：清透工作台/深色研究台/蓝白叙事），共享真实7天94386事件、1000用户和原内容研究暖488/低历史518数据；提供概览/实验室、趋势指标、协议、摘要和方案切换。1100桌面、390/320手机实际浏览器无横向页面溢出，表格容器内滚动、无控制台错误；4张效果图保存docs/ui-*-desktop.jpg与ui-story-mobile.jpg，视口恢复、临时tab与8774服务已关闭。Node语法/数据检查、原481文件全哈希与3项离线验收通过；1.13清单和生产源/dist均未变。docs/ui-preview-verification.json记录验证。额外renderer --check因GBK/参数组合/python3缺失无法使用，已以Node语法检查和浏览器实测替代，未计作通过。等待用户选方案或组合后再开始正式UI改造；不自动替用户选主题。

## Phase 22: Combined clear workspace and dark research UI
- [x] Preserve accepted1.13 inventory, immutable artifacts and both seven-table states
- [x] Freeze combined UI tokens/layout; implement production shell, typography, chart themes and research hierarchy
- [x] Build/test and review; verify all seven pages, both themes, mobile, keyboard and source boundaries
- [x] Freeze reviewed1.14 inventory, complete SQLite/MySQL acceptance and preservation evidence
- **Status:** complete
- User explicitly selected combining the clear-workspace and dark-research strengths. Implement one coherent interface with light/dark modes; preserve all existing functionality and research semantics. No imports, model fits or new studies. No subagents requested.

Phase22 COMPLETE（2026-11-17）：用户选定“结合清透工作台和深色研究台的优点”，已应用至1.14.0正式七页。196px文字导航、浅青绿/深冷蓝双主题、连续指标和紧凑反馈带、正文14/表格13/辅助至少12px、图表显式配色适配、内容结果与方法分母并列。手机导航inert/aria-hidden、焦点循环/Esc返回、跨桌面断点退出、页面切换回顶部；原API与主题存储保持。320处旧字号机械提升，6旧SFC脚本模板不变、3旧CSS仅字体下限变化；37后端模块除main版本/能力外不变。76前端（4新增外观/原始数据保留）、260后端通过1平台跳过、43脚本、17启动12停止、实际颜色适配隔离变异捕获、最终构建通过；无新依赖。最终assets index-CL78IWa9.js/index-CzWvyQoG.css，Vue/ECharts vendor不变。浏览器22unique组合（7light1440/7dark1440/7light320/light390研究）+dark390、1280初检、双数据库、抽屉/导航焦点、空筛选恢复、展示/趋势、VK隔离通过，无控制台错误/整页横向溢出，视口恢复、初始浅色偏好恢复；Tab5保留工作台。暖488/2902、低历史518/3033及负结果限制保持。两库七表及130旧不可变项（93旧模型/研究/版本+24Parquet+13内容）全哈希不变，无导入/训练/排名推理/SQL研究新增。初始494候选保留，显式补入活跃frontend/DESIGN.md后495文件699100251B清单 dc24ab8462bd63b262f3da13067dafa8202c184dea82624503cb08f7a7a61d34 通过19在线/3离线/13MySQL只读验收；旧1.13档案a456472e6e15ca713c7bed4ecf755b2ba3dd2bb30516c05eb61c713fb956db35保留。最终证明 docs/workspace-ui-release-verification.json SHA256 fd2348db5bb96e2049a689e4bf08dd4d95257894345889740b710412356ca15f。8000/8011均健康1.14.0；入口与维护见docs/workspace-ui-guide.md及更新的FRONTEND_UI_MAP.md。当前授权UI合并任务完成，无待确认动作。

## Phase 23: Filter contrast and VK user profiles
- **Status:** complete (2026-11-18), local release 1.14.1.
- Global filters use themed option surfaces and desktop native customizable pickers with OS fallback. Official-week label has 12px clearance, including at 390px. Verified both open dark menus, click selection of week_00, reset, and light theme. Captured docs/vk-week-picker-dark.jpg and docs/dataset-picker-dark.jpg.
- VK detail now groups full filtered history by observed original video duration and adds anonymous author ID to the ordered official weeks. Independent SQLite counts for user 572292 match both live APIs: all 473 events [145,125,135,68], week 26 has 15 [5,2,6,2]. ShortVideo user 6398 still shows 游戏235/影视和短剧201. Captured docs/vk-profile-dark.jpg, browser errors 0 and viewport/preference restored.
- Sources independently checked: deepvk VK-LSVD Hugging Face item fields, KuaiRec 2.0 Zenodo 18164998 and KuaiRand-Pure metadata Zenodo 18159199. Both candidates recorded in docs/vk-dataset-guide.md. Search only requested, no download or import.
- 261 backend pass/1 platform skip, 76 frontend pass and build, 17 launcher, 19 live SQLite/3 offline/13 MySQL. 499-file acceptance digest 132c28634cdc32178776f4f1258f2fc9af92c672155a689c0a0d405f8e60fc26. Both seven-table states and 130 historical artifacts preserved. Evidence .runtime/vk-profile-release-verification.json, old baseline .runtime/release-baseline-1.14-accepted.json. Browser locator ran before async user listing was ready and was corrected by reading fresh state. An exploratory API assertion expected the entire all-weeks sample history to be one week and was replaced by independent SQL counts and descending-week checks.

## Phase 24: KuaiRand-Pure
- [x] Verify the supplied release files and publish a bounded, reproducible user cohort.
- [x] Integrate the data source into analysis, behavior history, data management and reports.
- [x] Verify coverage, source isolation, existing tests and the browser workflow.
- **Status:** complete (2026-11-18), local release 1.15.0 on the default SQLite workspace.

## Phase 25: KuaiRand exposure analysis
- [x] Carry the exposure policy through all filtered analysis and exports.
- [x] Show the two policy groups with direct denominators and observation dates.
- [x] Verify against preserved SQLite rows, regression tests and desktop/mobile browser.
- **Status:** complete (2026-11-18), local release 1.16.0 on the default SQLite workspace.

## Phase 26: Shared exposure dates and daily comparison
- [x] Add a shared observation window and a daily exposure time series with explicit denominators.
- [x] Add date alignment, metric switching, and daily comparison export.
- [x] Verify missing days, source isolation, and the production browser workflow.
- **Status:** complete (2026-11-18), local release 1.17.0 on the default SQLite workspace.

## Phase 27: KuaiRand randomized exposure ranking
- [x] Freeze an independent time split, candidate policy, and two training-only baselines.
- [x] Evaluate the active snapshot, publish reproducible evidence, and show it in the lab.
- [x] Check scores independently, verify the browser and preserve existing database tables.
- **Status:** complete (2026-11-19), local release 1.18.0 on the default SQLite workspace.

## Phase 28: KuaiRand training-history diagnostics
- [x] Derive history groups from the registered training snapshot and the frozen two-model evaluation.
- [x] Show both ranking metrics and paired differences by history group, with an auditable per-user export.
- [x] Reconcile group denominators and scores independently and verify the browser flow.
- Fixed groups are 2–9, 10–29 and 30+ distinct training exposures. Group diagnostics are exploratory.
- **Status:** complete (2026-11-19), local release 1.19.0 on the default SQLite workspace.

## Phase 29: KuaiRand report center
- [x] Assemble an HTML report and portable evidence package from the existing ranking and history results.
- [x] Add the report entry to the KuaiRand report center.
- [x] Verify report totals, provenance, exports and the browser flow.
- **Status:** complete (2026-11-19), local release 1.20.0 on the default SQLite workspace.

## Phase 30: Dataset-specific workspace links
- [x] Keep the source in navigation, direct links, and browser history.
- [x] Link the KuaiRand report, results and source and update the demo guide.
- [x] Verify source isolation, navigation, and the release baseline.
- **Status:** complete (2026-11-21), local release 1.21.0 on the default SQLite workspace.
