"""Read-only source snapshot to API checks for the versioned data foundation."""
import argparse
import csv
import hashlib
import json
import math
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def truth(value):
    return str(value).strip().lower() in {'true','1','1.0','yes'}


def verify(base):
    def fetch(route):
        with urllib.request.urlopen(base + route, timeout=60) as response:
            return json.load(response)
    health = fetch('/api/health')
    assert health['version'] in {'1.1.0', '1.2.0', '1.3.0'}
    dataset = next(row for row in fetch('/api/datasets') if row['id'] == 'shortvideo')
    version = dataset['version']
    folder = ROOT/'backend/data/versions/shortvideo'/version
    manifest = json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    content = (folder/'data.csv').read_bytes()
    assert hashlib.sha256(content).hexdigest() == manifest['snapshot_sha256']
    count, effective, complete, watch, likes, known_likes = 0, 0, 0, 0., 0, 0
    users, items, complete_categories = set(), set(), 0
    with (folder/'data.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            count += 1
            users.add(row['user_id']); items.add(row['video_id'])
            seconds, duration = float(row['watch_time']), float(row['duration'])
            effective += seconds > 3
            complete += seconds / duration >= .9
            watch += seconds
            known = json.loads(row.get('known_fields') or '{}')
            if known.get('liked', False):
                known_likes += 1
                likes += truth(row['liked'])
            complete_categories += bool(json.loads(row.get('category_paths') or '[]'))
    assert count == dataset['rows'] == manifest['rows']
    assert len(users) == dataset['users']
    assert len(items) == dataset['items']
    overview = fetch('/api/overview?dataset_id=shortvideo')
    actual = {row['key']:row['value'] for row in overview['kpis']}
    expected = {'views':count,'users':len(users),'effective_rate':effective/count,
        'completion_rate':complete/count,'avg_watch_time':watch/count,
        'like_rate':likes/known_likes if known_likes else None}
    for key, value in expected.items():
        if value is None:
            assert actual[key] is None
        else:
            assert math.isclose(actual[key], value, rel_tol=1e-10), (key, actual[key], value)
    versions = fetch('/api/datasets/shortvideo/versions')
    if isinstance(versions, dict):
        versions = versions.get('items',versions.get('versions',[]))
    assert any(row['version'] == version for row in versions)
    page = fetch('/api/behaviors?dataset_id=shortvideo&page=2&page_size=3')
    assert page['total'] == count and len(page['items']) == 3
    for row in page['items']:
        assert isinstance(row['known_fields'], dict)
        assert isinstance(row['category_paths'], list)
        assert all(field in row for field in ['author_id','followed','collected','disliked'])
    quality = dataset['quality'].get('source_quality',{})
    assert quality.get('upstream_verified') is False
    assert quality.get('status') in {'reconstructed','reconstructed_pending_validation'}
    result = {'status':'passed','version':version,'snapshot_sha256':manifest['snapshot_sha256'],
        'rows':count,'users':len(users),'items':len(items),'events_with_category_paths':complete_categories,
        'source_quality':quality,'independent_csv_kpis':expected,
        'checks':['immutable snapshot SHA256','independent CSV-to-API KPI agreement',
            'known feedback denominator','full fields and JSON roundtrip','version listing','pagination',
            'source truth remains explicitly unverified']}
    (ROOT/'docs/foundation-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',default='http://127.0.0.1:8011')
    verify(parser.parse_args().base.rstrip('/'))
