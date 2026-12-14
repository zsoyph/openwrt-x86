#!/usr/bin/env python3
"""Recreate the firmware source tree using immutable Git commits."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

PROJECT = Path(__file__).resolve().parents[1]


def redirect_quickstart_oaf(luci):
    assets = luci / 'luci/luci-app-quickstart/htdocs/luci-static/quickstart'
    app = assets / 'app.js'
    old_route = '/cgi-bin/luci/admin/services/appfilter'
    text = app.read_text(encoding='utf-8')
    assert text.count(old_route) == 1, 'QuickStart parental-control link changed upstream'
    app.write_text(text.replace(old_route, '/cgi-bin/luci/admin/services/oaf'), encoding='utf-8')
    index = assets / 'index.js'
    text = index.read_text(encoding='utf-8')
    text, count = re.subn(r'(\./app\.js\?v=[\w-]+)', r'\1-r12', text)
    assert count == 1, 'QuickStart app import changed upstream'
    index.write_text(text, encoding='utf-8')


def run(args, cwd):
    subprocess.run(args, cwd=cwd, check=True)


def selected(text):
    return set(re.findall(r'^CONFIG_PACKAGE_([^=]+)=y$', text, re.M))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, default=PROJECT / 'work')
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    lock = json.loads((PROJECT / 'sources.lock.json').read_text(encoding='utf-8'))
    core = work / 'immortalwrt'
    paths = {'core': core}
    paths.update({name: core / 'feeds' / name for name in ['packages', 'luci', 'routing']})
    paths.update({name: work / 'addons' / name for name in lock['repositories'] if name not in paths})
    for name, source in lock['repositories'].items():
        path = paths[name]
        if path.exists():
            raise RuntimeError(f'{path} already exists; use a new work directory')
        path.mkdir(parents=True)
        run(['git', 'init', '-q'], path)
        run(['git', 'remote', 'add', 'origin', source['url']], path)
        run(['git', 'fetch', '--depth=1', 'origin', source['commit']], path)
        run(['git', '-c', 'advice.detachedHead=false', 'checkout', '--detach', 'FETCH_HEAD'], path)
        actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=path, text=True).strip()
        assert actual == source['commit'], name
    updates = json.loads((PROJECT / 'updates.lock.json').read_text(encoding='utf-8'))
    for update in updates['directories']:
        target = paths[update['target']] / update['path']
        if target.exists():
            shutil.rmtree(target)
        source = paths[update['source']] / update.get('source_path', update['path'])
        shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns('.git'))
    # Local recipe adaptations are applied over the selected immutable sources.
    for feed in ['packages', 'luci', 'nikki']:
        overlay = PROJECT / 'overlays' / feed
        if overlay.exists():
            for source in overlay.rglob('*'):
                if source.is_file():
                    target = paths[feed] / source.relative_to(overlay)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
    shutil.copyfile(PROJECT / 'scripts/rust-dist-cache.py', paths['packages'] / 'lang/rust/rust-dist-cache.py')
    for patch in sorted((PROJECT / 'patches').glob('*.patch')):
        target = paths[patch.stem]
        run(['git', 'apply', '--check', str(patch)], target)
        run(['git', 'apply', str(patch)], target)
    redirect_quickstart_oaf(paths['nas-luci'])
    po = core / 'feeds/luci/applications/luci-app-adguardhome/po/zh_Hans/adguardhome.po'
    po.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROJECT / 'translations/adguardhome.zh_Hans.po', po)
    shutil.copyfile(PROJECT / 'configs/feeds.conf', core / 'feeds.conf')
    links = {
        **{name: paths['maofan'] / 'packages' / name for name in ['luci-theme-maofan','luci-app-maofan','maofan-data','maofan-stun']},
        'oaf-kernel': paths['oaf'] / 'oaf',
        'oaf-daemon': paths['oaf'] / 'open-app-filter',
        'luci-app-oaf': paths['oaf'] / 'luci-app-oaf',
        'daede': paths['daede'], 'istore': paths['istore'],
        # The accepted configuration uses the stable core. Loading the unused
        # alpha recipe as well creates a mutual-CONFLICTS Kconfig cycle.
        'luci-app-nikki': paths['nikki'] / 'luci-app-nikki',
        'nikki': paths['nikki'] / 'nikki',
        'mihomo-meta': paths['nikki'] / 'mihomo-meta',
        'luci-app-bandix': paths['bandix-luci'] / 'luci-app-bandix',
        'openwrt-bandix': paths['bandix-backend'] / 'openwrt-bandix',
        'wrtbwmon-luci': paths['wrtbwmon-luci'], 'wrtbwmon': paths['wrtbwmon'] / 'wrtbwmon',
        'quickstart': paths['nas-packages'] / 'network/services/quickstart',
        'luci-app-quickstart': paths['nas-luci'] / 'luci/luci-app-quickstart',
        'luci-app-poweroffdevice': paths['poweroffdevice'] / 'luci-app-poweroffdevice',
        'luci-app-partexp': paths['partexp'] / 'luci-app-partexp',
        'luci-app-easytier': paths['easytier'] / 'luci-app-easytier',
        'easytier-noweb': paths['easytier'] / 'easytier-noweb',
    }
    custom = core / 'package/custom'
    custom.mkdir(parents=True)
    run(['git', 'apply', '--check', str(PROJECT / 'docs/turboacc-immortalwrt-adaptation.diff')], paths['turboacc'])
    run(['git', 'apply', str(PROJECT / 'docs/turboacc-immortalwrt-adaptation.diff')], paths['turboacc'])
    # Verify the vendored recipe against the pinned upstream plus recorded adaptation.
    for file in (PROJECT / 'packages/luci-app-turboacc').rglob('*'):
        if file.is_file():
            relative = file.relative_to(PROJECT / 'packages/luci-app-turboacc')
            upstream = paths['turboacc'] / ('LICENSE' if str(relative) == 'LICENSE' else 'luci-app-turboacc/' + relative.as_posix())
            assert file.read_bytes() == upstream.read_bytes(), str(relative)
    shutil.copytree(PROJECT / 'packages/luci-app-turboacc', custom / 'luci-app-turboacc')
    for name in ['honk', 'luci-app-honk', 'luci-lib-daeuniverse']:
        shutil.copytree(PROJECT / 'packages' / name, custom / name)
    for name, source in links.items():
        assert (source / 'Makefile').is_file() or name in ['nikki', 'daede', 'istore', 'wrtbwmon-luci'], source
        (custom / name).symlink_to(source, target_is_directory=True)
    run(['./scripts/feeds', 'update', '-i', 'packages', 'luci', 'routing'], core)
    run(['./scripts/feeds', 'install', '-a'], core)
    for name in ['dae', 'daed', 'luci-app-dae', 'luci-app-daed', 'open-app-filter']:
        for link in (core / 'package/feeds').glob('*/' + name):
            if link.is_symlink():
                link.unlink()
    shutil.copytree(PROJECT / 'files', core / 'files', dirs_exist_ok=True)
    for file in (custom / 'luci-app-turboacc/root/etc').glob('*/*'):
        if file.is_file() and file.parent.name in ['init.d', 'uci-defaults']:
            file.chmod(0o755)
    for directory in ['etc/uci-defaults', 'etc/init.d']:
        target = core / 'files' / directory
        if target.is_dir():
            for file in target.iterdir():
                file.chmod(0o755)
    # Windows checkouts do not preserve the executable bit for rootfs overlays.
    sbin = core / 'files/usr/sbin'
    if sbin.is_dir():
        for file in sbin.iterdir():
            file.chmod(0o755)
    seed = (PROJECT / 'configs/x86-64.config').read_text(encoding='utf-8')
    assert 'mihomo-meta' in selected(seed) and 'mihomo-alpha' not in selected(seed), 'r4 requires the selected stable Mihomo core'
    (core / '.config').write_text(seed)
    run(['make', 'defconfig'], core)
    resolved = (core / '.config').read_text(encoding='utf-8')
    missing, extra = selected(seed) - selected(resolved), selected(resolved) - selected(seed)
    # A feed update can pull additional dependencies. Keep the explicit seed and
    # require all named packages, while allowing new resolved dependencies.
    assert not missing, {'packages_missing': sorted(missing), 'packages_extra': sorted(extra)}
    assert len([name for name in selected(resolved) if name.startswith('luci-app-') and '_' not in name]) == 42
    assert 'CONFIG_TARGET_ROOTFS_PARTSIZE=4096' in resolved
    assert 'CONFIG_TARGET_KERNEL_PARTSIZE=128' in resolved
    (work / 'preparation.json').write_text(json.dumps({
        'baseline': lock['baseline'], 'selected_packages': len(selected(resolved)),
        'config_sha256': hashlib.sha256(resolved.encode()).hexdigest(),
        'source_commits_verified': True, 'all_seed_packages_selected': True,
        'added_dependencies': sorted(extra),
    }, indent=2))


if __name__ == '__main__':
    main()
