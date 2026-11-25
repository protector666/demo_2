"""Controlled training-label BPR ablations under unchanged ranking targets."""
from __future__ import annotations

import argparse
import io
import json
import math
import platform
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT/'backend'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from research.bpr import BPRMatrixFactorization
from research.duration_calibration import VARIANTS, training_labels, retained_history_diagnostics
from research.run_bpr import DEFAULT_CONFIGS, DEFAULT_CHECKPOINTS

LABELS = {'duration': '时长校准', 'multi': '多行为', 'combined': '时长校准＋多行为'}


def select_ablation(plan, mask, seed, *, configs=None, checkpoints=DEFAULT_CHECKPOINTS,
                    cancel_check=None, progress=None):
    from app.evaluation import evaluate_rankings
    configs = list(DEFAULT_CONFIGS if configs is None else configs)
    checkpoints = tuple(sorted(set(checkpoints)))
    if not configs or len(configs)>8 or not checkpoints or not 1<=checkpoints[0]<=checkpoints[-1]<=100:
        raise ValueError('Ablation search needs 1..8 configs and checkpoints within 1..100 epochs')
    if not plan.users['valid']:
        raise ValueError('Ablation parameter selection requires eligible validation users')
    trials, best_key, best = [], None, None
    for trial_index, config in enumerate(configs):
        model = BPRMatrixFactorization(plan.train, plan.catalog, mask, seed=seed, **config)
        model.cancel_check = cancel_check
        for epoch in range(1, checkpoints[-1]+1):
            loss = model.train_epoch(cancel_check)
            if epoch not in checkpoints:
                continue
            validation = evaluate_rankings(plan, model, split='valid', bootstrap_samples=0, cancel_check=cancel_check)
            metrics = validation['metrics']
            key = (metrics['ndcg'],metrics['recall'],-config['factors'],-epoch,-config['regularization'],-trial_index)
            trials.append({'config':{**model.config,'epochs':epoch},'validation_metrics':metrics,
                           'training_loss':loss,'training_positive_pairs':len(model.pairs),
                           'optimizer_triplet_updates':len(model.pairs)*epoch,
                           'optimizer_batch_updates':math.ceil(len(model.pairs)/model.config['batch_size'])*epoch})
            if best_key is None or key>best_key:
                best_key, best = key, (model.config.copy(),model.state(),model.losses.copy(),epoch)
            if progress:
                progress({'trial':trial_index+1,'trials':len(configs),'epoch':epoch,
                          'validation_ndcg':metrics['ndcg'],'validation_recall':metrics['recall']})
    config,state,losses,epochs = best
    selected = BPRMatrixFactorization(plan.train,plan.catalog,mask,**config)
    selected.restore(state)
    selected.epochs, selected.losses, selected.cancel_check = epochs,losses[:epochs],cancel_check
    return selected, {'method':'highest validation macro NDCG@K, then Recall@K; same tie rules as raw BPR',
                      'selected':{**selected.config,'epochs':epochs},'trials':trials,'search_configs':configs,
                      'epoch_checkpoints':list(checkpoints),'validation_checkpoints':len(trials),
                      'test_used_for_selection':False,
                      'budget_caveat':'same model grid and epochs, but label count changes triplet updates; no matched-count causal control'}


