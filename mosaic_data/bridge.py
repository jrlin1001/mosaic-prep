"""Mosaic Data. Local-only UI and language-independent session API."""
import argparse
import csv
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

import writeback

ROOT = Path(__file__).resolve().parent
VERSION = '1.8.1'
TABLE_LIMIT = writeback.TABLE_LIMIT
ROLES = ('story', 'mask', 'nuclei', 'table')
PREVIEW_GATE = dict(marker='CD45', threshold=1500)
ASSETS = {name: ROOT / 'src' / name for name in (
    'index.html', 'app.js', 'data.js', 'gates.js', 'overlay.js', 'overview.js', 'density.js', 'mask-reader.js',
    'sources.js', 'contrast.js', 'contrast.css', 'hover.js', 'hover.css', 'plot-nav.css',
    'compare.js', 'compare-stats.js', 'compare.css', 'annotations.js', 'annotations.css',
    'qc-math.js', 'qc.js', 'qc.css', 'gallery.js', 'gallery.css',
    'image-stats.js', 'image-survey.js', 'image-report.js', 'image-qc.js', 'image-qc.css',
    'pdf-writer.js', 'image-pdf.js',
    'roi-story.js', 'roi-exchange.js', 'roi-geometry.js',
    'join.js', 'join.css', 'roi.js', 'roi.css', 'embedding.js', 'analysis.css',
    'style.css', '400Regular.woff', '700Bold.woff',
    'workbench.js', 'workbench.css', 'gate-ledger.js', 'gate-book.js', 'gate-records.js', 'manager.js', 'manager.css', 'csv.js', 'gate-math.js',
    'gate-mixture.js', 'gate-analysis.js', 'gate-compare.js')}
ASSETS['Exemplar-001-rois.geojson'] = ROOT / 'demo' / 'Exemplar-001-rois.geojson'
ASSETS['Exemplar-001-umap.csv'] = ROOT / 'demo' / 'Exemplar-001-umap.csv'
ASSETS['codecs.js'] = ROOT / 'vendor/mosaic/codecs.js'


def sample(small=False, synthetic=False):
    base = ROOT / 'demo'
    if synthetic:
        base = base / 'synthetic'
        return dict(story=base / 'story.html', mask=base / 'cell.tif',
                    nuclei=base / 'nuclei.tif', table=base / 'cells.csv')
    return dict(story=base / ('Exemplar-001-4x.html' if small else 'Exemplar-001.html'),
                mask=base / 'cell.ome.tif', nuclei=base / 'nuclei.ome.tif',
                table=base / 'quantification.csv')


def roi_sample():
    files = sample(small=True)
    annotated = ROOT / 'demo' / 'Exemplar-001-4x-ROIs.html'
    if annotated.is_file():
        files['story'] = annotated
    return files


def require(ok, message):
    if not ok:
        raise ValueError(message)


def is_number(n):
    return type(n) in (int, float) and math.isfinite(n)


def bounds(value, integer=False):
    require(isinstance(value, list) and len(value) == 4 and
            all(is_number(x) and (not integer or int(x) == x) for x in value)
            and min(value[2:]) > 0 and (not integer or min(value) >= 0),
            'Expected [x, y, width, height] with positive dimensions.')
    return value


def check_ids(a):
    require(isinstance(a, list) and len(a) <= 2_000_000 and all(
        is_number(n) and int(n) == n and 1 <= n <= 4294967295 for n in a),
        'Pass an array of positive uint32 label IDs.')
    return list(dict.fromkeys(map(int, a)))


