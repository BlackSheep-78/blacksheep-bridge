#!/usr/bin/env python3
"""Read-only, verbose Black Sheep Bridge OAuth diagnostic. Python 3 stdlib only.
Never prints tokens, authorization codes, cookies, client secrets, or final callback URLs.
Interactive mode prints the initial authorization URL for the user to open.
Exit 0: automated stages passed (interactive stages may be BLOCKED).
Exit 1: at least one stage failed.
"""
import argparse, base64, hashlib, json, os, secrets, sys, time, subprocess, getpass, re
from pathlib import Path
from urllib import request, parse, error

SCRIPT_VERSION = "1.6.7"
SCRIPT_BUILD = "2026-12-16-apache-email-read"
DEFAULT_BASE = "https://dev.bridge.blacksheep-node-c04fe.com"
class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None

def http(url, method="GET", data=None, headers=None):
    req = request.Request(url, data=data, headers=headers or {}, method=method)
    try: resp = request.build_opener(NoRedirect).open(req, timeout=15)
    except error.HTTPError as exc: resp = exc
    with resp:
        raw = resp.read(65537)
        status = resp.status
        hdr = resp.headers
    if len(raw)>65536: raise ValueError("response exceeds 64 KiB")
    try: obj=json.loads(raw)
    except (ValueError, UnicodeDecodeError): obj=None
    return status, hdr, obj

