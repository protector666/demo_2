"""Independently verify reconstructed artifact hashes, counts and sampled byte provenance."""
import argparse
import base64
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_FIELDS = ['user_id','pid','author_id','category_id','category_level','parent_id','root_id',
    'exposed_time','author_fans_count','watch_time','duration','cvm_like','click','comment','follow',
    'collect','forward','hate','tag_name','title','p_hour','p_date','gender','age','mod_price',
    'fre_city','fre_community_type','fre_city_level']


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def verify(folder):
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf8'))
    source = Path(manifest['source']['path'])
    assert manifest['status'] == 'completed'
    assert manifest['source_status'] == 'reconstructed_pending_validation'
    assert manifest['upstream_truth_verified'] is False
    assert file_hash(source) == manifest['source_sha256'], 'Original source changed'
    recovered = folder / 'recovered.csv'
    assert file_hash(recovered) == manifest['recovered_sha256']
    quarantine_path = folder / 'quarantine.jsonl'
    assert file_hash(quarantine_path) == manifest['outputs']['quarantine_sha256']
    methods, retained, sampled = Counter(), 0, 0
    last_line, last_offset = 1, 0
    with source.open('rb') as original, recovered.open('rb') as artifact:
        header = next(csv.reader([artifact.readline().decode('utf8')], strict=True))
        assert header[:28] == EXPECTED_FIELDS
        for raw in artifact:
            values = next(csv.reader([raw.decode('utf8')], strict=True))
            assert len(values) == len(header), 'Canonical CSV has an ambiguous physical record'
            row = dict(zip(header, values))
            retained += 1
            method = row['recovery_method']
            methods[method] += 1
            line, offset, size = (int(row[key]) for key in ['source_line','source_byte_offset','source_byte_length'])
            assert line > last_line and offset > last_offset
            last_line, last_offset = line, offset
            # All exceptional methods plus periodic ordinary records are checked
            # against the original bytes; the full artifact is shape/hash checked.
            if method != 'strict_csv_physical' or retained % 9973 == 0:
                original.seek(offset)
                source_raw = original.read(size)
                assert hashlib.sha256(source_raw).hexdigest() == row['source_raw_sha256']
                assert source_raw.endswith((b'\n', b'\r')) or offset + size == source.stat().st_size
                text = source_raw.decode('utf8').removesuffix('\n').removesuffix('\r')
                if method == 'strict_csv_physical':
                    expected = next(csv.reader([text], strict=True))
                elif method == 'anchored_literal_title_quote':
                    literal = text.split(',')
                    assert len(literal) == 28 and '"' in literal[19]
                    expected = [next(csv.reader([value], strict=True))[0] for value in literal[:19]]
                    expected += [literal[19]]
                    expected += [next(csv.reader([value], strict=True))[0] for value in literal[20:]]
                else:
                    raise AssertionError(f'Unexpected recovery recipe method: {method}')
                assert values[:28] == expected, 'Retained source values were altered'
                sampled += 1
    quarantined = 0
    with source.open('rb') as original, quarantine_path.open(encoding='utf8') as stream:
        for line in stream:
            entry = json.loads(line)
            original.seek(entry['source_byte_offset'])
            raw = original.read(entry['source_byte_length'])
            assert hashlib.sha256(raw).hexdigest() == entry['source_raw_sha256']
            assert base64.b64decode(entry['raw_base64']) == raw
            quarantined += 1
    assert retained == manifest['counts']['retained_rows']
    assert quarantined == manifest['counts']['quarantined_rows']
    assert retained + quarantined == manifest['counts']['physical_data_lines']
    assert dict(methods) == manifest['counts']['methods']
    result = {'status':'passed','recipe':manifest['recipe'],'source_status':manifest['source_status'],
        'upstream_truth_verified':False,'retained_rows':retained,'quarantined_rows':quarantined,
        'methods':dict(methods),'byte_provenance_checked_rows':sampled,
        'all_quarantined_bytes_checked':True,'original_sha256_unchanged':True,
        'canonical_csv_all_rows_shape_checked':True}
    (ROOT / 'docs' / 'recovery-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=ROOT/'backend/data/versions/source-recovery')
    verify(parser.parse_args().folder)