def check_gates(value):
    require(isinstance(value, list), 'Expected an array of gate definitions.')
    outputs = set()
    gates = []
    def name(v):
        require(isinstance(v, str) and v.strip(), 'Expected a marker name.')
        return v.strip()
    for item in value:
        require(isinstance(item, dict), 'Expected a gate object.')
        require(type(item.get('replace', False)) == bool, 'replace must be a boolean.')
        if 'pair' in item:
            require(set(item) <= {'pair','replace'} and isinstance(item['pair'], list)
                    and len(item['pair']) == 2, 'Supply two marker names for a double gate.')
            a, b = map(name, item['pair'])
            require(writeback.normal(a) != writeback.normal(b), 'Choose two different markers.')
            output = a + 'p' + b + 'p'
            rule = dict(item, pair=[a, b])
        else:
            require(set(item) <= {'marker','threshold','op','scale','replace'}
                    and {'marker','threshold'} <= set(item), 'A single gate needs a marker and threshold.')
            marker = name(item['marker'])
            require(is_number(item['threshold']), 'Expected a finite numeric threshold.')
            require(item.get('scale','raw') in ('raw','ln','log10','asinh','cycif'), 'Unknown gate scale.')
            require(item.get('op','>') in ('>','>='), 'Unknown gate comparison.')
            if item.get('scale') == 'cycif':
                require(item.get('op','>') == '>', 'CyCIF uses a strict > comparison.')
                require(item['threshold'] <= math.log(sys.float_info.max)
                        and math.exp(item['threshold']) > 0, 'CyCIF threshold out of range.')
            output = marker + 'p'
            rule = dict(item, marker=marker)
        require(writeback.normal(output) not in outputs, 'Duplicate gate output: ' + output)
        outputs.add(writeback.normal(output))
        gates.append(rule)
    return gates


def validate(cmd, report=False):
    require(isinstance(cmd, dict) and cmd, 'Expected a JSON command object.')
    require('ids' not in cmd or 'selectGate' not in cmd,
            'Choose either ids or selectGate in one command.')
    cmd = dict(cmd)
    for k,v in cmd.items():
        if k in ('ids', 'zoomTo'):
            cmd[k] = check_ids(v)
        elif k == 'colorBy':
            require(isinstance(v, str) and len(v) <= 1024, 'Expected a column name.')
        elif k == 'mask':
            require(v in ('cell', 'nucleus'), 'Choose cell or nucleus.')
        elif k == 'mode':
            require(v in ('outline', 'fill', 'both', 'center'), 'Invalid overlay mode.')
        elif k == 'opacity':
            require(is_number(v) and 0 <= v <= 1, 'Opacity must be between 0 and 1.')
        elif k == 'channels':
            require(isinstance(v, list) and all(isinstance(x, str) for x in v), 'Expected channel names.')
        elif k == 'group':
            require(isinstance(v, str) and (report or v.strip()), 'Expected a group name.')
        elif k == 'gates':
            cmd[k] = check_gates(v)
        elif k == 'selectGate':
            match = re.fullmatch(r'(.+)[pP](?:=[01])?', v) if isinstance(v, str) else None
            require(not report and match and match[1].strip(),
                    'Select a gate by output name, for example CD3p or CD3p=0.')
        elif k == 'viewport':
            bounds(v)
        elif k in ('visible', 'imageOnly', 'linkGroup'):
            require(type(v) == bool, 'Expected a boolean.')
        elif k == 'waypoint':
            require(type(v) == int and v >= 0, 'Expected a zero-based waypoint index.')
        else:
            raise ValueError('Unknown command field '+k)
    return cmd


def paths(config):
    result = {}
    for role in ROLES:
        value = config.get(role)
        if not value: continue
        path = Path(value).expanduser().resolve(strict=True)
        require(path.is_file(), 'Expected a file for '+role)
        result[role] = path
    require('story' in result, 'Provide a local image or story.')
    return result


def describe(files):
    return {k: dict(name=p.name, size=p.stat().st_size) for k,p in files.items()}


