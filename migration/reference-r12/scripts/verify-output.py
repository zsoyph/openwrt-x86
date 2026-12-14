#!/usr/bin/env python3
"""Validate newly built artifacts; historical runtime reports are never reused."""
import argparse
import datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess

PROJECT = Path(__file__).resolve().parents[1]


def partitions(data):
    result = []
    if data[512:520] == b'EFI PART':
        start = struct.unpack_from('<Q', data, 584)[0] * 512
        count, size = struct.unpack_from('<II', data, 592)
        for index in range(count):
            offset = start + index * size
            if data[offset:offset + 16] != bytes(16):
                first, last = struct.unpack_from('<QQ', data, offset + 32)
                result.append((last - first + 1) * 512)
    else:
        assert data[510:512] == b'\x55\xaa', 'Invalid MBR'
        for index in range(4):
            offset = 446 + index * 16
            if data[offset + 4]:
                result.append(struct.unpack_from('<I', data, offset + 12)[0] * 512)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', type=Path, default=PROJECT / 'work')
    parser.add_argument('--output', type=Path, default=PROJECT / 'output')
    args = parser.parse_args()
    core = args.work.resolve() / 'immortalwrt'
    source_lock = json.loads((PROJECT / 'sources.lock.json').read_text(encoding='utf-8'))
    kernel_version = source_lock['kernel']
    target = core / 'bin/targets/x86/64'
    subprocess.run(['sha256sum', '-c', 'sha256sums'], cwd=target, check=True)
    names = {line.split(' - ')[0] for line in next(target.glob('*.manifest')).read_text(encoding='utf-8').splitlines()}
    network_packages = {line.strip() for line in (PROJECT / 'configs/network-driver-packages.list').read_text(encoding='utf-8').splitlines()
                        if line.strip() and not line.lstrip().startswith('#')}
    assert network_packages <= names, sorted(network_packages - names)
    required_apps = {line.split(' - ')[0] for line in (PROJECT / 'docs/baseline-r4/firmware.manifest').read_text(encoding='utf-8').splitlines() if line.startswith('luci-app-')}
    required_apps |= {'luci-app-maofan', 'luci-app-oaf', 'luci-app-honk', 'luci-app-turboacc', 'luci-app-partexp', 'luci-app-poweroffdevice', 'luci-app-easytier'}
    # Argon 3 bundles its configuration UI in the theme package.
    required_apps.discard('luci-app-argon-config')
    assert required_apps <= names, sorted(required_apps - names)
    assert {'kmod-tcp-bbr', 'kmod-sched', 'kmod-lib-textsearch', 'bandix', 'dae', 'daed', 'firewall4', 'nftables-json', 'iptables-nft', 'ip6tables-nft', 'kmod-fs-cifs', 'vlmcsd', 'luci-i18n-adguardhome-zh-cn'} <= names
    # Atheros AR928X (PCI/PCIe) is served by ath9k; USB ath9k_htc cards and
    # their firmware are bundled alongside it. Check both the package list and
    # the actual kernel modules / firmware files in the rootfs.
    ath9k = {'kmod-ath9k', 'kmod-ath', 'kmod-ath9k-htc', 'ath9k-htc-firmware',
             'kmod-mac80211', 'kmod-cfg80211', 'wireless-regdb',
             'hostapd-common', 'kmod-ath9k-common', 'kmod-crypto-gcm',
             'kmod-crypto-gf128', 'kmod-crypto-ghash', 'kmod-random-core',
             'ucode-mod-nl80211', 'ucode-mod-rtnl', 'wifi-scripts'}
    assert ath9k <= names, sorted(ath9k - names)
    # ATH_DFS / MAC80211_DEBUGFS / MAC80211_MESH are Kconfig switches, not
    # installable packages: they exist in the firmware .config but never appear
    # in the apk manifest. Verify them against the resolved build config.
    resolved_config = (core / '.config').read_text(encoding='utf-8')
    for symbol in ['ATH_DFS', 'MAC80211_DEBUGFS', 'MAC80211_MESH']:
        assert 'CONFIG_PACKAGE_' + symbol + '=y' in resolved_config, symbol
    assert {'luci-i18n-partexp-zh-cn', 'luci-i18n-poweroffdevice-zh-cn'} <= names
    assert {'luci-i18n-turboacc-zh-cn', 'kmod-nft-fullcone', 'kmod-nft-offload'} <= names
    removed = {'luci-app-bbr', 'luci-app-acme', 'luci-app-https-dns-proxy', 'luci-app-irqbalance', 'luci-app-banip', 'luci-app-passwall2', 'luci-app-transmission', 'luci-app-nlbwmon', 'luci-app-adblock-fast'}
    assert not names & removed
    assert not any('bandix-plus' in name or ('tables' in name and 'legacy' in name) for name in names)
    assert len(required_apps) == 42
    baseline_names = {line.split(' - ')[0] for line in (PROJECT / 'docs/baseline-r6/firmware.manifest').read_text().splitlines()}
    baseline_names.discard('luci-app-argon-config')
    assert baseline_names <= names, sorted(baseline_names - names)
    versions = dict(line.split(' - ', 1) for line in next(target.glob('*.manifest')).read_text().splitlines())
    updates = json.loads((PROJECT / 'updates.lock.json').read_text())
    for package, expected in {**updates['frozen_versions'], **updates['expected_versions']}.items():
        assert versions.get(package) == expected, (package, versions.get(package), expected)
    images = []
    for filesystem in ['ext4', 'squashfs']:
        for boot in ['combined', 'combined-efi']:
            image = target / f'immortalwrt-x86-64-generic-{filesystem}-{boot}.img.gz'
            with gzip.open(image, 'rb') as stream:
                sizes = partitions(stream.read(131072))
            assert 128 * 1024**2 in sizes and 4096 * 1024**2 in sizes, (image.name, sizes)
            images.append({'name': image.name, 'bytes': image.stat().st_size, 'partition_bytes': sizes})
    kernel = core / 'build_dir/target-x86_64_musl/linux-x86_64' / f'linux-{kernel_version}/.config'
    text = kernel.read_text(encoding='utf-8')
    flags = ['BPF', 'BPF_SYSCALL', 'BPF_JIT', 'DEBUG_INFO_BTF', 'CGROUP_BPF', 'NET_CLS_BPF', 'NET_ACT_BPF', 'TCP_CONG_BBR', 'NET_SCH_FQ', 'NET_SCHED', 'NET_CLS_ACT', 'NET_XGRESS', 'NET_NS', 'NF_TABLES_INET', 'NFT_CT', 'NFT_QUEUE', 'NETFILTER_NETLINK_QUEUE']
    assert all(re.search(r'^CONFIG_' + flag + r'=[ym]$', text, re.M) for flag in flags)
    root = core / 'build_dir/target-x86_64_musl/root-x86'
    assert (root / 'www/luci-static/resources/view/argon-config.js').is_file()
    # The source-built QuickStart and NJU feeds must reach the rootfs.
    feeds = (root / 'etc/apk/repositories.d/distfeeds.list').read_text(encoding='utf-8')
    feed_lines = [line.strip() for line in feeds.splitlines() if line.strip()]
    assert len(feed_lines) == 5, feed_lines
    assert all(line.startswith('https://mirror.nju.edu.cn/immortalwrt/releases/25.12.2/')
               and line.endswith('/packages.adb') for line in feed_lines), feed_lines
    quickstart = root / 'usr/sbin/quickstart'
    assert quickstart.is_file() and quickstart.stat().st_mode & 0o111, 'patched quickstart must be executable'
    with quickstart.open('rb') as installed, (core / 'files/usr/sbin/quickstart').open('rb') as compiled:
        assert hashlib.file_digest(installed, 'sha256').digest() == hashlib.file_digest(compiled, 'sha256').digest()
    assert b'https://mirror.nju.edu.cn/immortalwrt/' in quickstart.read_bytes()
    # One OAF menu entry only: no hidden alias, quickstart home card points at
    # /admin/services/oaf directly, and the asset version busts stale JS.
    oaf_ctrl = (root / 'usr/lib/lua/luci/controller/oaf.lua').read_text(encoding='utf-8')
    assert 'entry({"admin", "services", "oaf"' in oaf_ctrl
    assert '"admin", "services", "appfilter"' not in oaf_ctrl, 'duplicate OAF alias in rootfs'
    qs_app = (root / 'www/luci-static/quickstart/app.js').read_bytes()
    assert b'admin/services/appfilter' not in qs_app and b'admin/services/oaf' in qs_app
    qs_index = (root / 'www/luci-static/quickstart/index.js').read_text(encoding='utf-8')
    assert re.search(r'\./app\.js\?v=[\w-]+-r12', qs_index)
    qs_view = (root / 'usr/lib/lua/luci/view/quickstart/main.htm').read_text(encoding='utf-8')
    assert '0.18.0-r12' in qs_view
    # quickstart's LuCI menu is registered by probing the process and then
    # cached in /tmp. The shipped init must start before uhttpd and purge a
    # stale fallback menu (Home -> admin/status) on every service start.
    qs_init = root / 'etc/init.d/quickstart'
    assert qs_init.is_file() and qs_init.stat().st_mode & 0o111, 'quickstart init must be executable'
    qs_init_text = qs_init.read_text(encoding='utf-8')
    assert 'START=42' in qs_init_text, 'quickstart must start before uhttpd'
    assert 'rm -f /tmp/luci-indexcache.*.json' in qs_init_text, 'menu-cache self-heal missing'
    assert 'procd_set_param respawn' in qs_init_text
    assert '--http-unix /var/run/quickstart/http.sock' in qs_init_text
    for app in ['partexp', 'poweroffdevice']:
        menu = root / f'usr/share/luci/menu.d/luci-app-{app}.json'
        assert f'admin/system/{app}' in json.loads(menu.read_text(encoding='utf-8')), app
        translation = root / f'usr/lib/lua/luci/i18n/{app}.zh-cn.lmo'
        assert translation.is_file() and translation.stat().st_size > 0, app
    for relative in ['etc/config/turboacc', 'etc/init.d/turboacc', 'usr/lib/lua/luci/controller/turboacc.lua', 'usr/lib/lua/luci/model/cbi/turboacc.lua', 'usr/lib/lua/luci/i18n/turboacc.zh-cn.lmo']:
        assert (root / relative).is_file(), relative
    assert list((root / 'etc/rc.d').glob('S90turboacc')), 'TurboACC boot service must be enabled'
    for relative in ['etc/init.d/bbr', 'etc/config/bbr', 'www/luci-static/resources/view/network/bbr.js', 'usr/share/luci/menu.d/luci-app-bbr.json']:
        assert not (root / relative).exists(), relative
    config = (root / 'etc/config/turboacc').read_text(encoding='utf-8')
    for name in ['sw_flow', 'hw_flow', 'sfe_flow']:
        assert "option " + name + " '0'" in config, name
    assert "option fullcone_nat '1'" in config and "option bbr_cca '1'" in config
    init = (root / 'etc/init.d/turboacc').read_text(encoding='utf-8')
    assert 'firewall.@defaults[0].fullcone6' in init
    assert list((root / 'etc/rc.d').glob('S*passwall')), 'PassWall lifecycle entry must stay enabled'
    profile = (root / 'etc/uci-defaults/99-custom-build-profile').read_text()
    assert '/etc/init.d/passwall enable' in profile
    lmo = root / 'usr/lib/lua/luci/i18n/adguardhome.zh-cn.lmo'
    assert lmo.is_file() and lmo.stat().st_size > 0
    view = root / 'www/luci-static/resources/view/adguardhome/config.js'
    assert "_('Unknown version')" in view.read_text(encoding='utf-8')
    assert {'honk','luci-app-honk','luci-lib-daeuniverse','kmod-nft-queue','kmod-nfnetlink-queue'} <= names
    honk_config = (root / 'etc/config/honk').read_text()
    assert "option enabled '0'" in honk_config
    for rel in ['usr/bin/honk-core','usr/share/licenses/honk/LICENSE','usr/share/licenses/honk/doona/THIRD-PARTY-NOTICES.txt','www/luci-static/resources/view/honk/main.js','www/luci-static/resources/daeuniverse/service.js']:
        assert (root / rel).is_file(), rel
    binary = root / 'usr/bin/honk-core'
    version = subprocess.check_output([str(binary), '--version'], text=True).strip()
    honk_lock = json.loads((PROJECT / 'honk.lock.json').read_text(encoding='utf-8'))
    assert honk_lock['core_tag'].removeprefix('v') in version, version
    assert 'INTERP' not in subprocess.check_output(['readelf','-l',str(binary)],text=True)
    assert list((root / 'etc/rc.d').glob('S*honk'))
    menu = json.loads((root / 'usr/share/luci/menu.d/luci-app-honk.json').read_text())
    assert 'admin/services/honk' in menu
    assert {'appfilter','kmod-oaf','luci-app-oaf','luci-i18n-oaf-zh-cn'} <= names
    for rel in ['usr/bin/oafd','usr/bin/rule_manager','etc/init.d/appfilter','etc/oaf_version','etc/fwxd/feature.bin','etc/config/fwx','usr/lib/lua/luci/controller/oaf.lua','usr/lib/lua/luci/i18n/oaf.zh-cn.lmo']:
        assert (root/rel).is_file(), rel
    assert (root/'etc/oaf_version').read_text().strip()=='7.0.2'
    modules = root / 'lib/modules' / kernel_version
    assert list(modules.glob('oaf.ko'))
    assert list(modules.rglob('ath9k.ko')), 'ath9k.ko missing from rootfs'
    assert list(modules.rglob('ath9k_htc.ko')), 'ath9k_htc.ko missing from rootfs'
    assert list(root.rglob('htc_9271*.fw')), 'ath9k_htc firmware missing from rootfs'
    # prepare_rootfs enables every rc.common init script present in the rootfs
    # (upstream passes no service disable list), so S*appfilter is always part
    # of the image; the first-boot profile keeps appfilter in its enable list
    # so the service survives reboots like the rest of the bundle.
    assert 'appfilter' in profile.split()
    hnat=(root/'usr/bin/hnat.sh').read_text()
    assert not re.search(r'uci.*fullcone', hnat, re.I)
    assert {'luci-theme-maofan','luci-app-maofan','maofan-data','maofan-stun'} <= names
    assert (root/'www/luci-static/maofan').is_dir()
    assert (root/'usr/libexec/maofan-stun').is_file()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    for file in target.iterdir():
        if file.is_file():
            shutil.copy2(file, output / file.name)
    shutil.copy2(core / '.config', output / 'firmware.config')
    shutil.copy2(kernel, output / 'kernel.config')
    shutil.copy2(PROJECT / 'sources.lock.json', output / 'sources.lock.json')
    shutil.copy2(PROJECT / 'honk.lock.json', output / 'honk.lock.json')
    shutil.copy2(PROJECT / 'oaf.lock.json', output / 'oaf.lock.json')
    shutil.copy2(lmo, output / lmo.name)
    report = {'checked': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'baseline': source_lock['baseline'], 'profile': source_lock['profile'], 'packages': len(names), 'luci_apps': len(required_apps),
              'argon_config_bundled_in_theme': True,
              'expanded_network_packages_verified': len(network_packages),
              'images': images, 'kernel_flags_verified': flags, 'adguardhome_lmo_in_rootfs': True,
              'runtime_boot_tested_this_build': False, 'runtime_translation_http_tested_this_build': False}
    (output / 'build-verification.json').write_text(json.dumps(report, indent=2))
    sums = []
    for file in sorted(output.iterdir()):
        with file.open('rb') as stream:
            sums.append(hashlib.file_digest(stream, 'sha256').hexdigest() + '  ' + file.name)
    (output / 'artifact-sha256sums.txt').write_text('\n'.join(sums) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
