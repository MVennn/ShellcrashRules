
# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, r"F:\Project\ShellcrashRules\tools\public-nodes")
import screen, uri_parse, inspect

def show(t, v): print(f"{t}: {v!r}")

# 1 fingerprint ignores sni / ws path / flow
a = {"type":"vless","server":"a.example.com","port":443,"uuid":"u1","network":"ws",
     "ws-opts":{"path":"/p1","headers":{"Host":"a.example.com"}},"servername":"s1.example.com","tls":True}
b = dict(a); b["ws-opts"]={"path":"/p2","headers":{"Host":"b.example.com"}}; b["servername"]="s2.example.com"
show("fp a", screen.fingerprint(a)); show("fp b", screen.fingerprint(b)); show("fp equal", screen.fingerprint(a)==screen.fingerprint(b))

# 2 basekey for ccTLD
show("basekey a.co.uk", screen.basekey({"server":"a.co.uk"}))
show("basekey b.co.uk", screen.basekey({"server":"b.co.uk"}))
show("basekey xn--fiqs8s (punycode)", screen.basekey({"server":"xn--fiqs8s.xn--fiqz9s"}))
show("basekey IP", screen.basekey({"server":"1.2.3.4"}))

# 3 hostname -> private via DNS
show("_is_public_server 10.0.0.1.nip.io", screen._is_public_server("10.0.0.1.nip.io"))
show("_is_public_server localhost.localdomain", screen._is_public_server("localhost.localdomain"))
show("_is_public_server 2001:db8::1", screen._is_public_server("2001:db8::1"))
show("_is_public_server 2a01:4f8::1", screen._is_public_server("2a01:4f8::1"))
show("_is_public_server [::1]", screen._is_public_server("[::1]"))
show("_is_public_server a.example.com.", screen._is_public_server("a.example.com."))

# 4 trailing dot fingerprint
n1 = {"type":"trojan","server":"a.example.com","port":443,"password":"p"}
n2 = dict(n1); n2["server"]="a.example.com."
show("fp trailing dot equal", screen.fingerprint(n1)==screen.fingerprint(n2))

# 5 port coercion
show("normalize port 443.9", screen.normalize_node({"type":"trojan","server":"a.com","port":443.9,"password":"p"}))
show("normalize port '443 '", screen.normalize_node({"type":"trojan","server":"a.com","port":" 443 ","password":"p"}))

# 6 retry budget starvation arithmetic
def budget_calc(fresh_n, retry_n, known, max_new):
    budget = max(max_new, known)
    taken_fresh = max(0, budget-known)
    taken_retry = max(0, budget-known-fresh_n)
    return budget, min(fresh_n,taken_fresh), min(retry_n,taken_retry)
for args in [(1271,30,6,200),(50,30,6,200),(1271,30,200,200)]:
    print("budget", args, "->", budget_calc(*args))

# 7 query key case sensitivity
show("_q SNI vs sni", uri_parse._q({"SNI":["a.com"]}, "sni"))
show("_q Type vs type", uri_parse._q({"Type":["ws"]}, "type", default="tcp"))
show("parse vless upper params", uri_parse.parse_uri("vless://<uuid>@1.2.3.4:443?Type=ws&Security=tls&SNI=a.com#x"))
show("parse vless xhttp", uri_parse.parse_uri("vless://<uuid>@1.2.3.4:443?type=xhttp&security=tls&sni=a.com#x"))
show("parse trojan no pass", uri_parse.parse_uri("trojan://1.2.3.4:443"))
show("parse ss sip002 b64", uri_parse.parse_uri("ss://YWVzLTI1Ni1nY206cHc@1.2.3.4:8388#n"))
show("parse hy2 user:pass", uri_parse.parse_uri("hysteria2://<user>:<pass>@1.2.3.4:443?sni=a.com#n"))

# 8 vmess: aid non-numeric, cipher passthrough
import base64, json
def vm(d): return "vmess://" + base64.b64encode(json.dumps(d).encode()).decode()
show("vmess aid abc", uri_parse.parse_uri(vm({"add":"1.2.3.4","port":443,"id":"u","aid":"abc"})))
show("vmess net h2", uri_parse.parse_uri(vm({"add":"1.2.3.4","port":443,"id":"u","aid":0,"net":"h2","tls":"tls"})))
show("vmess scy none", uri_parse.parse_uri(vm({"add":"1.2.3.4","port":443,"id":"u","aid":0,"scy":"none"})))

# 9 _has_hash blocking legit
show("normalize password with hash", screen.normalize_node({"type":"trojan","server":"a.com","port":443,"password":"p#1"}))
show("normalize name with hash ok", bool(screen.normalize_node({"type":"trojan","server":"a.com","port":443,"password":"p","name":"#x"})))