class Session:
    def __init__(self, config):
        self.files = paths(config)
        self.settings = dict(idColumn=config.get('idColumn') or '', colorBy=config.get('colorBy') or '')
        if self.files == sample(synthetic=True):
            self.settings['synthetic'] = True
        if (self.files.get('table') == sample()['table'] and
                self.files['story'] in (sample()['story'], sample(True)['story'], roi_sample()['story'])):
            self.settings['exemplar'] = True
        if config.get('preview') and self.files == sample(small=True):
            self.settings['demoGate'] = PREVIEW_GATE
        if config.get('bounds'):
            self.settings['bounds'] = bounds(config['bounds'], True)
        table = self.files.get('table')
        if (table and table not in (sample()['table'], sample(synthetic=True)['table'])
                and not config.get('temporaryTable') and not Path(config['table']).expanduser().is_symlink()
                and writeback.eligible(table)):
            self.settings.update(writableCsv=True, csvRevision=writeback.revision(table))
        self.lock = threading.RLock()
        self.updated = None
        self.token = secrets.token_urlsafe(24)
        self.state = dict(version=VERSION, apiVersion=1, revision=0, applied=0, ready=False,
                          error='', ids=[], gates=[], colorBy=self.settings['colorBy'], tableRevision=0)
        self.pending = {}

    def accept(self, cmd):
        # Coalesce independent commands while a tab is loading or in the background.
        state = self.state
        state['revision'] += 1
        state['error'] = ''
        if 'zoomTo' in cmd or 'viewport' in cmd or 'waypoint' in cmd:
            for field in ('zoomTo','viewport','waypoint'):
                self.pending.pop(field,None)
        if 'waypoint' in cmd:
            self.pending.pop('group', None)
        if 'group' in cmd or 'waypoint' in cmd:
            self.pending.pop('channels', None)
        # A one-time selection uses the gate set and measurements it was sent for.
        # Replacing either, or sending explicit IDs, cancels an unconsumed request.
        if 'ids' in cmd or 'gates' in cmd or 'tableRevision' in cmd:
            self.pending.pop('selectGate', None)
        if 'selectGate' in cmd:
            self.pending.pop('ids', None)
        state.update({k:v for k,v in cmd.items() if k not in ('zoomTo', 'selectGate')})
        self.pending.update(cmd)
        return dict(ok=True, revision=state['revision'])

    def post(self, route, data):
        require(isinstance(data,dict), 'Expected a JSON object.')
        if route == 'compose':
            return writeback.compose(data)
        with self.lock:
            if route in ('selection','command'):
                if route == 'selection':
                    require(set(data)=={'ids'}, 'Expected ids.')
                return self.accept(validate(data))
            if route == 'table':
                content = data.get('csv')
                require(isinstance(content,str) and content.strip(), 'Expected UTF-8 CSV data.')
                header = next(csv.reader(io.StringIO(content.lstrip('\ufeff'))), [])
                require(len(header)>0, 'Missing CSV header.')
                self.updated = content.encode('utf-8')
                self.settings.pop('writableCsv', None)
                self.settings.pop('csvRevision', None)
                return self.accept({'tableRevision': self.state['revision']+1})
            if route == 'writeback':
                require(self.settings.get('writableCsv') and self.updated is None,
                        'This table cannot be updated in place. Choose Save As.')
                require(data.get('revision') == self.settings['csvRevision'],
                        'The CSV revision has changed. Reopen the file before saving.')
                try:
                    result = writeback.save(self.files['table'], self.settings['idColumn'], data)
                except OSError as exc:
                    raise ValueError('Could not save the table. Check file permissions, '
                                     'free space and other open applications, or choose Save As.') from exc
                self.settings['csvRevision'] = result['revision']
                return result
            if route == 'report':
                # A late browser report may never roll back a command from a client.
                st = self.state
                if data.get('seen') != st['revision']:
                    return dict(ok=False,revision=st['revision'])
                actual = validate(data.get('view',{}), report=True)
                st.update(actual)
                st['applied'] = st['revision']
                st['ready'] = bool(data.get('ready'))
                st['error'] = str(data.get('error',''))[:2000]
                st['dataset'] = data.get('dataset',{})
                self.pending.clear()
                return dict(ok=True,revision=st['revision'])
            raise ValueError('Unknown endpoint.')


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32
    allow_reuse_address = False

    def __init__(self, config):
        self.session = Session(config)
        super().__init__(('127.0.0.1', 0), Handler)
        self.host = '127.0.0.1:'+str(self.server_port)
        self.prefix = '/'+self.session.token+'/'
        self.url = 'http://'+self.host+self.prefix


