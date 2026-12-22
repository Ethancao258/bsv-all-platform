import hashlib,os,subprocess,sys,tempfile,zipfile
from pathlib import Path,PurePosixPath
def main():
 preflight=sys.argv[1:]==['--preflight']
 if sys.argv[1:]!=['--verify'] and not preflight and not (len(sys.argv)==4 and sys.argv[1:3]==['--install','--approve-scope'] and sys.argv[3]=='BSV-R5.3.7-L1-OPERATIONS'):
  raise SystemExit('Usage: python3 -IB package.zip --verify | --preflight | --install --approve-scope BSV-R5.3.7-L1-OPERATIONS')
 install=sys.argv[1]=='--install'
 if (install or preflight) and os.geteuid()!=0:raise SystemExit('ROOT_REQUIRED')
 os.umask(0o077)
 with tempfile.TemporaryDirectory(prefix='bsv-r537-',dir='/root' if (install or preflight) else None) as td:
  root=Path(td)
  with zipfile.ZipFile(sys.argv[0]) as z:
   seen=set();total=0
   for info in z.infolist():
    n=info.filename;p=PurePosixPath(n)
    if not n or p.is_absolute() or '..' in p.parts or '\\' in n or n in seen or info.is_dir() or (info.external_attr>>16)&0o170000==0o120000:
     raise SystemExit('INVALID_ARCHIVE')
    seen.add(n);total+=info.file_size
    if total>100_000_000:raise SystemExit('ARCHIVE_TOO_LARGE')
    dest=root/n;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(info))
  sums=root/'SHA256SUMS'
  expected={}
  for line in sums.read_text().splitlines():
   h,n=line.split('  ',1)
   if n in expected or n not in seen:raise SystemExit('INVALID_CHECKSUM_LIST')
   expected[n]=h
  if set(expected)!=seen-{'SHA256SUMS'}:raise SystemExit('INCOMPLETE_CHECKSUM_LIST')
  for n,h in expected.items():
   if hashlib.sha256((root/n).read_bytes()).hexdigest()!=h:raise SystemExit('CHECKSUM_MISMATCH '+n)
  subprocess.run([sys.executable,'-I','-B',str(root/'quality.py')],check=True)
  if sys.argv[1]=='--verify':print('ARCHIVE_VERIFIED',len(expected));return
  # Keep extracted program available for diagnostics if install fails.
  entry='preflight.py' if preflight else 'deploy.py'
  env=os.environ.copy();env['BSV_R537_PACKAGE_SHA256']=hashlib.sha256(Path(sys.argv[0]).read_bytes()).hexdigest()
  result=subprocess.run([sys.executable,'-I','-B',str(root/entry),*sys.argv[1:]],env=env)
  raise SystemExit(result.returncode)
if __name__=='__main__':main()
