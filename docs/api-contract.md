# PulseLens API contract

Local FastAPI on 127.0.0.1:8000. Vue/Vite dev proxy /api to backend. JSON uses snake_case. Every analysis route takes dataset_id (default shortvideo), start/end optional ISO date, category optional category name, completion_threshold optional float 0.5..1 default 0.9. Errors use FastAPI detail string. Numerical rates are 0..1; durations seconds. No artificial statistics or fabricated model results.

GET /api/health -> {status, database, version}

GET /api/datasets -> [{id,name,status,source,rows,users,items,version,time_granularity,capabilities:{watch_time,like,comment,forward,click,category},quality:{raw_rows,clean_rows,duplicates,invalid_rows,missing_fields},description}]. shortvideo actual imported sample, vk_lsvd unavailable until import. Any synthetic source must explicitly say synthetic.

GET /api/overview -> {dataset:{id,name,version,source,rows,time_granularity},kpis:[{key,label,value,unit,description,numerator,denominator}],trend:[{period,views,effective_rate,completion_rate,like_rate}],categories:[{name,views,effective_rate,completion_rate,like_rate,avg_watch_time}],funnel:[{name,value}],insights:[{title,body,severity}],filters:{start,end,categories},total_rows}. KPI keys views,users,effective_rate,completion_rate,avg_watch_time,like_rate. Only supported metrics; click_rate should null/unavailable unless verified semantics. Empty unavailable dataset is handled with 404/409 detail.

GET /api/behaviors?page=1&page_size=20&q= -> {items:[{id,user_id,video_id,category,watch_time,duration,watch_ratio,liked,commented,shared,period,title}],total,page,page_size}

GET /api/users?page=1&page_size=20&q= -> {items:[{user_id,views,avg_watch_time,completion_rate,like_rate,top_category,segment}],total,page,page_size,segments:[{name,value}]}

GET /api/users/{user_id} -> {user_id,views,avg_watch_time,completion_rate,like_rate,categories:[{name,value}],history:[behavior rows]}

GET /api/bias -> {groups:[{name,count,avg_duration,avg_watch_time,completion_rate,like_rate,normalized_watch}],scatter:[{duration,watch_time,watch_ratio}],thresholds:[{threshold,completion_rate}],correlation,notes:[strings]}. Threshold analysis descriptive, not causal.

GET /api/metrics -> [{key,name,formula,description,required_fields,supported,reason}]

POST /api/import/local {dataset_id:shortvideo,limit:100000} -> {status,dataset_id,raw_rows,clean_rows,duplicates,invalid_rows,message}. Import actual supplied file; bound limit 100..1000000, default 100000. Read-only source. POST /api/import/upload multipart file + dataset_id (shortvideo|vk_lsvd), limit optional. CSV canonical aliases or VK parquet; validate required identifiers and watch_time/duration support.

GET /api/experiments?dataset_id= -> [{id,name,algorithm,dataset_id,status,config,metrics:{recall,ndcg,coverage},created_at,duration_seconds,protocol,logs}]

POST /api/experiments {dataset_id,algorithm:popularity|itemknn,top_k:10,seed:42} -> experiment as above. Run real chronological evaluation, excluded seen items, held-out last novel interaction; all candidates. Store config, dataset version and protocol. 422 if unsupported model; do not fake SASRec/LightGCN.

GET /api/recommendations?dataset_id=&user_id=&top_k= -> {user_id,algorithm,items:[{video_id,category,title,score,reason}]}. Actual popularity/ItemKNN using only train history.

GET /api/reports/export?dataset_id=&kind=overview|behaviors|experiments&format=csv|xlsx -> attachment with applied filters, metric definitions, source version; formula-safe cells.

GET /api/reports -> [{id,name,kind,dataset_id,created_at,row_count}]

Frontend pages: overview, data, behaviors, users, experiments, bias, reports; metric definition drawer. Global dataset/date/category filters and dark/presentation modes. Explicit sample source badge and unavailable-source empty state.
