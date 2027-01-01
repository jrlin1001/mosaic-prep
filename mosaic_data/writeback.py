"""Write explicitly approved binary gates to the session's original local UTF-8 table."""
from collections import Counter
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import math
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

TABLE_LIMIT = 256 * 1024**2
MISSING = {'', 'na', 'nan', 'null', 'n/a'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def eligible(path):
    """Do not break existing links or replace a target outside the resolved location."""
    info = path.lstat()
    return (path.suffix.lower() in ('.csv', '.tsv') and path.resolve() == path
            and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and 0 < info.st_size <= TABLE_LIMIT and info.st_mode & 0o222
            and os.access(path, os.W_OK) and os.access(path.parent, os.W_OK))


def revision(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024**2), b''):
            digest.update(block)
    return digest.hexdigest()


def validate(data, source='revision'):
    required = {source, 'columns', 'ids', 'idColumn'}
    require(required <= set(data) <= required | {'replace'}, 'Invalid write-back request.')
    require(isinstance(data['idColumn'], str) and data['idColumn'].strip(), 'Specify the source ID column.')
    ids = data['ids']
    require(isinstance(ids, list) and 0 < len(ids) <= 2_000_000 and
            all(type(i) is int and 1 <= i <= 4294967295 for i in ids), 'Expected positive uint32 IDs.')
    offsets = {label: i for i, label in enumerate(ids)}
    require(len(ids) == len(offsets), 'Duplicate IDs in gate results.')
    columns = data['columns']
    require(isinstance(columns, dict) and columns, 'Apply at least one gate before saving.')
    for k, values in columns.items():
        require(isinstance(k, str) and k.endswith('p') and len(k) > 1 and isinstance(values, list)
                and len(values) == len(ids) and
                all(v is None or (type(v) is int and v in (0, 1)) for v in values),
                'Each output must end in p and contain 0, 1 or null for every ID.')
    replace = data.get('replace', [])
    require(isinstance(replace, list) and all(isinstance(k, str) and k in columns for k in replace)
            and len(replace) == len(set(replace)),
            'Only gate outputs in the current save may be replaced.')
    return offsets


def normal(key):
    return re.sub(r'[ _.\-]', '', key.lower())


def layout(header, data, key):
    """Resolve ID, source-marker and output positions, without guessing ambiguous columns."""
    columns = data['columns']
    names = [text.strip() for text in header]
    positions = {k: i for i, k in enumerate(names)}
    require(all(names) and len(names) == len(positions), 'Use unique, nonempty column names.')
    if not key:
        key = next((k for opt in ('cellid','objectnumber','label','objectid','id')
                    for k in names if normal(k) == opt), None)
    require(key in positions and key == data['idColumn'], 'The ID column does not match the source table.')
    existing = columns.keys() & positions.keys()
    require(existing == set(data.get('replace', [])), 'Confirm exactly which existing gate columns to replace.')
    require(key not in existing, 'Cannot replace the ID column.')
    normalized = Counter(normal(k) for k in positions.keys() | columns.keys())
    def single_input(name):
        # Existing calls can differ in case or separators (for example CD-3P).
        if name in positions or name in columns:
            return name
        matches = [k for k in names if k != key and k.lower().endswith('p') and normal(k) == normal(name)]
        return matches[0] if len(matches) == 1 else None
    inputs, pairs = {}, {}
    for k in columns:
        require(normalized[normal(k)] == 1, 'Ambiguous output column: ' + k)
        marker = k[:-1]
        candidates = [(a + 'p', k[len(a)+1:]) for a in names if a != key and k.startswith(a + 'p')
                      and marker[len(a)+1:] in positions and marker[len(a)+1:] != key
                      and normal(a) != normal(marker[len(a)+1:])]
        if marker in positions:
            require(not candidates and marker != key and marker not in columns, 'Invalid gate input: ' + marker)
            inputs[k] = positions[marker]
        else:
            require(len(candidates) == 1, 'No unique source marker or pair for ' + k)
            a, b = map(single_input, candidates[0])
            require(a and b and a != b and key not in (a, b),
                    'Save both single gates before or with ' + k)
            pairs[k] = (a, b)
    additions = [k for k in columns if k not in positions]
    changes = {positions[k]: k for k in existing}
    return positions, positions[key], inputs, pairs, additions, changes


def records(source, sep):
    """Retain the original spelling of each CSV record, including embedded newlines."""
    parts = []
    def lines():
        for line in source:
            parts.append(line)
            yield line
    for row in csv.reader(lines(), delimiter=sep, strict=True):
        yield row, ''.join(parts)
        parts.clear()


def binary(text):
    v = text.strip().lower()
    if v in MISSING:
        return None
    if v in ('true', 'false'):
        return int(v == 'true')
    try:
        number = Decimal(v)
    except InvalidOperation:
        number = None
    require(number is not None and number.is_finite() and number in (0, 1),
            'Cannot overwrite a column containing non-binary measurements.')
    return int(number)


def label(text):
    try:
        n = Decimal(text.strip())
    except InvalidOperation:
        n = None
    require(n is not None and n.is_finite() and 1 <= n <= 4294967295 and n == int(n),
            'Invalid source ID. Use unique, positive uint32 IDs.')
    return int(n)


