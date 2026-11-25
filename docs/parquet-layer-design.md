# Parquet 分析层配方与边界（实施前设计）

配方 `shortvideo-parquet-v1`；复用已安装 PyArrow26.0.1，不引入 DuckDB/Polars。官方参考：[分块CSV](https://arrow.apache.org/docs/python/csv.html)、[批次扫描和过滤](https://arrow.apache.org/docs/python/dataset.html)、[ParquetWriter](https://arrow.apache.org/docs/python/generated/pyarrow.parquet.ParquetWriter.html)。现有CSV读取仍用标准库及已有pandas规范化，以保持历史缺失值语义。

三个单位分别保存：恢复展开行（原始字段按字符串无损保存，附恢复记录号和原件行号/字节位置）；完整事件（复用已有normalize/merge，按user/video/epoch合并）；新增清洗拒绝定位（引用恢复记录/原件行号）及原恢复隔离828行的原字节副本。原始物理行、展开行、事件、在线cohort绝不互换。

先分块读取恢复CSV并写展开Parquet，同时只在新分析临时目录建立可丢弃SQLite排序索引。外部排序后保持同一事件的全部记录处于一个规范化批次，以免跨块冲突或多标签丢失。排序索引不属于在线数据库。默认规范化批次10000行，单事件上限50000行；超界拒绝整个构建，不截断事件。SQLite缓存32MiB、临时排序落盘；Parquet同时打开写入器上限16个。成功后删除本构建临时SQLite单文件，原数据不改。

分区使用曝光epoch按Asia/Shanghai（UTC+08:00）派生的日期，保留raw_p_date/raw_p_hour及冲突标记；展开层保留原p_date/p_hour，不静默纠正。未知epoch不能生成伪时间；拒绝记录单独保留。来源清单固定原件、恢复CSV、恢复manifest、隔离原件和分类字典的SHA256；配方、schema、依赖版本、实际执行源码副本与哈希一并冻结。完成前再次检查输入和源码未变；只发布新的不可变目录，不覆盖现有版本。

查询只读Parquet，在日期/主分类/用户集合上过滤后逐批聚合，返回事件总量、反馈已知/未知分母及根分类1/m统计。根分类沿用1.11的聚合与未知桶定义。精确不同用户/视频集合有显式上限，超预算报错，不悄悄抽样。查询不向在线库导入数据，也不改变当前研究快照。

验收先用可控fixture覆盖非相邻重复、块边界反馈冲突/坏标题、缺失反馈、源定位、时区、原始小时冲突、空查询、失败不发布和拒绝覆盖，再实际构建全部恢复来源。独立脚本逐事件对照当前cohort的CSV与Parquet，核对所有字段和筛选统计，再发布更大范围的统计结果。全量事件数以真实构建为准，不直接把649093暂定键当清洗完成事件数。

页面只提供只读状态与查询；全量构建是明确的CLI操作，没有训练按钮或自动在线导入。该层提供可追溯离线分析，不提供真实CTR、上游真值认证或新的推荐收益结论。