class Handler(BaseHTTPRequestHandler):
    disable_nagle_algorithm = True
    protocol_version = 'HTTP/1.1'
    def log_message(self,*args):
        pass  # Do not log URLs containing the per-session capability.

    def headers_for(self, mime, size, status=200):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(size))
        self.send_header('Cache-Control','private, no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

    def reply(self, payload, status=200, mime='application/json'):
        if type(payload) != bytes:
            payload=json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf8')
        self.headers_for(mime,len(payload),status)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(payload)

    def send_file(self, p, asset=False):
        with p.open('rb') as f:
            size=os.fstat(f.fileno()).st_size
            first,last=0,size-1
            span=self.headers.get('Range')
            if span:
                m=re.fullmatch(r'bytes=(\d+)-(\d*)',span)
                if not m or int(m[1])>=size or (m[2] and int(m[2])<int(m[1])):
                    self.headers_for('application/octet-stream',0,416)
                    self.send_header('Content-Range','bytes */'+str(size))
                    self.end_headers()
                    return
                first,last=int(m[1]),min(last,int(m[2]) if m[2] else last)
            length=last-first+1
            mime={'.js':'text/javascript','.html':'text/html; charset=utf-8','.css':'text/css','.woff':'font/woff'}.get(p.suffix) if asset else None
            self.headers_for(mime or 'application/octet-stream',length,206 if span else 200)
            if span:
                self.send_header('Content-Range',f'bytes {first}-{last}/{size}')
            self.send_header('Accept-Ranges','bytes')
            self.end_headers()
            if self.command=='HEAD':return
            f.seek(first)
            while length:
                chunk=f.read(min(length,1024**2))
                if not chunk:
                    self.close_connection=True
                    return
                self.wfile.write(chunk)
                length-=len(chunk)

    def dispatch(self):
        server=self.server
        s=server.session
        url=urlsplit(self.path)
        origin=self.headers.get('Origin')
        if (self.headers.get('Host')!=server.host or (origin and origin!='http://'+server.host)
            or not url.path.startswith(server.prefix)):
            self.close_connection=True
            return self.reply(dict(error='Session not found.'),404)
        route=url.path[len(server.prefix):] or 'index.html'
        if self.command=='POST':
            length=int(self.headers.get('Content-Length','0'))
            if length<0 or length>(TABLE_LIMIT if route in ('table','writeback','compose') else 32*1024**2):
                self.close_connection=True
                return self.reply(dict(error='Request too large.'),413)
            require(self.headers.get_content_type()=='application/json','Expected application/json.')
            data=json.loads(self.rfile.read(length).decode('utf-8-sig') or '{}')
            if route=='close':
                self.close_connection=True
                self.reply(dict(ok=True))
                threading.Thread(target=server.shutdown,daemon=True).start()
                return
            return self.reply(s.post(route,data))
        if route in ASSETS: return self.send_file(ASSETS[route], True)
        if route=='config':
            with s.lock:
                config=dict(**s.settings,inputs=describe(s.files))
            return self.reply(config)
        if route=='version':return self.reply(dict(version=VERSION,apiVersion=1))
        if route=='updated' and s.updated is not None: return self.reply(s.updated,mime='text/csv; charset=utf-8')
        if route in ('state','selection','changes'):
            with s.lock:
                if route=='state': result=dict(s.state)
                elif route=='selection': result={'ids':s.state['ids']}
                else:
                    rev=s.state['revision']
                    same=str(rev)==parse_qs(url.query).get('after',[None])[0]
                    result=dict(revision=rev,command={} if same else dict(s.pending))
            return self.reply(result)
        for route_prefix,files in [('file',s.files),('full',sample()),('low',sample(True)),('rois',roi_sample()),
                                   ('synthetic',sample(synthetic=True))]:
            if route==route_prefix+'/config':
                config = dict(inputs=describe(files))
                if route_prefix in ('low', 'full', 'rois'):
                    config['exemplar'] = True
                if route_prefix == 'synthetic' or (route_prefix == 'file' and s.settings.get('synthetic')):
                    config['synthetic'] = True
                if route_prefix == 'low' or (route_prefix == 'file' and s.settings.get('demoGate')):
                    config['demoGate'] = PREVIEW_GATE
                return self.reply(config)
            if route.startswith(route_prefix+'/') and route.split('/',1)[1] in files:
                return self.send_file(files[route.split('/',1)[1]])
        self.reply(dict(error='No such resource.'),404)

    def do_GET(self):
        try:self.dispatch()
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        except (ValueError,TypeError,KeyError,OverflowError,UnicodeError,csv.Error,RecursionError) as e:
            self.close_connection=True
            self.reply(dict(error=str(e)[:512]),400)
        except OSError:
            self.close_connection=True
            self.reply(dict(error='File unavailable. Check the source path.'),404)
    do_HEAD=do_POST=do_GET


def ready(p, data):
    if not p:return
    temp=p.with_suffix('.tmp')
    temp.write_text(json.dumps(data),encoding='utf8')
    temp.replace(p)


def main():
    ap=argparse.ArgumentParser(description='Mosaic Data '+VERSION+' | Local image and cell viewer')
    ap.add_argument('story',nargs='?',help='Mosaic HTML/ZIP, OME-TIFF, TIFF, PNG, JPEG')
    for key in ['mask','nuclei','table','id-column','color-by']:
        ap.add_argument('--'+key)
    ap.add_argument('--bounds',type=int,nargs=4,metavar=('X','Y','WIDTH','HEIGHT'))
    ap.add_argument('--config',type=Path)
    ap.add_argument('--ready',type=Path)
    ap.add_argument('--no-browser',action='store_true')
    demos = ap.add_mutually_exclusive_group()
    demos.add_argument('--low-res', action='store_true', help='Open the 4× Exemplar-001 CD45p demo (default)')
    demos.add_argument('--exemplar', action='store_true', help='Use the full Exemplar-001 story')
    demos.add_argument('--synthetic', action='store_true', help='Use the synthetic CD3p demo')
    args=ap.parse_args()
    try:
        require(not (args.low_res or args.synthetic or args.exemplar) or not (args.story or args.config),
                'Use demo switches without a story or session configuration.')
        if args.config:
            config=json.loads(args.config.read_text(encoding='utf-8-sig'))
            # The language clients stage in-memory tables in their private session folder.
            if (config.get('table') and args.config.parent.name.startswith('mosaic-data-')
                    and Path(config['table']).resolve() == args.config.resolve().parent / 'cells.csv'):
                config['temporaryTable'] = True
        elif args.story:
            config=dict(story=args.story,mask=args.mask,nuclei=args.nuclei,table=args.table,idColumn=args.id_column,colorBy=args.color_by,bounds=args.bounds)
        else:
            require(not any((args.mask,args.table,args.nuclei,args.bounds)), 'Provide the image or story path.')
            preview = not (args.synthetic or args.exemplar)
            config = sample(small=preview, synthetic=args.synthetic)
            config['preview'] = preview
            if args.exemplar:
                require(config['story'].is_file(),
                        'Run python tools/prepare_demo.py to assemble the full Exemplar-001 story.')
        srv=LocalServer(config)
        ready(args.ready,dict(url=srv.url))
    except Exception as exc:
        ready(args.ready,dict(error=str(exc)))
        print('Mosaic Data:',exc,file=sys.stderr)
        return 1
    with srv:
        if not args.ready:
            print('Mosaic Data '+VERSION+' | Private local session\n'+srv.url+
                  '\nKeep this window open. Press Ctrl+C to quit.',flush=True)
            if not args.no_browser:webbrowser.open(srv.url)
        try:
            srv.serve_forever(poll_interval=.15)
        except KeyboardInterrupt:pass
    return 0


if __name__=='__main__':
    sys.exit(main())
