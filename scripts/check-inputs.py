import hashlib
import json
from pathlib import Path
r = Path(__file__).resolve().parents[1]
manifest = json.loads((r / 'migration/checksums.json').read_text(encoding='utf-8'))
for name, expected in manifest.items():
    assert hashlib.sha256((r / name).read_bytes()).hexdigest() == expected, name
apps = json.loads((r / 'migration/selected-packages.json').read_text(encoding='utf-8'))['apps']
assert len(apps) == len(set(apps)) == 42
lock = json.loads((r / 'sources.lock.json').read_text(encoding='utf-8'))
assert lock['kernel'].startswith('6.18.')
assert all(len(x['commit']) == 40 for x in lock['repositories'].values())
print('Migration inputs verified; firmware compatibility is not yet validated.')
