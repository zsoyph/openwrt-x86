#!/usr/bin/env python3
"""Verify Rust distribution archives, retaining normal Host/Install."""
import hashlib,json,pathlib,shutil,sys,os
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def archives(folder):
 files=sorted(folder.glob('*.tar.gz'))
 for prefix in ['rustc-','rust-std-','cargo-','llvm-tools-','rust-src-']:
  if not any(p.name.startswith(prefix) for p in files):raise ValueError('incomplete distribution: '+prefix)
 return files
def main():
 if sys.argv[1]=='identity':
  root=pathlib.Path(sys.argv[2]);paths=[root/x for x in ['sources.lock.json','updates.lock.json','configs/x86-64.config','scripts/rust-dist-cache.py']]
  paths+=list((root/'patches').rglob('*'))+list((root/'overlays').rglob('*'))
  h=hashlib.sha256()
  for f in sorted(x for x in paths if x.is_file()):h.update(f.relative_to(root).as_posix().encode()+b'\0'+f.read_bytes())
  print(h.hexdigest());return 0
 identity=os.environ.get('RUST_DIST_CACHE_KEY')
 if not identity:raise ValueError('RUST_DIST_CACHE_KEY must be configured')
 action,cache,destination=sys.argv[1:];cache=pathlib.Path(cache);destination=pathlib.Path(destination)
 if action=='restore':
  try:
   record=json.loads((cache/'sha256.json').read_text());files=archives(cache)
   if record.get('identity')!=identity:raise ValueError('build input identity mismatch')
   meta=record['archives']
   if not meta or set(meta)!={p.name for p in files}:raise ValueError('archive set mismatch')
   for f in files:
    if digest(f)!=meta[f.name]:raise ValueError('checksum mismatch: '+f.name)
   destination.mkdir(parents=True,exist_ok=True)
   for f in files:shutil.copy2(f,destination/f.name)
   print('Rust distribution cache verified and restored');return 0
  except (OSError,ValueError,TypeError) as e:print('Rust cache miss; build from source: '+str(e));return 1
 if action=='save':
  files=archives(destination);cache.mkdir(parents=True,exist_ok=True);meta={}
  for f in files:
   target=cache/f.name;shutil.copy2(f,target);meta[f.name]=digest(target)
  tmp=cache/'sha256.json.tmp';tmp.write_text(json.dumps({'identity':identity,'archives':meta},sort_keys=True));tmp.replace(cache/'sha256.json')
  print('Rust distribution cache saved');return 0
 raise ValueError('unknown action')
if __name__=='__main__':sys.exit(main())

