"""DEV MCP diagnostic: Authorization server metadata."""
import json
import unittest
import urllib.request
import urllib.error
from urllib.parse import urlsplit

class Test(unittest.TestCase):
    url = "https://dev.bridge.blacksheep-node-c04fe.com"
    def test_check(self):
        base=self.url.rstrip("/")
        self.assertEqual(urlsplit(base).scheme, "https")
        url=base+'/.well-known/oauth-authorization-server'
        mode='issuer'
        payload=None
        if mode in ("initialize","tools/list","challenge"):
            method="tools/call" if mode=="challenge" else mode
            params={"name":"oauth_status","arguments":{}} if mode=="challenge" else (
                {"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"bridge-test","version":"1"}} if mode=="initialize" else {})
            payload=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params}).encode()
        headers={"Accept":"application/json, text/event-stream"}
        if payload: headers["Content-Type"]="application/json"
        req=urllib.request.Request(url,data=payload,headers=headers)
        try:
            with urllib.request.urlopen(req,timeout=12) as response:
                status=response.status
                head=response.headers
                body=response.read(65536)
        except urllib.error.HTTPError as error:
            status=error.code
            head=error.headers
            body=error.read(65536)
        if mode=="challenge":
            self.assertEqual(status,401,"Expected bearer challenge, got HTTP %s"%status)
            self.assertIn("Bearer",head.get("WWW-Authenticate",""))
            return
        self.assertEqual(status,200,"Expected HTTP 200, got %s"%status)
        self.assertIn("application/json",head.get("Content-Type",""))
        obj=json.loads(body)
        if mode=="resource":
            self.assertEqual(obj.get("resource"),base+"/mcp")
            self.assertIn(base,obj.get("authorization_servers",[]))
        elif mode=="issuer":
            self.assertEqual(obj.get("issuer"),base)
            self.assertIn("S256",obj.get("code_challenge_methods_supported",[]))
        elif mode=="initialize":
            self.assertIn("serverInfo",obj.get("result",{}))
        else:
            self.assertIn("tools",obj.get("result",{}))
