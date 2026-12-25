import json,subprocess,shutil,gzip
from pathlib import Path
root=Path(__file__).resolve().parents[1]
core=root/'work/openwrt'
out=root/'output'
target=core/'bin/targets/x86/64'
subprocess.run(['sha256sum','-c','sha256sums'],cwd=target,check=True)
manifest=next(target.glob('*.manifest'))
versions=dict(line.split(' - ',1) for line in manifest.read_text().splitlines())
for name, expected in json.loads((root/'sources.lock.json').read_text())['quickstart_versions'].items():
    assert versions.get(name)==expected,(name,versions.get(name),expected)
apps=json.loads((root/'migration/selected-packages.json').read_text())['apps']
required=set(apps)|set((root/'configs/required.list').read_text().split())
assert required<=versions.keys(), sorted(required-versions.keys())
assert not any('tables-legacy' in x or 'bandix-plus' in x for x in versions)
for name,v in json.loads((root/'migration/reference-r12/updates.lock.json').read_text())['frozen_versions'].items():
    assert versions.get(name)==v,(name,versions.get(name),v)
kernel=next(core.glob('build_dir/target-*/linux-x86_64/linux-6.18.67/.config'))
for flag in 'BPF_SYSCALL BPF_JIT CGROUP_BPF DEBUG_INFO_BTF BPF_EVENTS NF_CONNTRACK_CHAIN_EVENTS SENSORS_CORETEMP SENSORS_K10TEMP'.split():
    assert 'CONFIG_'+flag+'=y' in kernel.read_text().splitlines(),flag
assert list(core.glob('build_dir/target-*/root-x86/usr/lib/lua/luci/i18n/adguardhome*.lmo')) or list(core.glob('build_dir/target-*/root-*/**/adguardhome*.lmo'))
out.mkdir(exist_ok=True)
for fs in ['ext4','squashfs']:
    for boot in ['combined','combined-efi']:
        img=next(target.glob('*generic-'+fs+'-'+boot+'.img.gz'))
        subprocess.run(['gzip','-t',str(img)],check=True)
        shutil.copyfile(img,out/img.name)
for src in [manifest,root/'sources.lock.json',root/'work/preparation.json']:
    shutil.copy(src,out)
shutil.copy(kernel,out/'kernel.config')
shutil.copy(core/'.config',out/'build.config')
with (out/'sha256sums').open('w') as f:
    subprocess.run(['sha256sum']+sorted(x.name for x in out.iterdir() if x.name!='sha256sums'),cwd=out,stdout=f,check=True)
subprocess.run(['sha256sum','-c','sha256sums'],cwd=out,check=True)