def encode(text, sep):
    if any(c in text for c in ('"', '\r', '\n', sep)):
        return '"' + text.replace('"', '""') + '"'
    return text


def transform(source, sep, data, key, offsets):
    """Yield the new source text and the independent expected parsed row."""
    columns = data['columns']
    field = re.compile(r'(?:"(?:[^"]|"")*"|[^' + sep + r'\r\n"]*)(?=' + sep + r'|\Z)')
    first = True
    for row, raw in records(source, sep):
        if not any(v.strip() for v in row):
            yield raw, row
            continue
        line = raw.rstrip('\r\n')
        end = raw[len(line):]
        if first:
            first = False
            pos, ki, sources, pairs, added, changed = layout(row, data, key)
            suffix = added
        else:
            require(len(row) == len(pos), 'Inconsistent number of columns in the source table.')
            i = offsets.pop(label(row[ki]), None)
            require(i is not None, 'Duplicate or unmatched source ID. Save requires all source rows.')
            for k, j in sources.items():
                raw_value = row[j].strip()
                if raw_value.lower() in MISSING:
                    require(columns[k][i] is None, 'Missing source values require blank gate calls.')
                else:
                    require(math.isfinite(float(raw_value)), 'Invalid input measurement for ' + k)
            for k, pair in pairs.items():
                a, b = [columns[c][i] if c in columns else binary(row[pos[c]]) for c in pair]
                expected = None if a is None or b is None else a & b
                require(columns[k][i] == expected, 'Double gate disagrees with its single gates: ' + k)
            def call(k):
                value = columns[k][i]
                return '' if value is None else str(value)
            if changed:
                # Replace only approved field spans. Do not normalize any other text.
                start = previous = 0
                pieces = []
                for j in range(len(row)):
                    match = field.match(line, start)
                    require(match is not None, 'Unsupported CSV quoting. Choose Save As.')
                    if j in changed:
                        binary(row[j])
                        row[j] = call(changed[j])
                        pieces.extend((line[previous:start], row[j]))
                        previous = match.end()
                    start = match.end() + 1
                require(start == len(line)+1, 'Unsupported CSV record. Choose Save As.')
                line = ''.join(pieces) + line[previous:]
            suffix = [call(k) for k in added]
        yield line + ''.join(sep + encode(v, sep) for v in suffix) + end, row + suffix
    require(not first and not offsets, 'Gate results must cover exactly the original IDs.')


def merge(source, out, key, data, offsets, tsv=False):
    """Apply and independently reparse the staged result for either kind of local source."""
    if source.read(1) == '\ufeff':
        out.write('\ufeff')
    else:
        source.seek(0)
    start, output_start = source.tell(), out.tell()
    sep = '\t' if tsv or '\t' in source.readline() else ','
    source.seek(start)
    for raw, _ in transform(source, sep, data, key, offsets.copy()):
        out.write(raw)
    require(out.tell() <= TABLE_LIMIT, 'The result exceeds the 256 MiB table limit.')
    source.seek(start)
    out.seek(output_start)
    actual = records(out, sep)
    for _, row in transform(source, sep, data, key, offsets):
        parsed = next(actual, None)
        require(parsed is not None and parsed[0] == row, 'Staged table verification failed.')
    require(next(actual, None) is None, 'Unexpected rows in staged table.')


def compose(data):
    """For browser file handles, return validated bytes as text without opening any paths."""
    offsets = validate(data, 'text')
    require(isinstance(data['text'], str), 'Provide the original UTF-8 source text.')
    with io.StringIO(data['text'], newline='') as source, io.StringIO(newline='') as out:
        merge(source, out, data['idColumn'], data, offsets)
        result = out.getvalue()
    require(len(result.encode('utf-8')) <= TABLE_LIMIT, 'The result exceeds the 256 MiB table limit.')
    return dict(ok=True, text=result)


def save(path, key, data):
    """Replace only the launch table, under a per-file lock shared by local sessions."""
    offsets = validate(data)
    require(eligible(path), 'Table is no longer writable. Choose Save As.')
    lock = path.with_name('.' + path.name + '.mosaic.lock')
    try:
        lock.touch(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError('A save is already in progress for this file. Try again later.') from exc
    dest = None
    try:
        stale = 'The source CSV changed outside this session. Reopen it before saving.'
        require(revision(path) == data['revision'], stale)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            dest = Path(temp.name)
        with path.open(encoding='utf-8', newline='') as source, \
                dest.open('w+', encoding='utf-8', newline='') as out:
            merge(source, out, key, data, offsets, path.suffix.lower() == '.tsv')
            out.flush()
            os.fsync(out.fileno())
        new_revision = revision(dest)
        shutil.copymode(path, dest)
        require(eligible(path), stale)
        with tempfile.NamedTemporaryFile(prefix=path.name+'.', suffix='.bak', dir=path.parent,
                                         delete=False) as backup:
            backup_path = Path(backup.name)
            with path.open('rb') as src:
                shutil.copyfileobj(src, backup)
            backup.flush()
            os.fsync(backup.fileno())
        require(revision(backup_path) == data['revision'] and revision(path) == data['revision']
                and eligible(path), stale)
        os.replace(dest, path)
        return dict(ok=True, revision=new_revision, backup=backup_path.name, rows=len(data['ids']))
    finally:
        if dest is not None:
            dest.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)

