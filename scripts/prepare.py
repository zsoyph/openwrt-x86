#!/usr/bin/env python3
"""Recreate the firmware source tree using immutable Git commits."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'migration/reference-r12'


def redirect_quickstart_oaf(luci):
    app = luci / 'luci/luci-app-quickstart'
    index = app / 'htdocs/luci-static/quickstart/index.js'
    text = index.read_text()
    old = '/cgi-bin/luci/admin/services/appfilter'
    assert text.count(old) == 2
    index.write_text(text.replace(old, '/cgi-bin/luci/admin/services/oaf'))
    view = app / 'luasrc/view/quickstart/main.htm'
    marker = '<%# ?v=PKG_VERSION %>'
    assert view.read_text().count(marker) == 3
    view.write_text(view.read_text().replace(marker, '?v=0.12.10-r1-owrt618'))


def run(args, cwd):
    subprocess.run(args, cwd=cwd, check=True)


def selected(text):
    return set(re.findall(r'^CONFIG_PACKAGE_([^=]+)=y$', text, re.M))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, default=ROOT / 'work')
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    lock = json.loads((ROOT / 'sources.lock.json').read_text(encoding='utf-8'))
    core = work / 'openwrt'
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
    assert 'KERNEL_PATCHVER:=6.18' in (core/'target/linux/x86/Makefile').read_text()
    assert 'LINUX_VERSION-6.18 = .67' in (core/'target/linux/generic/kernel-6.18').read_text()
    def transplant(src,dst,rel):
        dest=paths[dst]/rel
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(paths[src]/rel,dest,symlinks=True)
    # Consistent nft expression, userspace and kernel package from the same 6.18 tree.
    for rel in ['package/network/utils/fullconenat-nft','package/network/utils/nftables',
                'package/libs/libnftnl','package/network/config/firewall4']:
        transplant('fullcone','core',rel)
    rel='target/linux/generic/hack-6.18/952-net-conntrack-events-support-multiple-registrant.patch'
    shutil.copyfile(paths['fullcone']/rel,core/rel)
    kernel=core/'target/linux/x86/64/config-6.18'
    with kernel.open('a') as f:
        for symbol in 'BPF BPF_SYSCALL BPF_JIT CGROUPS CGROUP_BPF SOCK_CGROUP_DATA DEBUG_INFO DEBUG_INFO_BTF BPF_EVENTS KPROBES PERF_EVENTS XDP_SOCKETS'.split():
            print('CONFIG_'+symbol+'=y',file=f)
    image=core/'include/image.mk'
    image.write_text(image.read_text().replace('dd if=$(1) of=$(1).new bs=$(2) conv=sync',
        'cp --sparse=always $(1) $(1).new && truncate -s %$(2) $(1).new'))
    apps=json.loads((ROOT/'migration/selected-packages.json').read_text())['apps']
    patched=set(re.findall(r'^--- a/applications/([^/]+)/',(PROJECT/'patches/luci.patch').read_text(),re.M))
    for app in apps:
        rel='applications/'+app
        if (paths['compat-luci']/rel).is_dir() and (app in patched or not (paths['luci']/rel).exists()):
            transplant('compat-luci','luci',rel)
    # Preserve the original recipes for frozen backends, Go/Rust and overlay inputs.
    for rel in ['lang/golang','lang/rust','admin/netdata','utils/docker','utils/dockerd','net/samba4',
                'net/adguardhome','net/sing-box','net/shadowsocks-rust','net/simple-obfs']:
        transplant('compat-packages','packages',rel)
    wanted=selected((ROOT/'migration/selected-packages.config').read_text())
    for recipe in paths['compat-packages'].glob('*/*/Makefile'):
        rel=recipe.parent.relative_to(paths['compat-packages'])
        if recipe.parent.name in wanted and not (paths['packages']/rel).exists():
            transplant('compat-packages','packages',rel)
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
        if patch.stem in {'core', 'nas-packages', 'nas-luci', 'quickstart'}: continue
        target = paths[patch.stem]
        run(['git', 'apply', '--check', str(patch)], target)
        run(['git', 'apply', str(patch)], target)
    # OpenWrt unexports RUST* variables before entering package builds.
    rust = paths['packages'] / 'lang/rust'
    for file in (rust/'Makefile', rust/'rust-dist-cache.py'):
        text = file.read_text()
        assert 'RUST_DIST_CACHE' in text
        file.write_text(text.replace('RUST_DIST_CACHE', 'OWRT_DIST_CACHE'))
    # Netdata 1.38 predates C23 prototypes and forces C++11 with modern protobuf.
    netdata = paths['packages'] / 'admin/netdata/Makefile'
    text = netdata.read_text()
    marker = 'define Build/Configure\n'
    assert text.count(marker) == 1
    netdata.write_text(text.replace(marker, marker +
        "\t$(SED) 's/-std=c++11/-std=c++17/g' $(PKG_BUILD_DIR)/configure.ac\n"
        "\tif [ -f $(PKG_BUILD_DIR)/configure ]; then $(SED) 's/-std=c++11/-std=c++17/g' $(PKG_BUILD_DIR)/configure; fi\n"
        "\t$(SED) 's/ml_capable(localhost)/ml_capable()/g' $(PKG_BUILD_DIR)/database/sqlite/sqlite_aclk_node.c\n"))
    redirect_quickstart_oaf(paths['nas-luci'])
    po = core / 'feeds/luci/applications/luci-app-adguardhome/po/zh_Hans/adguardhome.po'
    po.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROJECT / 'translations/adguardhome.zh_Hans.po', po)
    (core/'feeds.conf').write_text(''.join('src-git '+n+' '+lock['repositories'][n]['url']+'^'+lock['repositories'][n]['commit']+chr(10) for n in ['packages','luci','routing']))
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
    (core/'files/etc/apk/repositories.d/distfeeds.list').unlink()
    defaults = core / 'files/etc/uci-defaults/96-quickstart-nju'
    defaults.unlink()
    init = paths['nas-packages'] / 'network/services/quickstart/files/quickstart.init'
    shutil.copyfile(ROOT / 'configs/quickstart.init', init)
    init.chmod(0o755)
    (defaults.parent/'96-quickstart').write_text('#!/bin/sh\n/etc/init.d/quickstart disable\n/etc/init.d/quickstart enable || exit 1\nrm -f /tmp/luci-indexcache.*.json\n')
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
    seed=(ROOT/'configs/x86-64.config').read_text()
    (core/'.config').write_text(seed)
    run(['make','defconfig'],core)
    config=(core/'.config').read_text()
    got=selected(config)
    required=set(apps)|set((ROOT/'configs/required.list').read_text().split())
    missing=sorted(required-got)
    report={'baseline':lock['baseline'],'apps':sorted(set(apps)&got),'missing':missing,
            'unresolved_old_symbols':sorted(wanted-got),'selected_symbols':len(got)}
    (work/'preparation.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
    assert not missing, missing
    assert 'CONFIG_USE_LLVM_HOST=y' in config.splitlines(), 'Missing host LLVM'
    assert not any('tables-legacy' in x for x in got)
    for key in ['CONFIG_TARGET_ROOTFS_PARTSIZE=4096','CONFIG_TARGET_KERNEL_PARTSIZE=128','CONFIG_KERNEL_DEBUG_INFO_BTF=y','CONFIG_KERNEL_CGROUP_BPF=y']:
        assert key in config,key

if __name__=='__main__':
    main()
