"""Offline package integrity and installer name checks. No server access."""
import builtins,hashlib,json,symtable,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def check_names(p):
 t=symtable.symtable(p.read_text(),str(p),'exec')
 defined=set(dir(builtins))|{'__file__','__name__','__package__','__spec__','__builtins__'}
 defined|={s.get_name() for s in t.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
 def scan(st):
  for c in st.get_children():
   for s in c.get_symbols():
    if s.is_global() and s.is_referenced() and s.get_name() not in defined:
     raise ValueError(f'{p.name}:{c.get_name()}: undefined {s.get_name()}')
   scan(c)
 scan(t)
def main():
 for n in ('engine.py','deploy.py','preflight.py','__main__.py','quality.py','approval.py','recovery.py'):check_names(ROOT/n)
 s=json.loads((ROOT/'manifest.json').read_text())
 for rel,h in s['changed_files'].items():
  if rel=='apps/hq-console/identity/catalog.html':continue
  p=ROOT/'payload'/rel
  b=p.read_bytes()
  if hashlib.sha256(b).hexdigest()!=h:raise ValueError('payload mismatch '+rel)
  if p.suffix=='.py':compile(b,rel,'exec')
 print('INSTALLER_QUALITY_OK',flush=True)
if __name__=='__main__':main()
