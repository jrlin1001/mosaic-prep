"""Verify the paired T4 evidence and stage the downloadable release assets."""
from pathlib import Path
from zipfile import ZipFile
import hashlib,json,csv,io,sys
from collections import Counter
import shutil

base = Path(__file__).resolve().parent
root = base.parent
dest = Path(sys.argv[1])
dest.mkdir(parents=True, exist_ok=True)
meta = json.loads((base/'v2.2.0.json').read_bytes())
p = dest/'Mosaic_Prep_2.2.0_GPU_Results.zip'
with p.open('wb') as out:
    for i in range(1, 14):
        out.write((base/'colab-v2.2.0'/f'{p.name}.{i:03d}').read_bytes())
for path, key in [(p,'benchmark'), (root/'notebooks/Mosaic_Prep_2.2.0_Exemplar002.ipynb','notebook'),
                  (root/'docs/assets/Mosaic_Prep_2.2.0_Demo.mp4','demo')]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == meta[key+'_sha256'], key
    if path != p:
        shutil.copyfile(path, dest/path.name)
    (dest/(path.name+'.sha256')).write_text(f'{digest}  {path.name}\n')
z=ZipFile(p)
assert z.testzip() is None
assert len(z.namelist())==len(set(z.namelist()))
def js(path):return json.loads(z.read(path+'.json'))
def csvrows(path):return list(csv.DictReader(io.StringIO(z.read(path+'.csv').decode('utf8'))))
r=js('result')
assert r['sources']=={'v21':'7e879a753f00e38ec4a677ba83b92774b3032052','v22':'76927ab96d69f78c84f72a14a6e5a1721bcdc407'}
planes={}
masks={}
assert meta["commit"] == r["sources"]["v22"] and "Tesla T4" in r["gpu"]
for v,sha in r['sources'].items():
    key=v+'/out/'
    assert js(key+'hardware')['revision']==sha
    val=js(key+'validation')
    rows=csvrows(key+'checks')
    assert val==r['validation'][v] and val['shape'][0]==len(rows)==40
    assert val['diff_pixels']==sum(int(a['mismatched_pixels']) for a in rows)==0
    assert len(set(a['channel'] for a in rows))==40
    assert val['measurements']==40*val['nuclei']==sum(int(a['n']) for a in rows)
    assert val['max_error']==max(float(a['max_error']) for a in rows)<1e-6
    planes[v]=[a['sha256'] for a in rows]
    assert len(csvrows(key+'dna'))==288
    cycles=csvrows(key+'rotation')
    assert len(cycles)==10 and sum(int(a['fields']) for a in cycles)==300
    print(v,'rotation',Counter(a['status'] for a in cycles),'predicted',sum(int(a['predicted']) for a in cycles))
    cell=key+'project/Cells-Exemplar002/'
    m=js(cell+'measurements')
    s=js(cell+'segmentation')
    assert m['reduction']['device']=='cuda' and m['reduction']['batches']>0 and s['cuda_forward_batches']>0
    assert hashlib.sha256(z.read(cell+'cells.csv')).hexdigest()==m['table_sha256']
    lab=z.read(cell+'labels.tif')
    assert s['mask_sha256']==m['mask_sha256']==hashlib.sha256(lab).hexdigest()
    assert s['count']==val['nuclei']==43083
    masks[v]=s['mask_sha256']
    for stage in ['assembly','segmentation','measurement','export','verify']+([] if v=='v21' else list(r['v22_extra_s'])):
        a=js(key+stage)
        assert a['exit']==0 and a['wall_s']>0
        assert a['wall_s']==r['timings_s'][v].get(stage,r['v22_extra_s'].get(stage))
assert sum(a==b for a,b in zip(*planes.values()))==r['matched_planes']
assert len(set(masks.values()))==1 and r['dice']==1 and r['matched_planes']==40
q=js('v22/out/GeneralQC/summary')
assert len(q['channels'])==40 and len(q['cycles'])==10
assert q['cells']['count']==r['validation']['v22']['nuclei']==q['cells']['table']['rows']
assert r['seams']['blank_refused'] and r['seams']['control_dx']==-4
seams=csvrows('v22/out/GeneralQC/seams')
assert len(seams)==r['seams']['pairs']==q['pair_count']
print('seam findings',Counter(a['reason'] or 'aligned' for a in seams))
levels=csvrows('v22/out/levels')
assert len(set((x['channel'],x['level']) for x in levels))==len(levels)==200
assert all(int(a['tiff_diff'])==int(a['zarr_diff'])==0 for a in levels)
assert r['seams']['native']=='verification rejected'
for name in ['result.json','comparison.csv','srcv22/exemplar-002-sha256.json',
             'v22/out/checks.csv','v22/out/levels.csv','v22/out/rotation.csv',
             'v22/out/GeneralQC/channels.csv','v22/out/GeneralQC/cycles.csv','v22/out/GeneralQC/seams.csv']:
    assert z.read(name)==(root/'validation/v22'/Path(name).name).read_bytes(), name
print('Verified T4 runs, QC records, multiscale checks, notebook and MP4.')
