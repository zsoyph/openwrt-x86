"""Validate the new baseline before allowing any firmware build."""
import json
from pathlib import Path
import re
import subprocess

root = Path(__file__).resolve().parents[1]
work = root / 'work'
work.mkdir(exist_ok=True)
lock = json.loads((root / 'sources.lock.json').read_text())
report = {'kernel': lock['kernel'], 'repositories': {}, 'missing_apps': [],
          'firmware_compiled': False, 'runtime_tested': False}
for name, source in lock['repositories'].items():
    if name not in ('core', 'packages', 'luci', 'routing'):
        continue
    target = work / name
    if not target.exists():
        subprocess.run(['git', 'init', str(target)], check=True)
        subprocess.run(['git', '-C', str(target), 'remote', 'add', 'origin', source['url']], check=True)
        subprocess.run(['git', '-C', str(target), 'fetch', '--depth=1', 'origin', source['commit']], check=True)
        subprocess.run(['git', '-C', str(target), 'checkout', '--detach', 'FETCH_HEAD'], check=True)
    actual = subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip()
    assert actual == source['commit'], name
    report['repositories'][name] = actual
core = work / 'core'
assert 'KERNEL_PATCHVER:=6.18' in (core / 'target/linux/x86/Makefile').read_text()
assert 'LINUX_VERSION-6.18 = .67' in (core / 'target/linux/generic/kernel-6.18').read_text()
apps = json.loads((root / 'migration/selected-packages.json').read_text())['apps']
available = set()
for feed in ['core', 'luci', 'packages', 'routing']:
    for recipe in (work / feed).rglob('Makefile'):
        available.add(recipe.parent.name)
report['missing_apps'] = sorted(set(apps) - available)
report['fullcone_files'] = [str(p.relative_to(core)) for p in core.rglob('*fullcone*')]
report['oaf_files'] = [str(p.relative_to(work)) for p in (work / 'packages').rglob('*app-filter*')]
out = root / 'logs'
out.mkdir(exist_ok=True)
(out / 'compatibility.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
print('Official baseline checked. Additional recipes and kernel patches require migration before firmware compilation.')
