"""Verify the matched Mosaic Prep benchmark before creating its compact analysis."""
import csv, io, json, math, statistics, sys, hashlib, zipfile
from pathlib import Path
p=Path(sys.argv[1])
z=zipfile.ZipFile(p)
assert z.testzip() is None
print('SHA256',hashlib.sha256(p.read_bytes()).hexdigest())
if len(sys.argv)>2: assert hashlib.sha256(p.read_bytes()).hexdigest()==sys.argv[2]
def read(name):return json.loads(z.read(name))
def tab(name):return list(csv.DictReader(io.StringIO(z.read(name).decode())))
summ=read('exemplar/summary.json')
gpu=read('gpu_check.json')
red=read('exemplar/reduction.json')
records=read('paired.json')
qc=read('qc_flags.json')
print(gpu)
assert gpu['passed'] and gpu['cuda_validated'] and gpu['device']=='cuda'
assert gpu['source']==summ['hardware']['source']=='f17c4bdc7b18cef2bcd83d86a74d0caaf660b1ee'
assert summ['hardware']['gpu']=='Tesla T4'
print(summ)
print(red)
for d in ['cpu','cuda']:
    r,s,q=[summ[k+'_'+d] for k in ['registration','segment','quant']]
    assert r['fields']==270 and s['count']==q['objects'] and s['model_device'].split(':')[0]==q['device']==d
    assert q['channels']==40 and math.isclose(sum(x['seconds'] for x in [r,s,q]),summ['totals'][d])
    if d=='cuda':assert s['cuda_forward_batches']>0 and q['max_batch_channels']>1 and r['max_batch']>1
assert all(summ['segment_cuda'][k]==summ['segment_cpu'][k] for k in ['normalization','weights_sha256'])
m=summ['mask_comparison']
assert math.isclose(m['instance_f1'],2*m['matched_iou_gt_half']/(summ['segment_cpu']['count']+summ['segment_cuda']['count']))
assert red['different']==0 and red['means']==summ['shared_mask']['means']==summ['segment_cpu']['count']*40
means=tab('exemplar/markers.csv')
fields=tab('exemplar/fields.csv')
assert len(means)==40 and len(fields)==270
assert len(set((x['cycle'],x['field']) for x in fields))==270
assert sum(int(x['identical']) for x in means)==summ['shared_mask']['exact']
for label,fn in [('mean_abs',statistics.mean),('max_abs',max)]: assert math.isclose(fn(float(x[label]) for x in means),summ['shared_mask'][label])
assert math.isclose(max(float(x['max_axis_px']) for x in fields),summ['positions']['max_axis_px'])
assert len(records)==8
out=[['Workload','Time statistic','CPU seconds','T4 seconds','CPU seconds / T4 seconds','Change in elapsed time using T4 (%)']]
def append(task,cpu,cuda,method):
    a,b=statistics.mean(cpu),statistics.mean(cuda)
    row=[task,method,round(a,6),round(b,6),round(a/b,6),round(100*(b/a-1),3)]
    out.append(row)
    print(row,cpu,cuda)
for key,label in [('registration','Exemplar-002 • Registration'),('segment','Exemplar-002 • Cellpose'),('quant','Exemplar-002 • Quantification')]:
    append(label,[summ[key+'_cpu']['seconds']],[summ[key+'_cuda']['seconds']],'One pass')
    assert math.isclose(summ[key+'_speedup'],summ[key+'_cpu']['seconds']/summ[key+'_cuda']['seconds'])
append('Exemplar-002 • Three-stage total',[summ['totals']['cpu']],[summ['totals']['cuda']],'Sum of three stages')
for key,n,st,qty in [('Batch24',24,144,79936),('Mosaic_Quick50',50,150,400)]:
    rows=[r for r in records if r['dataset']==key]
    assert [r['device'] for r in rows]==['cpu','cuda','cuda','cpu']
    checks=qc[key]
    assert len(checks)==4 and all(len(x)==n for x in checks)
    print(key,'QC disagreements:',[s for s in checks[0] if any(x[s]!=checks[0][s] for x in checks[1:])])
    for r in rows:
        assert r['slides']==n and r['peak_parallel']==1 and r['reused_stages']==st and r['means_checked']==qty and not r['pilot']
        if r['device']=='cuda':assert r['cuda_reduction_batches']>0
        if n==24:
            assert r['qc_targets']==6 and r['objects']==9992 and r['labels_preserved'] and r['max_abs_mean_error']<1e-8
        else:assert r['planes_checked']==100 and len(r['clipping'])==5
    append(key.replace('Mosaic_',''),*[ [r['seconds'] for r in rows if r['device']==d] for d in ('cpu','cuda') ],'Mean of two fresh queues')
    if n==24:print('H&E worst',max(r['he_max_error_px'] for r in rows),'mean difference max',max(r['max_abs_mean_error'] for r in rows))
with (Path(__file__).parent/'timings.csv').open('w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows(out)
print('Verified full numerical records, cross-device step timings, and all queue checks')
