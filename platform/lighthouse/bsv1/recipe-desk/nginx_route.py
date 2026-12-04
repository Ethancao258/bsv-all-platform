"""Add a single route to the existing admin TLS vhost, with syntax-check and rollback."""
import re,subprocess,os
from pathlib import Path
import tempfile
marker="# BSV_RECIPE_DESK_V1"
route="\n    "+marker+"\n    location ^~ /recipes/ {\n        proxy_pass http://127.0.0.1:18769;\n        proxy_set_header Host $host;\n        proxy_set_header Authorization $http_authorization;\n        proxy_set_header Origin $http_origin;\n        client_max_body_size 256k;\n        proxy_read_timeout 15s;\n    }\n"
def main():
    dump=subprocess.run(["nginx","-T"],capture_output=True,text=True,check=True).stdout
    paths=re.findall(r"^# configuration file (/.+?):$",dump,re.M)
    candidates=[]
    for name in dict.fromkeys(paths):
        p=Path(name).resolve()
        if not p.is_file():continue
        raw=p.read_text()
        # Nginx brace tokens outside quoted strings/comments; only inspect server blocks.
        tokens=list(re.finditer(r"""#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[{}]|[^{}\s;#'"]+|;""",raw))
        stack=[]
        for i,t in enumerate(tokens):
            v=t.group()
            if v=="{":
                prev=tokens[i-1].group() if i else ""
                stack.append((prev,t.end()))
            elif v=="}" and stack:
                kind,start=stack.pop()
                if kind!="server":continue
                body=raw[start:t.start()]
                if not re.search(r"(?m)^\s*server_name\s+[^;]*\badmin\.bsvm\.cn\b[^;]*;",body):continue
                if not re.search(r"(?m)^\s*listen\s+[^;]*\b443\b[^;]*;",body):continue
                candidates.append((p,start,body,raw))
    unique={(str(p),start):(p,start,body,raw) for p,start,body,raw in candidates}
    if len(unique)!=1:raise SystemExit("NGINX_ADMIN_TLS_VHOST_AMBIGUOUS: no existing config changed")
    p,start,body,raw=next(iter(unique.values()))
    if marker in body:
        if route.strip() not in body:raise SystemExit("NGINX_EXISTING_ROUTE_DIFFERS")
        subprocess.run(["nginx","-t"],check=True);subprocess.run(["systemctl","reload","nginx"],check=True);return
    if re.search(r"\blocation\s+[^;{}]*?/recipes/?\s*\{",body):raise SystemExit("NGINX_RECIPE_ROUTE_CONFLICT")
    backup=Path("/etc/bsv-recipe-desk/nginx-original.conf")
    if not backup.exists():backup.write_text(raw);os.chmod(backup,0o600)
    mode=p.stat().st_mode&0o777
    def replace(content):
        fd,tmp=tempfile.mkstemp(prefix=".bsv-recipe-",dir=p.parent)
        try:
            with os.fdopen(fd,"w") as f:f.write(content);f.flush();os.fsync(f.fileno())
            os.chmod(tmp,mode);os.replace(tmp,p)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    replace(raw[:start]+route+raw[start:])
    try:
        subprocess.run(["nginx","-t"],check=True);subprocess.run(["systemctl","reload","nginx"],check=True)
    except Exception:
        replace(raw);subprocess.run(["nginx","-t"],check=True);subprocess.run(["systemctl","reload","nginx"],check=True);raise
    print("NGINX_RECIPE_ROUTE_READY")
if __name__=="__main__":main()