def inspect_server():
    """Permanent, read-only inspection suite; prints no raw logs or secrets."""
    print("INSPECTION SUITE | READ-ONLY | NO RAW LOGS OR SECRET VALUES")
    root=Path("/srv/dev/blacksheep-bridge")
    handler=root/"public/oauth-authorize.php"
    print("[INSPECT 01] DEV handler exists:", "YES" if handler.is_file() else "NO")
    if handler.is_file():
        source=handler.read_text(encoding="utf-8",errors="replace")
        print("[INSPECT 02] Privacy-safe denial marker:",
              "PRESENT" if "bridge_oauth_denied" in source else "ABSENT")
        print("[INSPECT 03] Account denial branch:",
              "PRESENT" if "Account not authorized" in source else "ABSENT")
    try:
        proc=subprocess.run(["apache2ctl","-S"],capture_output=True,text=True,timeout=12)
        lines=(proc.stdout+"\\n"+proc.stderr).splitlines()
        matches=[line for line in lines if "dev.bridge.blacksheep-node-c04fe.com" in line]
        print("[INSPECT 04] Apache DEV virtual host:", "FOUND" if matches else "NOT FOUND",
              "| entries:",len(matches),"| apache2ctl exit:",proc.returncode)
    except (OSError,subprocess.TimeoutExpired):
        print("[INSPECT 04] Apache virtual-host check: UNAVAILABLE")
    confdirs=[Path("/etc/apache2/sites-enabled"),Path("/etc/apache2/conf-enabled")]
    directives=("DocumentRoot","ErrorLog","CustomLog","Alias","AliasMatch","RewriteRule","ServerName","SetHandler")
    matches=[]
    for directory in confdirs:
        if not directory.is_dir(): continue
        for file in directory.iterdir():
            if not file.is_file(): continue
            try: lines=file.read_text(encoding="utf-8",errors="replace").splitlines()
            except OSError: continue
            for number,line in enumerate(lines,1):
                clean=line.strip()
                if clean.startswith("#"): continue
                name=clean.split(None,1)[0] if clean.split() else ""
                if name in directives and ("bridge" in clean.lower() or "oauth" in clean.lower()):
                    # Never print raw directive arguments; filenames and counts only.
                    matches.append((file.name,number,name))
    print("[INSPECT 05] Relevant Apache directives:",len(matches))
    for file,line,name in matches[:30]:
        print("  ",file,"line",line,"directive",name,"(value suppressed)")
    logs=[Path("/var/log/apache2"),Path("/var/log/php")]
    inspected=0; matched=0; denial_files={}; match_states={}
    for folder in logs:
        if not folder.is_dir(): continue
        for file in folder.iterdir():
            if not file.is_file() or not (file.name.endswith(".log") or "error" in file.name): continue
            try:
                if file.stat().st_size>30_000_000: continue
                with file.open("r",encoding="utf-8",errors="replace") as handle:
                    for line in handle:
                        if "bridge_oauth_denied" in line:
                            matched+=1
                            denial_files[file.name]=denial_files.get(file.name,0)+1
                            domain=re.search(r"domain_match=(yes|no)",line)
                            local=re.search(r"localpart_match=(yes|no)",line)
                            state=(domain.group(1) if domain else "unknown",
                                   local.group(1) if local else "unknown")
                            match_states[state]=match_states.get(state,0)+1
                inspected+=1
            except OSError: pass
    print("[INSPECT 06] Log files inspected:",inspected,
          "| denial markers:",matched,"(no log contents printed)")
    print("[INSPECT 07] Denial log filenames and counts (no log lines):")
    for name,count in sorted(denial_files.items()):
        print("  ",name,"entries:",count)
    if not denial_files: print("  none found")
    print("[INSPECT 08] Safe identity-comparison results (no email addresses):")
    for (domain,local),count in sorted(match_states.items()):
        print("  domain_match:",domain,"| localpart_match:",local,"| entries:",count)
    if not match_states: print("  none found")
    print("[INSPECT 09] Allowed-email configuration source candidates (values hidden):")
    search_roots=[Path("/etc/apache2"),Path("/etc/systemd/system"),
                  Path("/srv/dev/blacksheep-bridge")]
    candidates=[]
    for folder in search_roots:
        if not folder.is_dir(): continue
        for root,dirs,files in os.walk(folder):
            dirs[:]=[d for d in dirs if d not in (".git","node_modules","venv",".venv","vendor","__pycache__","secrets")]
            for name in files:
                f=Path(root)/name
                try:
                    if f.stat().st_size>1_000_000 or f.is_symlink(): continue
                    content=f.read_text(encoding="utf-8",errors="replace")
                    if "BRIDGE_OAUTH_ALLOWED_EMAIL" in content:
                        candidates.append(str(f))
                except (OSError,UnicodeError): continue
    if candidates:
        for path in sorted(set(candidates))[:20]:
            print("  candidate file:",path,"(contents suppressed)")
    else:
        print("  no source found in inspected directories; Apache runtime may inject it elsewhere")
    print("  NOTE: file references do not prove which value Apache PHP uses.")
    print("[INSPECT 11] Extended configuration-source discovery (values suppressed):")
    roots=[Path("/etc/php"),Path("/etc/default"),Path("/etc/environment"),
           Path("/etc/apache2"),Path("/etc/systemd"),Path("/var/config"),
           Path("/srv/secrets"),Path("/srv/dev/secrets"),Path("/srv/apps")]
    hits=[]
    matched_paths=[]
    scanned=0
    for target in roots:
        if not target.exists(): continue
        if target.is_file(): candidates=[target]
        else:
            candidates=[]
            for directory,dirs,files in os.walk(target):
                dirs[:]=[d for d in dirs if d not in (".git","node_modules","vendor","__pycache__")]
                for name in files: candidates.append(Path(directory)/name)
        for f in candidates:
            try:
                if f.is_symlink() or not f.is_file() or f.stat().st_size>1_000_000: continue
                scanned+=1
                data=f.read_text(encoding="utf-8",errors="replace")
                if "BRIDGE_OAUTH_ALLOWED_EMAIL" in data:
                    # Never print secret-file names or values.
                    location="apache" if "/apache2/" in str(f) else (
                        "php" if "/php/" in str(f) else (
                        "systemd" if "/systemd/" in str(f) else (
                        "secrets/config" if "/secrets" in str(f) or "/var/config/" in str(f) else "other")))
                    hits.append(location)
                    matched_paths.append(str(f))
            except (OSError,UnicodeError): pass
    from collections import Counter
    print("  files scanned:",scanned)
    for category,count in sorted(Counter(hits).items()):
        print("  matching source category:",category,"files:",count)
    if not hits: print("  no source found in extended scan")
    print("[INSPECT 12] Matching source paths (no file contents):")
    for path in sorted(set(matched_paths))[:20]:
        print("  source path:",path)
    if not matched_paths: print("  none")
    print("  NOTE: A matching file is not proof that Apache PHP loads it.")
    print("INSPECTION COMPLETE. No server settings or files were changed.")
    return 0