def execute_ablation(frame,dataset,top_k,seed,variant,cancel_check=None,*,configs=None,
                     checkpoints=DEFAULT_CHECKPOINTS,progress=None):
    from app.evaluation import prepare_protocol,evaluate_rankings
    from app.recommendation import construct_result
    if variant not in VARIANTS:
        raise ValueError('Ablation variant must be duration, multi or combined')
    started = time.perf_counter()
    if cancel_check:
        cancel_check()
    # The raw full frame fixes all evaluation labels, users, candidates and masks.
    plan = prepare_protocol(frame,dataset,top_k=top_k,seed=seed)
    if not plan.users['test']:
        raise ValueError('Ablation requires eligible test users under the unchanged raw protocol')
    mask,label_evidence,calibrator = training_labels(plan.train,variant)
    model,selection = select_ablation(plan,mask,seed,configs=configs,checkpoints=checkpoints,
                                      cancel_check=cancel_check,progress=progress)
    validation = evaluate_rankings(plan,model,split='valid',cancel_check=cancel_check)
    test = evaluate_rankings(plan,model,split='test',cancel_check=cancel_check)
    label_evidence['retained_history'] = retained_history_diagnostics(plan,mask)
    label_evidence['optimizer_triplet_updates'] = len(model.pairs)*model.epochs
    label_evidence['optimizer_batch_updates'] = math.ceil(len(model.pairs)/model.config['batch_size'])*model.epochs
    training = {'implementation':'local NumPy BPR matrix factorization; controlled training-label ablation',
                'ablation':label_evidence,'selection':selection,'training_positive_pairs':len(model.pairs),
                'negative_sampling':'uniform train-exposure catalog draws excluding all user train exposures',
                'negative_label_caveat':'unobserved candidates are a learning assumption, not verified dislikes',
                'training_loss_by_epoch':model.losses,
                'history_policy':'training only; validation/test targets and all evaluation users remain raw and fixed',
                'environment':{'python':platform.python_version(),'numpy':np.__version__}}
    result = construct_result(plan,dataset,'bpr',seed,started,validation,test,training_config=training,
        logs=[f'训练标签消融：{LABELS[variant]}；原始评价目标、用户及候选保持不变。',
              'q=.75事前固定，分桶和ECDF只用训练数据；所有参数/轮数只读验证成绩。',
              '多行为仅加入明确已知正反馈，不把未知当否定，也未静默删除显式负反馈。',
              '相同网格和轮数不等于相同梯度更新量；本研究没有匹配正例数量的因果对照。'])
    result['config']['ablation_variant'] = variant
    result['config']['train_positive_rows_scope'] = 'raw fixed evaluation relevance; actual training labels are training_positive_rows'
    result['config']['training_positive_rows'] = int(mask.sum())
    result['config']['training_positive_pairs'] = len(model.pairs)
    result['name'] = f'BPR-MF · {LABELS[variant]} · Top {top_k}'
    archive = io.BytesIO()
    np.savez_compressed(archive,users=np.asarray(model.users),items=np.asarray(model.catalog),
                        **model.state(),epochs=np.asarray(model.epochs),losses=np.asarray(model.losses))
    result['_model_artifacts'] = {'model.npz':archive.getvalue(),'calibration.npz':calibrator.archive()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variant',choices=VARIANTS,required=True)
    parser.add_argument('--dataset-id',choices=['shortvideo','vk_lsvd'],default='shortvideo')
    parser.add_argument('--top-k',type=int,default=10,choices=[5,10,20])
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--persist',action='store_true')
    args = parser.parse_args()
    from app import pipeline,storage
    from app.recommendation import persist_result
    engine = storage.make_engine()
    try:
        dataset = storage.get_dataset(engine,args.dataset_id)
        current = next((item for item in pipeline.list_versions(engine,args.dataset_id) if item['version']==dataset['version']),None)
        if current is None:
            raise ValueError('Current dataset has no immutable snapshot evidence')
        dataset['snapshot_sha256'] = current['snapshot_sha256']
        frame = storage.read_behaviors(engine,args.dataset_id)
        result = execute_ablation(frame,dataset,args.top_k,args.seed,args.variant,
            progress=lambda value: print(json.dumps(value),flush=True))
        if args.persist:
            public = persist_result(engine,result)
        else:
            public = {key:value for key,value in result.items() if not key.startswith('_')}
        output = args.output or ROOT/f'research/outputs/ablation-{args.variant}-seed{args.seed}.json'
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(public,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
        if not args.persist:
            for name,data in result['_model_artifacts'].items():
                output.with_name(output.stem+'-'+name).write_bytes(data)
        print(json.dumps({'status':public['status'],'id':public['id'],'variant':args.variant,'seed':args.seed,
                          'metrics':public['metrics'],'output':str(output)},ensure_ascii=False),flush=True)
    finally:
        engine.dispose()


if __name__=='__main__':
    main()
