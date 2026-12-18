"""User-level named-pipe integration with the disposable .NET test host only."""
from pathlib import Path
import subprocess,sys,time,os
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'src'))
from link import _request
app=[str(Path(os.environ['DOTNET_ROOT'])/('dotnet.exe' if os.name=='nt' else 'dotnet')) if os.environ.get("DOTNET_ROOT") else "dotnet",str(root/'native-tests/bin/Release/net10.0/NodeScopeTests.dll'),'--pipe']
with subprocess.Popen(app,stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,encoding='utf8') as host:
    try:
        while True:
            line=host.stdout.readline()
            if not line:raise RuntimeError("No host")
            if line.startswith("READY "):break
        _,sid,pid=line.split()
        assert int(pid)==host.pid
        def query(*args):
            time.sleep(.15)
            r=_request(sid,host.pid,*args)
            print(args[0] if args else 'ping',r['ok'],r['message'],flush=True)
            return r
        assert query()['active']=='101'
        assert query('activate','101',['102'])['active']=='102'
        assert not query('balance','101',['102','103'],'RoundRobin')['ok']
        g=query('balance','102',['102','103'],'RoundRobin')
        assert g['ok'] and g['active'] not in ('101','102','103')
        assert query('activate',g['active'],['101'])['active']=='101'
        host.wait(timeout=5)
    finally:
        if host.poll() is None: host.terminate()