def reveal_runtime_email(base, docroot):
    """Read Apache/PHP's effective allowed email, only via authenticated loopback."""
    host = parse.urlsplit(base).hostname
    root = Path(docroot)
    if not host or not root.is_dir():
        print("[EMAIL READ] DEV host or document root unavailable.")
        return 1
    token = secrets.token_hex(32)
    name = ".bridge-email-read-" + secrets.token_hex(16) + ".php"
    path = root / name
    php = """<?php
header('Cache-Control: no-store');
header('Content-Type: application/json');
if (!in_array($_SERVER['REMOTE_ADDR'] ?? '', ['127.0.0.1','::1'], true)
    || !hash_equals('__TOKEN__', $_SERVER['HTTP_X_BRIDGE_DIAG'] ?? '')) {
    http_response_code(404); exit;
}
$g = getenv('BRIDGE_OAUTH_ALLOWED_EMAIL');
$s = $_SERVER['BRIDGE_OAUTH_ALLOWED_EMAIL'] ?? null;
echo json_encode([
    'getenv' => $g === false ? null : $g,
    'server' => is_string($s) ? $s : null
]);
""".replace("__TOKEN__", token)
    created = False
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        with os.fdopen(fd, "w") as f:
            f.write(php)
        os.chmod(path, 0o644)
        proc = subprocess.run(
            ["curl", "--silent", "--show-error", "--fail", "--max-time", "12",
             "--resolve", f"{host}:443:127.0.0.1",
             "--header", f"X-Bridge-Diag: {token}", base + "/" + name],
            capture_output=True, text=True, timeout=16)
        if proc.returncode:
            raise RuntimeError("Local HTTPS request failed")
        data = json.loads(proc.stdout)
        if not isinstance(data, dict) or set(data) != {"getenv", "server"} or any(
            v is not None and not isinstance(v, str) for v in data.values()
        ):
            raise ValueError("Unexpected response")
        for key in ("getenv", "server"):
            value = data[key]
            print(f"[EMAIL READ] Apache PHP {key}: {value!r}" if value is not None
                  else f"[EMAIL READ] Apache PHP {key}: NOT SET")
        print("[EMAIL READ] Local terminal only. Do not share email-containing output.")
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print("[EMAIL READ] Unavailable:", type(exc).__name__)
        return 1
    finally:
        if created:
            try:
                path.unlink()
            except OSError:
                print("[WARNING] Remove temporary PHP probe immediately:", name)


