#!/usr/bin/python3
"""Offline calculator for hosts where bubblewrap cannot initialize a net namespace.
Keep mount/user/pid/ipc/uts isolation; deny ALL socket creation with seccomp.
No fallback to unsandboxed Office; never run as root.
"""
import argparse,ctypes,errno,os,shutil,subprocess,tempfile
from pathlib import Path

def offline_filter(fd):
    lib=ctypes.CDLL("libseccomp.so.2",use_errno=True)
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_release.argtypes=[ctypes.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint];lib.seccomp_rule_add.restype=ctypes.c_int
    lib.seccomp_export_bpf.argtypes=[ctypes.c_void_p,ctypes.c_int];lib.seccomp_export_bpf.restype=ctypes.c_int
    ctx=lib.seccomp_init(0x7fff0000)
    if not ctx:raise RuntimeError("SECCOMP_INIT_FAILED")
    try:
        # No network or external Unix socket creation; socketpair is local IPC.
        # io_uring and fd stealing cannot bypass socket creation prohibition.
        for name in (b"socket",b"socketcall",b"io_uring_setup",b"pidfd_getfd",b"ptrace",b"process_vm_readv",b"process_vm_writev",b"bpf"):
            nr=lib.seccomp_syscall_resolve_name(name)
            if nr<0:
                if name==b"socket":raise RuntimeError("SECCOMP_SOCKET_UNRESOLVED")
                continue
            if lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:raise RuntimeError("SECCOMP_RULE_FAILED")
        if lib.seccomp_export_bpf(ctx,fd)!=0:raise RuntimeError("SECCOMP_EXPORT_FAILED")
    finally:lib.seccomp_release(ctx)

def sandbox(root,program,timeout):
    with tempfile.TemporaryFile() as filt:
        offline_filter(filt.fileno());filt.seek(0)
        cmd=["/usr/bin/bwrap","--unshare-user","--unshare-pid","--unshare-ipc","--unshare-uts",
             "--die-with-parent","--new-session","--cap-drop","ALL",
             "--ro-bind","/usr","/usr","--symlink","usr/lib","/lib","--symlink","usr/lib64","/lib64",
             "--symlink","usr/bin","/bin","--proc","/proc","--dev","/dev","--tmpfs","/tmp","--dir","/etc",
             "--bind",str(root),"/work","--chdir","/work","--clearenv","--setenv","HOME","/work/home",
             "--setenv","PATH","/usr/bin:/bin","--setenv","LANG","C.UTF-8","--seccomp",str(filt.fileno())]
        for p in ("/etc/fonts","/etc/ld.so.cache","/etc/localtime"):
            if Path(p).exists():cmd+=["--ro-bind",p,p]
        subprocess.run(cmd+program,check=True,timeout=timeout,stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,pass_fds=(filt.fileno(),))

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    if os.geteuid()==0:raise PermissionError("never run Office as root")
    for tool in ("/usr/bin/bwrap","/usr/bin/libreoffice","/usr/bin/python3"):
        if not Path(tool).is_file():raise RuntimeError("SANDBOX_DEPENDENCY_MISSING")
    with tempfile.TemporaryDirectory(prefix="bsv-office-offline-") as tmp:
        root=Path(tmp)
        for sub in ("in","out","home"):(root/sub).mkdir()
        shutil.copyfile(a.input,root/"in/source.xlsx")
        # Probe both Internet and abstract/local IPC socket denial in the exact sandbox.
        probe="import socket,errno\nfor family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):\n try:\n  s=socket.socket(family,socket.SOCK_STREAM);s.close();raise SystemExit(71)\n except OSError as e:\n  if e.errno!=errno.EPERM:raise\n"
        sandbox(root,["/usr/bin/python3","-c",probe],8)
        sandbox(root,["/usr/bin/libreoffice","-env:UserInstallation=file:///work/home/profile","--headless","--nologo","--nodefault","--norestore","--convert-to","xlsx","--outdir","/work/out","/work/in/source.xlsx"],40)
        result=root/"out/source.xlsx"
        if result.is_symlink() or not result.is_file() or result.stat().st_size>50*1024*1024:raise RuntimeError("CALC_OUTPUT_INVALID")
        with result.open("rb") as src,a.output.open("xb") as dst:shutil.copyfileobj(src,dst)
if __name__=="__main__":main()
