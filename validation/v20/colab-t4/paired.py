
import sys,os,inspect,time,json,platform
from pathlib import Path
sys.path.insert(0,os.getcwd())
import validation.v20.check_cuda as v
v.cv2.setNumThreads(1)
v.torch.set_num_threads(1)
root=Path(sys.argv[1])
fixtures=root/'results/fixtures'
# Enable all 24 CPU slides instead of the 4-slide smoke test. Keep validation and app unchanged.
source=inspect.getsource(v.queue)
assert 'pilot = paired and device == "cpu"' in source
exec(source.replace('pilot = paired and device == "cpu"','pilot = False'),vars(v))
raw_run=v.batch.run
records=[]
def measured(*a,**kw):
    if a[0] is None: return raw_run(*a,**kw)
    if device=='cuda': v.torch.cuda.synchronize()
    start=time.perf_counter()
    s=raw_run(*a,**kw)
    if device=='cuda': v.torch.cuda.synchronize()
    elapsed=time.perf_counter()-start
    assert all(i['done']==i['steps'] and not i['skipped'] for i in s['slides'])
    row.update(seconds=round(elapsed,6),slides=len(s['slides']),peak_parallel=s['peak_parallel'])
    return s
v.batch.run=measured
v.torch.cuda.init()
for i,device in enumerate(['cpu','cuda','cuda','cpu']):
    for name in (['Batch24','Mosaic_Quick50'] if i%2==0 else ['Mosaic_Quick50','Batch24']):
        row=dict(order=i,device=device,dataset=name)
        print('Processing',row,flush=True)
        out=root/('paired-'+str(i)+'-'+name)
        stats=v.queue(fixtures/name,out,device,name=='Batch24')
        assert stats['slides']==row['slides']==(24 if name=='Batch24' else 50)
        row.update(stats)
        records.append(row)
        (root/'paired.json').write_text(json.dumps(records,indent=2))
        print('Validated',name,device,row['slides'],row['seconds'],'s',flush=True)