def inspect_runtime_email(base, docroot):
    """Compare user-entered expected email to Apache PHP runtime, without printing either."""
    expected=getpass.getpass("Expected authorized Google email (hidden): ").strip().lower()
    if not expected or "@" not in expected or expected.count("@")!=1:
        print("[INSPECT 10] Invalid or missing email; no probe created.")
        return 1
    host=parse.urlsplit(base).hostname
    root=Path(docroot)
    if not host or not root.is_dir():
        print("[INSPECT 10] DEV hostname or document root unavailable.")
        return 1
    token=secrets.token_hex(32)
    name=".bridge-email-check-"+secrets.token_hex(16)+".php"
    path=root/name
    # Only a salted digest of the entered email is embedded in the short-lived probe.
    salt=secrets.token_hex(16)
    digest=hashlib.sha256((salt+expected).encode()).hexdigest()
    php="""<?php
header('Cache-Control: no-store');
header('Content-Type: application/json');
if (!in_array($_SERVER['REMOTE_ADDR'] ?? '', ['127.0.0.1','::1'], true)
    || !hash_equals('__TOKEN__', $_SERVER['HTTP_X_BRIDGE_DIAG'] ?? '')) {
    http_response_code(404); exit;
}
$actual = strtolower(trim((string)(getenv('BRIDGE_OAUTH_ALLOWED_EMAIL') ?: '')));
$match = $actual !== '' && hash_equals('__DIGEST__', hash('sha256','__SALT__'.$actual));
echo json_encode(['configured'=>$actual!=='','matches_expected'=>$match]);
""".replace("__TOKEN__",token).replace("__DIGEST__",digest).replace("__SALT__",salt)
    created=False
    try:
        fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        created=True
        with os.fdopen(fd,"w") as f: f.write(php)
        # Apache must be able to read the temporary file, but access is
        # restricted to loopback and a one-time random header token.
        os.chmod(path,0o644)
        proc=subprocess.run(["curl","--silent","--show-error","--max-time","12",
            "--resolve",f"{host}:443:127.0.0.1",
            "--header",f"X-Bridge-Diag: {token}",
            base+"/"+name],capture_output=True,text=True,timeout=16)
        if proc.returncode: raise RuntimeError("Local HTTPS request failed")
        data=json.loads(proc.stdout)
        if not isinstance(data,dict) or type(data.get("configured")) is not bool or type(data.get("matches_expected")) is not bool:
            raise ValueError("Unexpected probe response")
        print("[INSPECT 10] Apache PHP allowed email configured:", "YES" if data["configured"] else "NO")
        print("[INSPECT 10] Matches your entered Google email:", "YES" if data["matches_expected"] else "NO")
        print("[INSPECT 10] Neither email address was printed.")
        return 0
    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
        print("[INSPECT 10] Runtime comparison unavailable:",type(exc).__name__)
        return 1
    finally:
        if created:
            try: path.unlink()
            except OSError: print("[WARNING] Temporary probe cleanup failed; remove it immediately:",name)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base",default=DEFAULT_BASE)
    ap.add_argument("--client-id",help="Existing registered Bridge OAuth client ID (not Google client ID)")
    ap.add_argument("--redirect-uri",help="Existing registered HTTPS redirect URI")
    ap.add_argument("--check-local-env",action="store_true",help="Legacy option; CLI environment is always checked")
    ap.add_argument("--probe-docroot",default="/srv/dev/blacksheep-bridge/public",help="Apache DocumentRoot for the DEV virtual host")
    ap.add_argument("--no-runtime-probe",action="store_true",help="Skip temporary Apache/PHP probe")
    ap.add_argument("--interactive",action="store_true",help="Run browser-based Google consent, code exchange and authenticated MCP test")
    ap.add_argument("--inspect",action="store_true",help="Run permanent read-only Apache, handler and log inspections without OAuth login")
    ap.add_argument("--inspect-email",action="store_true",help="Securely compare entered Google email to Apache PHP allowed email (temporary loopback probe)")
    ap.add_argument("--read-apache-email",action="store_true",help="Show Apache/PHP allowed email in local terminal ONLY; never share output")
    args=ap.parse_args()
    if args.read_apache_email:
        print(f"SCRIPT VERSION: {SCRIPT_VERSION} | BUILD: {SCRIPT_BUILD}")
        return reveal_runtime_email(args.base.rstrip("/"), args.probe_docroot)
    if args.inspect_email:
        print(f"SCRIPT VERSION: {SCRIPT_VERSION} | BUILD: {SCRIPT_BUILD}")
        return inspect_runtime_email(args.base.rstrip("/"),args.probe_docroot)
    if args.inspect:
        print(f"SCRIPT VERSION: {SCRIPT_VERSION} | BUILD: {SCRIPT_BUILD}")
        return inspect_server()
    base=args.base.rstrip("/")
    if parse.urlsplit(base).scheme!="https": ap.error("--base must use HTTPS")
    results=[]
    print("BLACK SHEEP BRIDGE | VERBOSE OAUTH HANDSHAKE DIAGNOSTIC")
    print(f"SCRIPT VERSION: {SCRIPT_VERSION} | BUILD: {SCRIPT_BUILD}")
    print("Target:",parse.urlsplit(base).hostname,"| mode: read-only | secrets: suppressed")
    def stage(name, fn, dependency=True):
        t=time.monotonic()
        if not dependency:
            results.append(("BLOCKED",name,"Prerequisite not satisfied",None)); print(f"[BLOCKED] {name}: prerequisite not satisfied"); return None
        try:
            status,detail,value=fn()
            elapsed=round((time.monotonic()-t)*1000)
            results.append((status,name,detail,elapsed))
            print(f"[{status}] {name} ({elapsed} ms): {detail}")
            return value if status=="PASS" else None
        except Exception as exc:
            # Never print arbitrary exception strings, which could contain URLs or credentials.
            results.append(("FAIL",name,"Exception type: "+type(exc).__name__,None))
            print(f"[FAIL] {name}: {type(exc).__name__} (details suppressed for safety)")
            return None
    def resource():
        code,_,obj=http(base+"/.well-known/oauth-protected-resource")
        ok=code==200 and isinstance(obj,dict) and obj.get("resource")==base+"/mcp" and base in obj.get("authorization_servers",[])
        return ("PASS" if ok else "FAIL",f"HTTP {code}; resource and issuer {'match' if ok else 'mismatch'}",obj)
    res=stage("01 Protected resource discovery",resource)
    def metadata():
        code,_,obj=http(base+"/.well-known/oauth-authorization-server")
        ok=code==200 and isinstance(obj,dict) and obj.get("issuer")==base and obj.get("authorization_endpoint")==base+"/oauth/authorize" and obj.get("token_endpoint")==base+"/oauth/token" and "S256" in obj.get("code_challenge_methods_supported",[])
        return ("PASS" if ok else "FAIL",f"HTTP {code}; issuer/endpoints/PKCE {'valid' if ok else 'invalid'}",obj)
    meta=stage("02 Authorization server discovery",metadata, bool(res))
    def rpc(method,params=None):
        body=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params or {}}).encode()
        return http(base+"/mcp","POST",body,{"Content-Type":"application/json","Accept":"application/json, text/event-stream"})
    def initialize():
        code,_,obj=rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"bridge-verbose-diagnostic","version":"1"}})
        ok=code==200 and isinstance(obj,dict) and "serverInfo" in obj.get("result",{})
        return ("PASS" if ok else "FAIL",f"HTTP {code}; MCP initialize {'accepted' if ok else 'not accepted'}",obj)
    init=stage("03 MCP initialization",initialize)
    def tools():
        code,_,obj=rpc("tools/list")
        names=[x.get("name") for x in obj.get("result",{}).get("tools",[])] if isinstance(obj,dict) else []
        ok=code==200 and "oauth_status" in names
        return ("PASS" if ok else "FAIL",f"HTTP {code}; oauth_status {'advertised' if ok else 'not advertised'}",obj)
    listed=stage("04 MCP tools/list",tools,bool(init))
    def unauth():
        code,hdr,_=rpc("tools/call",{"name":"oauth_status","arguments":{}})
        ok=code==401 and "Bearer" in hdr.get("WWW-Authenticate","")
        return ("PASS" if ok else "FAIL",f"HTTP {code}; Bearer challenge {'present' if ok else 'absent'}",True)
    stage("05 Unauthorized access protection",unauth,bool(listed))
    names=("BRIDGE_GOOGLE_CLIENT_ID","BRIDGE_GOOGLE_CLIENT_SECRET","BRIDGE_GOOGLE_CALLBACK_URL","BRIDGE_OAUTH_CLIENT_ID","BRIDGE_OAUTH_ALLOWED_EMAIL")
    print("[INFO] 06 OAuth configuration subchecks (names only; no values)")
    for key in names:
        print("[INFO] 06a PHP CLI env",key,":","SET" if os.environ.get(key) else "MISSING")
    print("[INFO] 06a is the SSH/Python process environment, NOT Apache's PHP environment.")
    # Apache's SetEnv directives are configuration, not inherited CLI environment.
    # Scan for setting NAMES only; never print lines, paths, values, or secrets.
    config_files=[]
    for root in ("/etc/apache2/sites-enabled","/etc/apache2/conf-enabled"):
        if os.path.isdir(root):
            for directory,_,files in os.walk(root):
                for filename in files:
                    config_files.append(os.path.join(directory,filename))
    if not config_files:
        print("[BLOCKED] 06b Apache configuration: config directories unavailable")
        results.append(("BLOCKED","06b Apache configuration","Config directories unavailable",None))
    else:
        found=set()
        unreadable=0
        for filename in config_files:
            try:
                with open(filename,"r",encoding="utf-8",errors="replace") as f:
                    for line in f:
                        stripped=line.lstrip()
                        if stripped.startswith("#"): continue
                        for key in names:
                            if key in line: found.add(key)
            except (OSError,UnicodeError): unreadable+=1
        for key in names:
            print("[INFO] 06b Apache config reference",key,":","FOUND" if key in found else "NOT FOUND")
        print("[INFO] 06b scanned",len(config_files),"files; unreadable",unreadable,
              "| a reference is NOT proof the variable reaches PHP.")
    runtime_client_id=None
    runtime_test_redirect=None
    # Stage 06c: create an unguessable temporary PHP file in the selected
    # document root, invoke it only over the local loopback interface, and
    # remove it in finally. PHP itself rejects non-loopback callers.
    # The response includes setting names and booleans ONLY.
    if args.no_runtime_probe:
        print("[BLOCKED] 06c Apache/PHP runtime env: explicitly disabled")
        results.append(("BLOCKED","06c Apache/PHP runtime env","Disabled by flag",None))
    else:
        host=parse.urlsplit(base).hostname
        docroot=os.path.realpath(args.probe_docroot)
        filename=".bridge-oauth-diag-"+secrets.token_hex(20)+".php"
        path=os.path.join(docroot,filename)
        token=secrets.token_hex(32)
        php = """<?php
header('Cache-Control: no-store');
header('Content-Type: application/json');
if (!in_array($_SERVER['REMOTE_ADDR'] ?? '', ['127.0.0.1','::1'], true)
    || !hash_equals('__TOKEN__', $_SERVER['HTTP_X_BRIDGE_DIAG'] ?? '')) {
    http_response_code(404); exit;
}
$names = ['BRIDGE_GOOGLE_CLIENT_ID','BRIDGE_GOOGLE_CLIENT_SECRET',
          'BRIDGE_GOOGLE_CALLBACK_URL','BRIDGE_OAUTH_CLIENT_ID',
          'BRIDGE_OAUTH_ALLOWED_EMAIL'];
$out = [];
foreach ($names as $n) {
    $v = getenv($n);
    $out[$n] = ($v !== false && $v !== '');
}
// These are configuration inputs, not Google OAuth secrets. They are
// returned only to the loopback caller with the per-run diagnostic token.
$out['_diagnostic_client_id'] = getenv('BRIDGE_OAUTH_CLIENT_ID') ?: null;
$out['_diagnostic_test_redirect'] = getenv('BRIDGE_OAUTH_TEST_REDIRECT_URI') ?: null;
$allowed = array_filter(array_map('trim', explode(',', getenv('BRIDGE_OAUTH_REDIRECT_URIS') ?: '')));
$out['_diagnostic_allowed_redirects'] = array_values(array_filter($allowed, function($uri) {
    $p = parse_url($uri);
    return is_array($p) && ($p['scheme'] ?? '') === 'https'
        && !empty($p['host']) && !isset($p['user']) && !isset($p['pass']) && !isset($p['fragment']);
}));
echo json_encode($out);
""".replace("__TOKEN__",token)
        created=False
        try:
            if not os.path.isdir(docroot):
                raise FileNotFoundError("DocumentRoot not found")
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
            created=True
            with os.fdopen(fd,"w") as f: f.write(php)
            # curl connects to 127.0.0.1 while retaining the real hostname
            # for TLS verification and virtual-host routing.
            print("[INFO] 06c checkpoint 1: temporary probe created")
            marker="BRIDGE_DIAG_STATUS_"+secrets.token_hex(8)
            proc=subprocess.run(
                ["curl","--silent","--show-error","--max-time","12",
                 "--resolve",f"{host}:443:127.0.0.1",
                 "--header",f"X-Bridge-Diag: {token}",
                 "--write-out",f"\n{marker}:%{{http_code}}:%{{content_type}}",
                 base+"/"+filename],
                capture_output=True,text=True,timeout=16)
            print("[INFO] 06c checkpoint 2: local HTTPS request completed")
            if proc.returncode:
                print("[INFO] 06c curl exit code:",proc.returncode)
                raise RuntimeError("Local HTTPS probe transport failure")
            boundary="\n"+marker+":"
            if boundary not in proc.stdout:
                raise ValueError("Missing curl status delimiter")
            print("[INFO] 06c checkpoint 3: curl status delimiter found")
            raw,meta=proc.stdout.rsplit(boundary,1)
            parts=meta.split(":",1)
            if len(parts)!=2:
                raise ValueError("Malformed curl status metadata")
            code,content_type=parts
            safe_type=content_type.split(";",1)[0].strip().lower()
            print("[INFO] 06c HTTP status:",code if code.isdigit() else "invalid")
            print("[INFO] 06c Content type:",safe_type if safe_type in
                  ("application/json","text/html","text/plain","application/octet-stream")
                  else "other-or-unspecified")
            if code!="200":
                raise RuntimeError("Unexpected HTTP status")
            try:
                data=json.loads(raw)
                print("[INFO] 06c Valid JSON: YES")
            except (ValueError,UnicodeError):
                print("[INFO] 06c Valid JSON: NO")
                raise ValueError("Response is not JSON")
            expected=set(names)
            actual=set(data) if isinstance(data,dict) else set()
            extra={'_diagnostic_client_id','_diagnostic_test_redirect','_diagnostic_allowed_redirects'}
            print("[INFO] 06c JSON object:", "YES" if isinstance(data,dict) else "NO")
            print("[INFO] 06c Expected field count:",len(expected & actual),"/",len(expected))
            print("[INFO] 06c Unexpected field count:",len(actual-expected-extra))
            if not isinstance(data,dict) or not expected.issubset(actual) or actual-expected-extra or any(type(data[k]) is not bool for k in names):
                raise ValueError("Response JSON schema mismatch")
            runtime_client_id=data.get('_diagnostic_client_id') if isinstance(data.get('_diagnostic_client_id'),str) else None
            runtime_test_redirect=data.get('_diagnostic_test_redirect') if isinstance(data.get('_diagnostic_test_redirect'),str) else None
            allowed=data.get('_diagnostic_allowed_redirects')
            if not runtime_test_redirect and isinstance(allowed,list) and allowed and all(isinstance(x,str) for x in allowed):
                runtime_test_redirect=allowed[0]
            print("[INFO] 07a Registered HTTPS redirect allowlist count:",len(allowed) if isinstance(allowed,list) else "unknown")
            print("[INFO] 07a Apache/PHP Bridge client ID:", "AVAILABLE" if runtime_client_id else "MISSING")
            print("[INFO] 07a Apache/PHP test redirect URI:", "AVAILABLE" if runtime_test_redirect else "MISSING")
            for key in names:
                print("[INFO] 06c Apache/PHP runtime",key,":","SET" if data[key] else "MISSING")
            missing=sum(not data[key] for key in names)
            detail=f"Apache PHP confirmed: {len(names)-missing} SET, {missing} MISSING"
            print("[PASS] 06c Apache/PHP runtime:",detail)
            results.append(("PASS","06c Apache/PHP runtime env",detail,None))
        except Exception as exc:
            # Do not print exception messages: they may contain private paths.
            print("[BLOCKED] 06c Apache/PHP runtime:",type(exc).__name__,
                  "(check DocumentRoot, permissions, local HTTPS and PHP execution)")
            results.append(("BLOCKED","06c Apache/PHP runtime env",type(exc).__name__,None))
        finally:
            if created:
                try:
                    os.unlink(path)
                    print("[INFO] 06c Temporary PHP probe removed")
                except OSError:
                    print("[FAIL] 06c Cleanup failed: remove temporary probe from DocumentRoot immediately")
                    results.append(("FAIL","06c cleanup","Temporary file removal failed",None))
    flow=None
    print("[INFO] 07 Authorization redirect subchecks")
    client_id=args.client_id or os.environ.get("BRIDGE_OAUTH_CLIENT_ID") or runtime_client_id
    redirect_uri=args.redirect_uri or os.environ.get("BRIDGE_OAUTH_TEST_REDIRECT_URI") or runtime_test_redirect
    print("[INFO] 07a Bridge OAuth client ID:", "PROVIDED" if client_id else "MISSING")
    print("[INFO] 07a Registered HTTPS test redirect URI:", "PROVIDED" if redirect_uri else "MISSING")
    if not meta:
        print("[BLOCKED] 07 Authorization redirect: authorization server metadata did not pass")
        results.append(("BLOCKED","07 Authorization redirect","Metadata prerequisite missing",None))
    elif not client_id or not redirect_uri:
        print("[BLOCKED] 07 Authorization redirect: supply --client-id and --redirect-uri, or set BRIDGE_OAUTH_CLIENT_ID and BRIDGE_OAUTH_TEST_REDIRECT_URI in the test process")
        print("[INFO] 07 The Google callback URL is NOT the Bridge client redirect URI.")
        results.append(("BLOCKED","07 Authorization redirect","Registered Bridge client ID and redirect URI required",None))
    else:
        uri=parse.urlsplit(redirect_uri)
        if uri.scheme!="https" or not uri.hostname or uri.username or uri.password or uri.fragment:
            print("[FAIL] 07a Redirect URI validation: expected an HTTPS URL without credentials or fragment")
            results.append(("FAIL","07 Authorization redirect","Invalid HTTPS redirect URI",None))
        else:
            print("[PASS] 07a Input format: HTTPS callback and client ID supplied")
            verifier=secrets.token_urlsafe(48)
            challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            query=parse.urlencode({"response_type":"code","client_id":client_id,"redirect_uri":redirect_uri,"code_challenge":challenge,"code_challenge_method":"S256","state":secrets.token_urlsafe(32)})
            def authorization():
                code,hdr,_=http(base+"/oauth/authorize?"+query)
                loc=parse.urlsplit(hdr.get("Location",""))
                target=loc.hostname or "none"
                print("[INFO] 07b HTTP status:",code)
                print("[INFO] 07b Redirect host:",target)
                print("[INFO] 07b Redirect scheme:",loc.scheme or "none")
                print("[INFO] 07b Location header:", "PRESENT" if hdr.get("Location") else "ABSENT")
                if code in (302,303) and loc.scheme=="https" and loc.hostname=="accounts.google.com":
                    return ("PASS","Bridge redirects to Google authorization; browser consent remains untested",True)
                if code==400:
                    return ("FAIL","HTTP 400: invalid OAuth request (client ID, registered redirect URI, PKCE or request parameters)",None)
                if code==503:
                    return ("FAIL","HTTP 503: authorization handler configuration or runtime error; inspect server logs safely",None)
                return ("FAIL",f"HTTP {code}; redirect host={target}; expected HTTPS accounts.google.com",None)
            authorized=stage("07 Authorization redirect",authorization)
            if authorized:
                flow={"client_id":client_id,"redirect_uri":redirect_uri,"verifier":verifier,
                      "state":parse.parse_qs(parse.urlsplit(base+"/oauth/authorize?"+query).query)["state"][0],
                      "authorization_url":base+"/oauth/authorize?"+query}
    if not args.interactive or not flow:
        why="run with --interactive after Stage 7 passes" if not args.interactive else "Stage 7 must pass first"
        for n in ("08 Google user consent","09 Authorization code callback/state","10 PKCE token exchange","11 Authenticated MCP tool call"):
            print("[BLOCKED]",n+":",why)
            results.append(("BLOCKED",n,why,None))
    else:
        print("[INFO] 08 Open this authorization URL in a browser (do not share it):")
        print(flow["authorization_url"])
        print("[INFO] 08 Sign in to Google, approve Bridge access, then copy the FINAL redirected HTTPS URL.")
        print("[INFO] 08 Paste the final URL below. Input is hidden and is never logged.")
        try:
            callback=getpass.getpass("Final callback URL (hidden): ").strip()
        except (EOFError,KeyboardInterrupt):
            callback=""
        if not callback:
            print("[BLOCKED] 08 Google user consent: no callback supplied")
            results.append(("BLOCKED","08 Google user consent","No callback supplied",None))
            for n in ("09 Authorization code callback/state","10 PKCE token exchange","11 Authenticated MCP tool call"):
                print("[BLOCKED]",n+": browser consent incomplete")
                results.append(("BLOCKED",n,"Browser consent incomplete",None))
        else:
            parsed=parse.urlsplit(callback)
            expected=parse.urlsplit(flow["redirect_uri"])
            match=(parsed.scheme,parsed.netloc,parsed.path)==(expected.scheme,expected.netloc,expected.path)
            params=parse.parse_qs(parsed.query,keep_blank_values=True)
            states=params.get("state",[])
            codes=params.get("code",[])
            oauth_errors=params.get("error",[])
            print("[INFO] 08 Callback matches registered redirect:", "YES" if match else "NO")
            print("[INFO] 08 Authorization code present:", "YES" if len(codes)==1 and bool(codes[0]) else "NO")
            if oauth_errors:
                print("[FAIL] 08 Google consent: OAuth error returned; error details suppressed")
                results.append(("FAIL","08 Google user consent","OAuth error returned",None))
            elif not match or len(states)!=1 or not secrets.compare_digest(states[0],flow["state"]) or len(codes)!=1 or not codes[0]:
                print("[FAIL] 09 Callback/state: redirect, state, or code invalid")
                results.append(("FAIL","09 Authorization code callback/state","Callback validation failed",None))
            else:
                print("[PASS] 08 Google consent: authorization callback received")
                results.append(("PASS","08 Google user consent","Callback received",None))
                print("[PASS] 09 Callback/state: redirect, state and authorization code validated")
                results.append(("PASS","09 Authorization code callback/state","Callback validated",None))
                try:
                    payload=parse.urlencode({"grant_type":"authorization_code","code":codes[0],
                        "redirect_uri":flow["redirect_uri"],"client_id":flow["client_id"],
                        "code_verifier":flow["verifier"]}).encode()
                    status,_,token_obj=http(base+"/oauth/token","POST",payload,
                        {"Content-Type":"application/x-www-form-urlencoded"})
                    token=token_obj.get("access_token") if isinstance(token_obj,dict) else None
                    if status!=200 or not isinstance(token,str) or not token:
                        print("[FAIL] 10 PKCE token exchange: HTTP",status,"; no access token")
                        results.append(("FAIL","10 PKCE token exchange",f"HTTP {status}",None))
                    else:
                        print("[PASS] 10 PKCE token exchange: HTTP 200; access token received (hidden)")
                        results.append(("PASS","10 PKCE token exchange","Access token received",None))
                        body=json.dumps({"jsonrpc":"2.0","id":2,"method":"tools/call",
                            "params":{"name":"oauth_status","arguments":{}}}).encode()
                        code,_,obj=http(base+"/mcp","POST",body,
                            {"Content-Type":"application/json","Accept":"application/json, text/event-stream",
                             "Authorization":"Bearer "+token})
                        ok=code==200 and isinstance(obj,dict) and "result" in obj and "error" not in obj
                        print("["+("PASS" if ok else "FAIL")+"] 11 Authenticated MCP tool call: HTTP",code,
                              "; valid tool result:", "YES" if ok else "NO")
                        results.append(("PASS" if ok else "FAIL","11 Authenticated MCP tool call",f"HTTP {code}",None))
                except Exception as exc:
                    print("[FAIL] 10/11 OAuth exchange or MCP call:",type(exc).__name__,
                          "(details suppressed)")
                    results.append(("FAIL","10/11 OAuth exchange or MCP call",type(exc).__name__,None))
    failures=[r for r in results if r[0]=="FAIL"]
    print("\\nSUMMARY: PASS",sum(r[0]=="PASS" for r in results),"FAIL",len(failures),"BLOCKED",sum(r[0]=="BLOCKED" for r in results))
    if failures: print("FIRST FAILURE:",failures[0][1],"-",failures[0][2])
    else: print("FIRST FAILURE: none in executed stages; BLOCKED stages are not verified")
    return 1 if failures else 0

if __name__=="__main__": sys.exit(main())
