#!/usr/bin/env python3
"""Read-only MCP/OAuth diagnostic; no credentials required."""
import json, ssl, socket, urllib.request, urllib.error, sys
from urllib.parse import urlparse
BASE = (sys.argv[1] if len(sys.argv)>1 else 'https://dev.bridge.blacksheep-node-c04fe.com').rstrip('/')
MCP = BASE + '/mcp.php'
results=[]
def check(name, url, payload=None):
    headers={'Accept':'application/json, text/event-stream','User-Agent':'BridgeDiagnostic/1.0'}
    if payload is not None: headers.update({'Content-Type':'application/json','MCP-Protocol-Version':'2025-03-26'})
    req=urllib.request.Request(url,headers=headers,data=json.dumps(payload).encode() if payload is not None else None)
    try:
        with urllib.request.urlopen(req,timeout=12) as r: status,h,body=r.status,r.headers,r.read(30000)
    except urllib.error.HTTPError as e: status,h,body=e.code,e.headers,e.read(30000)
    except Exception as e:
        results.append((name,'ERROR',str(e)));return None,None
    try: data=json.loads(body)
    except Exception: data={}
    auth=h.get('WWW-Authenticate','')
    results.append((name,str(status),('challenge: '+auth[:180]) if auth else ''))
    return status,data
try:
    host=urlparse(BASE).hostname
    ip=socket.getaddrinfo(host,443)[0][4][0]
    results.append(('DNS','PASS',ip))
    with socket.create_connection((host,443),timeout=10) as s:
        with ssl.create_default_context().wrap_socket(s,server_hostname=host) as t:
            results.append(('TLS','PASS',t.version()))
except Exception as e: results.append(('DNS/TLS','ERROR',str(e)))
init={'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'bridge-diagnostic','version':'1.0'}}}
check('MCP initialize',MCP,init)
check('MCP tools/list',MCP,{'jsonrpc':'2.0','id':2,'method':'tools/list','params':{}})
check('MCP protected call',MCP,{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'bridge_projects','arguments':{}}})
for path in ('/.well-known/oauth-protected-resource','/.well-known/oauth-protected-resource/mcp.php','/.well-known/oauth-authorization-server'):
    check('Discovery '+path,BASE+path)
print('BRIDGE DEV OAUTH DIAGNOSTIC')
for name,status,detail in results: print(f'{name}: {status} {detail}')
print('HTTP 401 is not a completed OAuth login. HTTP 404 may require alternate discovery URLs or routing inspection.')
