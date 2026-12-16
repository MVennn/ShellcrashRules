#!/usr/bin/env python3
"""公开节点筛选器（PC 侧执行）。

流程：
  1. 拉取多个公开节点源（AutoMergePublicNodes / ermaozi / NoMoreWalls /
     Au1rxx / zhuhaiuk，各自多镜像兜底）；
  2. 按源轮转合并后本地过滤：协议白名单、去诱饵、去重、按协议/网段限流；
  3. 分批推到路由器 /etc/ShellCrash/yamls/proxies.yaml，重启 ShellCrash
     让 mihomo 的健康检查实测每条节点；
  4. 只保留本轮存活的节点，其余记为 dead，进入冷却期；
  5. 下次只测「存活 + 从未见过 + 冷却期已过」的节点，避免重复测死节点。

多源轮转的意义：单源池只有约 200 条、其中大半是测过的死节点；五个源轮转
可以把候选池扩到 2000+ 条，每天都有足够的新节点可测。轮转而不是顺序拼接，
是为了让每个源都能拿到协议配额，不会被第一个源占满。

路由器上没有 Python，所以本脚本在 PC 上跑；只通过 ssh/scp 读写
/etc/ShellCrash/yamls/proxies.yaml，不改动仓库里的任何文件。

用法：
  python tools/public-nodes/screen.py --dry-run      # 只看会测哪些，不碰路由器
  python tools/public-nodes/screen.py --full         # 首次全量扫（约 3-5 分钟）
  python tools/public-nodes/screen.py                # 日常增量（默认最多 200 条）
  python tools/public-nodes/screen.py --max-keep 12 --batch-size 40
  python tools/public-nodes/screen.py --max-delay 600   # 只要低延迟节点

延迟超过 --max-delay（默认 800ms）的节点不会写进配置，宁可少几条也不要拖慢兜底。

状态与日志在 .work/public-nodes/（已 gitignore）。
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import uri_parse  # noqa: E402 - 与本文件同目录，负责 Base64/URI 订阅解析

WORK = ROOT / ".work" / "public-nodes"
STATE_FILE = WORK / "state.json"
LOG_FILE = WORK / "screen.log"

ROUTER = os.environ.get("ROUTER_SSH", "root@10.0.0.1")
REMOTE_YAMLS = "/etc/ShellCrash/yamls"
REMOTE_PROXIES = f"{REMOTE_YAMLS}/proxies.yaml"
REMOTE_RUNTIME = "/tmp/ShellCrash/config.yaml"
REMOTE_SECRET_CFG = "/etc/ShellCrash/configs/ShellCrash.cfg"
REMOTE_FAST_RUNTIME = "/tmp/public-nodes-fast-runtime.yaml"
REMOTE_FAST_SCRIPT = "/tmp/public-nodes-fast-restart.sh"
CRON_FILE = "/etc/crontabs/root"
# 必须放 overlay：放 /tmp 时，PC 侧异常退出后路由器一重启备份就丢了，
# 而 crontab 仍是"已暂停"状态 —— 下一轮会把暂停态当成正常态重新备份，
# 看门狗从此永久停摆且日志显示"已恢复"。
CRON_BACKUP = "/etc/ShellCrash/.crontab.public-screen"
API = "http://127.0.0.1:9999"

MARK_START = "# >>> PUBLIC-NODES"
MARK_END = "# <<< PUBLIC-NODES <<<"
NAME_PREFIX = "🆓 公共"

# 每个源一组镜像，组内按顺序兜底；组之间轮转合并。
SOURCES: list[tuple[str, list[str]]] = [
    (
        "automergenodes",
        [
            "https://raw.githubusercontent.com/chengaopan/AutoMergePublicNodes/master/list.meta.yml",
            "https://cdn.jsdelivr.net/gh/chengaopan/AutoMergePublicNodes@master/list.meta.yml",
            "https://ghproxy.cn/https://raw.githubusercontent.com/chengaopan/AutoMergePublicNodes/master/list.meta.yml",
        ],
    ),
    # 2026-11-03 移除 epodonios：仓库整体 404（已删库），两个镜像都拉不到。
    (
        "ermaozi",
        [
            "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/clash.yml",
            "https://ghproxy.net/https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/clash.yml",
        ],
    ),
    # 2026-10-23 追加：NoMoreWalls 主仓与 AutoMergePublicNodes 同源但更新更及时；
    # Au1rxx 池子大、协议全；zhuhaiuk 量小但每日更新，用来补新鲜节点。
    (
        "nomorewalls",
        [
            "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.txt",
            "https://cdn.jsdelivr.net/gh/peasoft/NoMoreWalls@master/list.txt",
            "https://ghproxy.net/https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.txt",
        ],
    ),
    (
        "au1rxx",
        [
            "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/clash.yaml",
            "https://cdn.jsdelivr.net/gh/Au1rxx/free-vpn-subscriptions@main/output/clash.yaml",
        ],
    ),
    (
        "zhuhaiuk",
        [
            "https://raw.githubusercontent.com/zhuhaiuk/free-nodes/main/clash_config.yaml",
            "https://cdn.jsdelivr.net/gh/zhuhaiuk/free-nodes@main/clash_config.yaml",
        ],
    ),
]

WHITELIST = {"vless", "vmess", "trojan", "ss", "hysteria2"}
PLACEHOLDER_UUID_PREFIX = "88888888-"

DEAD_COOLDOWN = 3 * 86400       # 死节点 3 天内不再测
STATE_TTL = 45 * 86400          # 45 天没在源里出现就清掉状态

POOL_PER_TYPE = 500             # 每个协议最多取多少条进候选池
POOL_PER_BASE = 5               # 同一 /24 或根域最多取多少条

_secret_cache: str | None = None


# --------------------------------------------------------------------------
# 基础 IO
# --------------------------------------------------------------------------
def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    WORK.mkdir(parents=True, exist_ok=True)
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 1_000_000:
            LOG_FILE.replace(LOG_FILE.with_suffix(".log.1"))
    except OSError:
        pass
    with LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def ssh(
    cmd: str,
    *,
    stdin: str | None = None,
    timeout: int = 120,
    check: bool = True,
    retries: int = 2,
) -> subprocess.CompletedProcess:
    """执行 ssh 命令。传输层失败（超时 / rc=255）自动重试一次。

    路由器在重启 ShellCrash 的那几十秒里会短暂失联，一条 `rm -f` 卡满 120 秒
    就足以让整轮作废（2026-10-22 实测）。ServerAliveInterval 让死连接在
    ~10 秒内被判死，而不是干等到 timeout。
    """
    args = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=8",
        "-o", "ServerAliveInterval=5",
        "-o", "ServerAliveCountMax=2",
        ROUTER,
        cmd,
    ]
    last = ""
    for attempt in range(1, retries + 1):
        try:
            proc = subprocess.run(
                args,
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            last = f"timeout after {timeout}s"
        else:
            if proc.returncode == 0 or not check:
                return proc
            last = f"rc={proc.returncode}: {proc.stderr[-300:]}"
            if proc.returncode != 255:
                # 命令本身的错误（非连接层）重试也没用
                raise RuntimeError(f"ssh failed ({proc.returncode}): {cmd}\n{proc.stderr[-800:]}")
        if attempt < retries:
            log(f"ssh 传输失败（{last}），3 秒后重试：{cmd[:60]}")
            time.sleep(3)
    raise RuntimeError(f"ssh failed after {retries} attempts: {cmd}\n{last}")


def read_remote(path: str) -> str:
    return ssh(f"cat {shlex.quote(path)}").stdout


def write_remote(path: str, content: str) -> None:
    """原子写：staging 与目标放同一目录，sync 之后再 rename。

    历史事故（2026-11-04）：原来 staging 放在 /tmp（tmpfs），再 mv 到
    /etc/ShellCrash/yamls（UBIFS overlay）—— 跨文件系统 mv 是「复制 + 删除」，
    不是原子操作。写入 1 分钟后路由器硬复位，UBIFS recovery 丢掉刚写的文件，
    proxies.yaml 变成 0 字节，公共池全空、Telegram 走直连断线一整天。
    同目录 rename 才是原子的：断电只会看到「旧的」或「新的」，不会看到空文件。
    """
    tmp = f"{os.path.dirname(path)}/.public-nodes.{os.getpid()}.tmp"
    ssh(f"cat > {tmp} && sync && mv {tmp} {shlex.quote(path)}", stdin=content, timeout=60)


def fetch_text(urls: list[str], *, min_bytes: int = 1000) -> tuple[str, str]:
    """按顺序试镜像，返回 (命中的 url, 正文)；全部失败返回 ("", "")。"""
    last_err = ""
    for url in urls:
        try:
            proc = subprocess.run(
                ["curl", "-fsSL", "-m", "90", url],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            if proc.returncode == 0 and len(proc.stdout) >= min_bytes:
                return url, proc.stdout
            last_err = f"{url}: rc={proc.returncode} bytes={len(proc.stdout)}"
        except Exception as exc:  # noqa: BLE001 - 逐个镜像兜底
            last_err = f"{url}: {exc}"
        log(f"镜像失败：{last_err}")
    return "", ""


def fetch_source() -> tuple[str, str]:
    """兼容单源调用：返回第一个源的 (url, 正文)。"""
    WORK.mkdir(parents=True, exist_ok=True)
    name, mirrors = SOURCES[0]
    url, text = fetch_text(mirrors, min_bytes=10_000)
    if not text:
        raise RuntimeError(f"源 {name} 全部镜像失败")
    return url, text


def fetch_all_sources() -> list[tuple[str, list]]:
    """拉取全部源并解析成原始节点列表（Clash YAML 或 Base64/URI 订阅）。"""
    WORK.mkdir(parents=True, exist_ok=True)
    out: list[tuple[str, list]] = []
    for name, mirrors in SOURCES:
        url, text = fetch_text(mirrors)
        if not text:
            log(f"源 {name}：全部镜像失败，跳过")
            continue
        try:
            nodes = uri_parse.parse_subscription(text)
        except Exception as exc:  # noqa: BLE001 - 单源解析失败不该拖垮整轮
            log(f"源 {name}：解析失败 {exc}")
            continue
        if not nodes:
            log(f"源 {name}：解析结果为空，跳过")
            continue
        log(f"源 {name}：{len(nodes)} 条（{url}）")
        out.append((name, nodes))
    return out


def interleave(groups: list[list]) -> list:
    """按源轮转合并，避免第一个源把协议配额吃满。"""
    merged: list = []
    idx = 0
    while True:
        added = False
        for group in groups:
            if idx < len(group):
                merged.append(group[idx])
                added = True
        if not added:
            return merged
        idx += 1


# --------------------------------------------------------------------------
# 节点过滤
# --------------------------------------------------------------------------
_dns_cache: dict[str, bool] = {}
# 本机 DNS 若走路由器 fake-IP（Clash / mihomo 默认 198.18.0.0/15），所有域名都会解析成
# 这一段里的地址，解析结果与真实出口无关 —— 此时 DNS 校验没有判别力，放行并告警一次。
FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")
_dns_unusable = False

# L2 补充：100.64.0.0/10 是运营商级 NAT 段，Python 的 is_private 对它返回 False，
# 与 169.254/16 同类，不显式排除就会当公网节点写进池。
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def _is_public_ip(ip) -> bool:
    """IP 是否公网直连地址。

    L2：链路本地（169.254/16、fe80::/10）必须单列 —— Python 的 is_private 对它
    返回 False，原来会当公网节点写进池，连接挂到超时才失败，白占 max_keep。
    """
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_link_local
        or (ip.version == 4 and ip in _CGNAT)
    )


# L18 补强（2026-11-25 设备实测后加）：路由器把 LAN 侧 53 全部劫持到 mihomo 的 fake-IP，
# PC 上任何域名都解析成 198.18.x，DNS 校验拿不到真实出口 —— 原来直接 return True，
# 等于把 L18 整个关掉。这里补一层不依赖解析的判断：命中内网别名域或 DNS 反射域直接拒。
_INTERNAL_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".intranet",
    ".lan",
    ".home.arpa",
    ".localdomain",
)
_REFLECTOR_DOMAINS = (
    "nip.io",
    "sslip.io",
    "xip.io",
    "lvh.me",
    "localtest.me",
    "traefik.me",
    "vcap.me",
)
_IPV4_LITERAL = re.compile(r"\d{1,3}[-.]\d{1,3}[-.]\d{1,3}[-.]\d{1,3}")


def _looks_internal_host(host: str) -> bool:
    """不依赖 DNS 的内网迹象判断（fake-IP 环境下唯一还能用的信号）。"""
    h = (host or "").strip().rstrip(".").lower()
    if not h:
        return True
    if h.endswith(_INTERNAL_HOST_SUFFIXES):
        return True
    for suffix in _REFLECTOR_DOMAINS:
        if h == suffix or h.endswith("." + suffix):
            return True
    if _IPV4_LITERAL.search(h):
        return True
    return False

def _resolves_public(host: str) -> bool:
    """域名必须解析到公网地址才算公网节点（L18）。

    只查「含点 / 无空格 / 长度」时，10.0.0.1.nip.io、192-168-1-1.sslip.io 这类
    指向内网的域名会被当成公网节点写进池，路由器随后主动去连内网。解析失败一律
    按非公网处理（宁可漏收，不放进内网地址）；不改全局 socket 超时，结果按域名
    缓存，避免同一个域名在几千条候选里反复解析。
    """
    global _dns_unusable
    if _dns_unusable:
        return True
    cached = _dns_cache.get(host)
    if cached is not None:
        return cached
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as exc:
        log(f"WARN: 域名 {host} 解析失败，按非公网丢弃：{exc}")
        _dns_cache[host] = False
        return False
    if not infos:
        log(f"WARN: 域名 {host} 解析结果为空，按非公网丢弃")
        _dns_cache[host] = False
        return False
    addrs = []
    for info in infos:
        addr = str(info[4][0]).split("%", 1)[0]
        try:
            addrs.append(ipaddress.ip_address(addr))
        except ValueError:
            log(f"WARN: 域名 {host} 解析到无法识别的地址 {addr}，丢弃该节点")
            _dns_cache[host] = False
            return False
    if any(ip.version == 4 and ip in FAKE_IP_NET for ip in addrs):
        # 本机 DNS 被路由器 fake-IP 接管：解析结果与真实出口无关，校验拿不到任何信号。
        # 先用不依赖解析的迹象拦一道（内网别名域 / DNS 反射域 / 主机名里的 IPv4 字面量），
        # 剩下的才放行；否则 fake-IP 环境下 L18 等于不存在。
        if _looks_internal_host(host):
            log(f"WARN: 域名 {host} 命中内网别名或反射域模式，丢弃该节点")
            _dns_cache[host] = False
            return False
        log(
            "WARN: 本机 DNS 返回 fake-IP（198.18.0.0/15），"
            "域名解析无法判别真实出口，本轮跳过 DNS 校验"
        )
        _dns_unusable = True
        _dns_cache[host] = True
        return True
    for ip in addrs:
        if not _is_public_ip(ip):
            log(f"WARN: 域名 {host} 解析到非公网地址 {ip}，丢弃该节点")
            _dns_cache[host] = False
            return False
    _dns_cache[host] = True
    return True


def _is_public_server(server: str) -> bool:
    try:
        ip = ipaddress.ip_address(server)
    except ValueError:
        if not ("." in server and " " not in server and len(server) <= 253):
            return False
        return _resolves_public(server)
    return _is_public_ip(ip)


def _has_hash(value) -> bool:
    if isinstance(value, str):
        return "#" in value
    if isinstance(value, list):
        return any(_has_hash(v) for v in value)
    if isinstance(value, dict):
        return any(_has_hash(k) or _has_hash(v) for k, v in value.items())
    return False


def normalize_node(raw) -> dict | None:
    """返回可安全写入 flow YAML 的节点；不合格返回 None。"""
    if not isinstance(raw, dict):
        return None
    node = dict(raw)
    typ = node.get("type")
    server = str(node.get("server") or "").strip()
    port = node.get("port")

    if typ not in WHITELIST:
        return None
    if not server or not _is_public_server(server):
        return None
    try:
        port = int(port)
    except (TypeError, ValueError):
        return None
    if not 1 <= port <= 65535:
        return None
    node["port"] = port
    node["server"] = server

    if typ in ("vless", "vmess"):
        uuid = str(node.get("uuid") or "")
        if not uuid or uuid.startswith(PLACEHOLDER_UUID_PREFIX):
            return None
    elif typ in ("trojan", "ss", "hysteria2"):
        if not (node.get("password") or node.get("auth") or node.get("auth-str")):
            return None
        if typ == "ss" and not node.get("cipher"):
            return None

    # name 稍后会统一改成 `🆓 公共-NN`，源里的 # 不影响写入；
    # 其余字段若含 #，会被 clash_modify.sh 的 sed 's/#.*/.../' 截断，直接丢弃。
    node.pop("name", None)
    if _has_hash(node):
        return None

    try:
        line = yaml.safe_dump(
            node,
            allow_unicode=True,
            sort_keys=True,
            default_flow_style=True,
            width=100000,
        ).strip()
    except yaml.YAMLError:
        return None
    if not line.startswith("{") or "\n" in line or "#" in line:
        return None
    if len(line) > 4000:
        return None
    return node


def _sect(node: dict, key: str) -> dict:
    """取嵌套段（ws-opts / grpc-opts / reality-opts）；不是 dict 时当空段。"""
    value = node.get(key)
    return value if isinstance(value, dict) else {}


def fingerprint(node: dict) -> str:
    """节点身份摘要。

    L3：机场的多线路节点常见「同一 server:port:uuid，靠 SNI / WS path / Host 区分
    入口」，原来只认 type/server/port/凭证/network，这些线路会被并成同一条，
    共用同一个 state 槽位与 results 条目（延迟互相踩、按指纹去重只剩一条、
    一条死另一条连坐）。这里补上全部线路判别字段。

    注意：字段集合变了，已有 state 里的旧指纹全部失效 —— 这是预期的一次性代价，
    本轮之后重新累积存活/冷却结论即可（不做迁移：旧指纹本身认不出线路）。
    """
    ws = _sect(node, "ws-opts")
    headers = _sect(ws, "headers")
    grpc = _sect(node, "grpc-opts")
    reality = _sect(node, "reality-opts")
    parts = [
        str(node.get("type")),
        str(node.get("server") or "").rstrip(".").lower(),
        str(node.get("port")),
        str(
            node.get("uuid")
            or node.get("password")
            or node.get("auth")
            or node.get("auth-str")
            or ""
        ).lower(),
        str(node.get("network") or ""),
        # 线路判别字段：缺失一律取空串，保证字段个数固定。
        str(node.get("servername") or ""),
        str(node.get("sni") or ""),
        str(ws.get("path") or ""),
        str(headers.get("Host") or headers.get("host") or ""),
        str(grpc.get("grpc-service-name") or ""),
        str(reality.get("public-key") or ""),
        str(node.get("flow") or ""),
        str(node.get("cipher") or ""),
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def basekey(node: dict) -> str:
    """用于多样性：IP 取 /24，域名取最后两段；优先用 SNI。"""
    for value in (node.get("sni"), node.get("servername"), node.get("server")):
        if not value:
            continue
        value = str(value).lower()
        try:
            ip = ipaddress.ip_address(value)
            return ".".join(str(ip).split(".")[:3]) if ip.version == 4 else str(ip)
        except ValueError:
            parts = value.split(".")
            if len(parts) >= 2:
                return ".".join(parts[-2:])
            return value
    return ""


def select_pool(nodes: list[dict], per_type: int, per_base: int) -> list[dict]:
    seen: set[str] = set()
    type_count: dict[str, int] = {}
    base_count: dict[str, int] = {}
    out: list[dict] = []
    for node in nodes:
        fp = fingerprint(node)
        if fp in seen:
            continue
        typ = str(node.get("type"))
        bk = basekey(node)
        if type_count.get(typ, 0) >= per_type:
            continue
        if bk and base_count.get(bk, 0) >= per_base:
            continue
        seen.add(fp)
        type_count[typ] = type_count.get(typ, 0) + 1
        if bk:
            base_count[bk] = base_count.get(bk, 0) + 1
        out.append(node)

    # 按协议轮转排序：保证前几批覆盖所有协议，而不是先被 hysteria2 占满。
    groups: dict[str, list[dict]] = {}
    for node in out:
        groups.setdefault(str(node.get("type")), []).append(node)
    order = ["vless", "vmess", "trojan", "ss", "hysteria2"]
    ordered: list[dict] = []
    while any(groups.get(t) for t in order):
        for typ in order:
            bucket = groups.get(typ) or []
            if bucket:
                ordered.append(bucket.pop(0))
    return ordered


# --------------------------------------------------------------------------
# 状态
# --------------------------------------------------------------------------
def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"version": 1, "nodes": {}}
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or not isinstance(state.get("nodes"), dict):
            raise ValueError("bad state shape")
        return state
    except Exception as exc:  # noqa: BLE001 - 状态坏了就重建，不阻断筛选
        log(f"状态文件损坏，重建：{exc}")
        try:
            STATE_FILE.replace(STATE_FILE.with_suffix(".json.bad"))
        except OSError:
            pass
        return {"version": 1, "nodes": {}}


def save_state(state: dict) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def update_state(state: dict, node: dict, *, alive: bool, delay: int | None, now: int) -> None:
    fp = fingerprint(node)
    old = state["nodes"].get(fp, {})
    state["nodes"][fp] = {
        "status": "alive" if alive else "dead",
        "last_checked": now,
        "last_seen": now,
        "fail_count": 0 if alive else int(old.get("fail_count", 0)) + 1,
        "delay": delay,
        "type": node.get("type"),
        "server": node.get("server"),
        "port": node.get("port"),
        "name": node.get("name"),
    }


def untested_result(node: dict, state: dict) -> dict:
    """未测节点的记录：alive / delay 沿用 state 里的上轮结论。

    跳过的批次不能当成死节点（V3）：内核这次没起来、API 慢了三秒，都不是
    「这条线路坏了」。这里只搬运上轮结论，不写 state。
    """
    old = state["nodes"].get(fingerprint(node), {})
    prev_alive = old.get("status") == "alive"
    return {
        "alive": prev_alive,
        "delay": old.get("delay") if prev_alive else None,
        "untested": True,
    }


def result_of(node: dict, results: dict[str, dict], state: dict | None) -> dict:
    """取节点的本轮结论；untested 或没有记录时回退到 state 里的上轮结论。"""
    rec = results.get(fingerprint(node))
    if rec is not None and not rec.get("untested"):
        return rec
    old = (state or {}).get("nodes", {}).get(fingerprint(node), {})
    if not old:
        return {}
    prev_alive = old.get("status") == "alive"
    return {
        "alive": prev_alive,
        "delay": old.get("delay") if prev_alive else None,
        "untested": True,
    }


def prune_state(state: dict, now: int) -> None:
    for fp, info in list(state["nodes"].items()):
        if now - int(info.get("last_seen", 0)) > STATE_TTL:
            del state["nodes"][fp]


# --------------------------------------------------------------------------
# 路由器侧：写节点块 / 重启 / 读 API
# --------------------------------------------------------------------------
def make_block(nodes: list[dict], prefix: str) -> tuple[str, list[dict]]:
    """生成带标记的 flow YAML 块；prefix 为空时用 公共-01，否则 公共-T01。"""
    lines = [MARK_START + " (auto-generated by tools/public-nodes/screen.py, do not edit) >>>"]
    kept: list[dict] = []
    for idx, node in enumerate(nodes, 1):
        node = dict(node)
        node["name"] = f"{NAME_PREFIX}-{prefix}{idx:02d}" if prefix else f"{NAME_PREFIX}-{idx:02d}"
        line = yaml.safe_dump(
            node,
            allow_unicode=True,
            sort_keys=True,
            default_flow_style=True,
            width=100000,
        ).strip()
        if line.endswith("..."):
            line = line[:-3].strip()
        if not line.startswith("{") or "\n" in line or "#" in line:
            log(f"跳过无法序列化的节点：{node.get('type')} {node.get('server')}:{node.get('port')}")
            continue
        lines.append("- " + line)
        kept.append(node)
    lines.append(MARK_END)
    return "\n".join(lines) + "\n", kept


def parse_existing(content: str) -> list[dict]:
    """读出路由器上当前标记块里的节点，确保它们每轮都被复测，不会因源更新而丢。"""
    out: list[dict] = []
    skipping = False
    for line in content.splitlines():
        if line.startswith(MARK_START):
            skipping = True
            continue
        if line.startswith(MARK_END):
            skipping = False
            continue
        if skipping and line.startswith("- "):
            try:
                node = yaml.safe_load(line[2:])
            except yaml.YAMLError:
                continue
            name = str(node.get("name") or "") if isinstance(node, dict) else ""
            node = normalize_node(node)
            if node:
                if name:
                    node["name"] = name
                out.append(node)
    return out


def dedup_nodes(nodes: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for node in nodes:
        fp = fingerprint(node)
        if fp in seen:
            continue
        seen.add(fp)
        out.append(node)
    return out


def replace_block(content: str, block: str) -> str:
    out: list[str] = []
    skipping = False
    for line in content.splitlines():
        if line.startswith(MARK_START):
            skipping = True
            continue
        if line.startswith(MARK_END):
            skipping = False
            continue
        if not skipping:
            out.append(line)
    while out and out[-1].strip() == "":
        out.pop()
    return "\n".join(out) + "\n\n" + block


def backup_remote(keep: int = 20) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = f"{REMOTE_PROXIES}.bak-public-screen-{stamp}"
    ssh(f"cp {shlex.quote(REMOTE_PROXIES)} {shlex.quote(dst)}")
    # 路由器 flash 有限：只留最近 20 份
    ssh(
        f"for f in $(ls -1t {REMOTE_PROXIES}.bak-public-screen-* 2>/dev/null | "
        f"tail -n +{keep + 1}); do rm -f \"$f\"; done",
        check=False,
    )
    return dst


def public_count_in_file() -> int:
    """路由器 proxies.yaml 里的公共节点条数（看文件，不看运行配置）。"""
    out = ssh(
        f"grep -c {shlex.quote(NAME_PREFIX + '-')} {shlex.quote(REMOTE_PROXIES)} 2>/dev/null",
        check=False,
        retries=1,
    ).stdout.strip()
    try:
        return int(out)
    except ValueError:
        return 0


def restore_latest_backup() -> str:
    """把最近一份 bak-public-screen-* 恢复成 proxies.yaml，返回备份路径（没有则空串）。"""
    out = ssh(
        f"ls -1t {shlex.quote(REMOTE_PROXIES)}.bak-public-screen-* 2>/dev/null | head -1",
        check=False,
        retries=1,
    ).stdout.strip()
    if not out:
        return ""
    ssh(f"cp {shlex.quote(out)} {shlex.quote(REMOTE_PROXIES)}", retries=1)
    return out


def wait_router(timeout: int = 600, interval: int = 15) -> bool:
    """等路由器回来 —— 写入途中硬复位时 SSH 会连不上，收尾自检得等它重启完。"""
    deadline = time.time() + timeout
    started = time.time()
    while True:
        try:
            if ssh("echo ok", check=False, retries=1, timeout=20).stdout.strip() == "ok":
                waited = int(time.time() - started)
                if waited >= interval:
                    log(f"路由器已恢复（等待 {waited}s）")
                return True
        except Exception:  # noqa: BLE001 - 离线是预期状态，继续等
            pass
        if time.time() >= deadline:
            return False
        time.sleep(interval)


def ensure_pool_present(settle: int) -> bool:
    """收尾自检：公共池不能是空的；空了就从最近备份恢复并重启核心。

    2026-11-04 事故：筛节点写入 1 分钟后路由器硬复位，UBIFS recovery 丢掉刚写的
    proxies.yaml，回滚又因 SSH 断线没执行 —— 公共池空了一整天，Telegram 走直连断线。
    这里做最后一道兜底，保证「最坏情况只是这轮节点没更新」，而不是「池子空着」。
    """
    try:
        n = public_count_in_file()
        if n > 0:
            log(f"收尾自检：proxies.yaml 含 {n} 条公共节点")
            return True
        log("收尾自检：proxies.yaml 里没有公共节点，尝试从最近备份恢复")
        if not wait_router():
            log("ERROR: 路由器没有在等待窗口内回来，无法自动恢复（开机后公共池可能仍是空的）")
            return False
        # 路由器刚重启完，文件可能已经被别的东西补回来了，再查一次
        n = public_count_in_file()
        if n > 0:
            log(f"收尾自检：路由器恢复后已有 {n} 条公共节点，无需处理")
            return True
        backup = restore_latest_backup()
        if not backup:
            log("ERROR: 找不到 bak-public-screen-* 备份，公共池仍为空（需人工处理）")
            return False
        log(f"已从 {backup} 恢复 proxies.yaml")
        if not restart_core(settle):
            log("WARN: 恢复后重启/校验失败，请检查设备")
            return False
        n = public_count_in_file()
        log(f"收尾自检：恢复后公共节点 {n} 条" + ("（OK）" if n else "（仍为空，需人工处理）"))
        return n > 0
    except Exception as exc:  # noqa: BLE001 - 兜底失败不能掩盖本轮结果
        log(f"WARN: 收尾自检失败：{exc}")
        return False


REMOTE_CORE_LINK = "/tmp/ShellCrash/CrashCore"
# ShellCrash 把内核存在 $CRASHDIR，启动时软链到 /tmp（tmpfs，省 RAM）。
# .upx / .raw 都能直接执行；.gz / .tar.gz 是压缩包，不能拿来 -t。
REMOTE_CORE_CANDIDATES = ("/etc/ShellCrash/CrashCore.upx", "/etc/ShellCrash/CrashCore.raw")
_CORE_BIN: str | None = None


def resolve_core() -> str:
    """返回可用于 `-t` 的内核路径；/tmp 软链缺失时就地补回。

    `start.sh stop` 会 `rm -rf /tmp/ShellCrash/CrashCore`（内核进程已从 memfd
    跑起来，删掉软链不影响业务）。之后所有依赖该路径的预检都会以
    `CrashCore: not found` 失败 —— 那是环境故障，不是候选节点有问题。
    """
    global _CORE_BIN
    if _CORE_BIN:
        return _CORE_BIN
    cands = " ".join(shlex.quote(p) for p in REMOTE_CORE_CANDIDATES)
    proc = ssh(
        f"if [ -x {shlex.quote(REMOTE_CORE_LINK)} ]; then readlink -f {shlex.quote(REMOTE_CORE_LINK)}; exit 0; fi; "
        f'for f in {cands}; do [ -x "$f" ] && ln -sf "$f" {shlex.quote(REMOTE_CORE_LINK)} '
        f"&& readlink -f {shlex.quote(REMOTE_CORE_LINK)} && exit 0; done; exit 3",
        check=False,
    )
    found = (proc.stdout or "").strip().splitlines()
    if proc.returncode != 0 or not found:
        raise RuntimeError(
            "找不到可执行的 CrashCore（/tmp/ShellCrash/CrashCore 软链与 "
            "/etc/ShellCrash/CrashCore.{upx,raw} 都不存在），本轮中止且不记 dead"
        )
    _CORE_BIN = found[-1].strip()
    return _CORE_BIN


# 内核 / 运行环境层面的错误（不是节点本身的问题）：命中即中止本轮，绝不记 dead（L6）。
ENV_ERROR_PATTERNS = ("not found", "no such file", "permission denied", "cannot execute")


def render_runtime_with_block(
    block: str, runtime: str | None = None
) -> tuple[str | None, str]:
    """把公共节点块插进运行配置的 proxy-groups: 之前。"""
    if runtime is None:
        runtime = read_remote(REMOTE_RUNTIME)
    if "proxy-groups:" not in runtime:
        return None, "运行配置里没有 proxy-groups:"
    lines = [line for line in runtime.splitlines() if f"{NAME_PREFIX}-" not in line]
    indented = ["  " + line for line in block.rstrip("\n").splitlines()]
    out: list[str] = []
    inserted = False
    for line in lines:
        if not inserted and line.startswith("proxy-groups:"):
            out.extend(indented)
            inserted = True
        out.append(line)
    if not inserted:
        return None, "未找到插入点"
    return "\n".join(out) + "\n", ""


def prevalidate(
    block: str, runtime: str | None = None, core: str | None = None
) -> tuple[bool, str, bool]:
    """把候选块插进当前运行配置的 proxies 段，用 CrashCore -t 预检。

    返回 (ok, detail, env_fault)。env_fault=True 表示「运行时配置结构 / 内核」层面
    的故障（缺 proxy-groups: 段、插入点丢失）：调用方只能中止本轮或按未测处理，
    绝不能据此把节点判成坏节点（L6：运行时配置结构一变就整批记 dead 是错的）。

    内核文件本身不可用（被删 / 没权限）时抛 RuntimeError：这是环境故障，
    调用方必须中止本轮，绝不能把整批候选节点记成 dead。
    """
    if core is None:
        core = resolve_core()
    full, err = render_runtime_with_block(block, runtime)
    if full is None:
        return False, err, True
    test_path = "/tmp/public-nodes-screen-test.yaml"
    write_remote(test_path, full)
    proc = ssh(
        f"{shlex.quote(core)} -t -d /etc/ShellCrash -f {test_path}",
        timeout=90,
        check=False,
    )
    try:
        ssh(f"rm -f {test_path}", check=False, retries=1)
    except Exception:  # noqa: BLE001 - 清理失败不该掩盖预检结论
        pass
    detail = (proc.stdout + proc.stderr).strip().splitlines()
    if proc.returncode != 0 and any(
        pattern in d.lower() for d in detail for pattern in ENV_ERROR_PATTERNS
    ):
        # 内核在这期间被清掉了（start.sh stop / 清理脚本）、被删或没有执行权限，
        # 重解析一次再交给上层。只认环境层面的错误，不认节点本身的问题（L6）。
        global _CORE_BIN
        _CORE_BIN = None
        raise RuntimeError(f"预检内核不可用：{detail[-1]}")
    return proc.returncode == 0, detail[-1] if detail else "", False


def isolate_bad_nodes(nodes: list[dict], prefix: str = "T", core: str | None = None) -> list[dict]:
    """预检失败时二分定位无法被 mihomo 接受的节点。

    整块预检是「一条坏节点否决整批」，而候选池顺序稳定 —— 不把坏节点挑出来
    记死，同样的 50 条每轮都会排在最前面反复失败，队头永久堵死。
    """
    runtime = read_remote(REMOTE_RUNTIME)
    bad: list[dict] = []
    stack: list[list[dict]] = [list(nodes)]
    while stack:
        chunk = stack.pop()
        if not chunk:
            continue
        block, kept = make_block(chunk, prefix)
        if not kept:
            continue
        ok, detail, env_fault = prevalidate(block, runtime, core)
        if ok:
            continue
        if env_fault:
            # 运行时配置结构变了（缺 proxy-groups:）时二分只会把好节点逐个判死，
            # 直接按环境故障中止本轮，一条都不记 dead。
            raise RuntimeError(f"预检判定为环境故障，中止本轮且不记 dead：{detail}")
        if len(kept) == 1:
            bad.append(kept[0])
            continue
        mid = len(kept) // 2
        stack.append(kept[:mid])
        stack.append(kept[mid:])
    return bad


_FAST_RESTART_TEMPLATE = r"""#!/bin/sh
# Reuse the pre-validated runtime config and skip ShellCrash's ~20s yaml
# rebuild by setting disoverride=1 (bfstart links this file directly).
RT=/tmp/ShellCrash/config.yaml
YC=/etc/ShellCrash/yamls/config.yaml
SRC="$1"
BAK=/tmp/public-nodes-yamls-config.bak
if [ ! -f "$SRC" ]; then echo "missing $SRC" >&2; exit 3; fi
if [ ! -f "$YC" ]; then echo "missing $YC" >&2; exit 4; fi
cp -f "$YC" "$BAK" || exit 5
cp -f "$SRC" "$YC" || { cp -f "$BAK" "$YC"; exit 5; }
fixup() {
  if [ -L "$RT" ] || [ ! -f "$RT" ]; then rm -f "$RT"; cp -f "$SRC" "$RT"; fi
  if [ -f "$BAK" ]; then cp -f "$BAK" "$YC"; fi
}
trap fixup EXIT
trap 'exit 1' HUP INT TERM
disoverride=1 sh /etc/ShellCrash/start.sh restart >/tmp/sc-public-screen.log 2>&1
rc=$?
if [ $rc -ne 0 ]; then fixup; trap - EXIT; exit $rc; fi
i=0
while [ $i -lt 60 ]; do
  if curl -s -m 2 -o /dev/null @API@/version; then break; fi
  sleep 1
  i=$((i+1))
done
if [ $i -ge 60 ]; then echo "api timeout" >&2; fixup; trap - EXIT; exit 6; fi
sleep 1
fixup
trap - EXIT
exit 0
"""
_FAST_RESTART = _FAST_RESTART_TEMPLATE.replace("@API@", API)


def restart_core(settle: int, runtime_full: str | None = None) -> bool:
    proc = None
    if runtime_full is not None:
        try:
            write_remote(REMOTE_FAST_RUNTIME, runtime_full)
            write_remote(REMOTE_FAST_SCRIPT, _FAST_RESTART)
            ssh(
                f"tr -d '\\015' < {REMOTE_FAST_SCRIPT} > {REMOTE_FAST_SCRIPT}.lf && mv {REMOTE_FAST_SCRIPT}.lf {REMOTE_FAST_SCRIPT}",
                timeout=15,
            )
            proc = ssh(
                f"sh {REMOTE_FAST_SCRIPT} {REMOTE_FAST_RUNTIME}",
                timeout=120,
                check=False,
            )
        except Exception as exc:  # noqa: BLE001 - 快路径失败必须回退完整重启
            log(f"WARN: 快速重启异常，回退完整重启：{exc}")
            proc = None
        if proc is not None and proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip().splitlines()
            log(f"快速重启返回 {proc.returncode}" + (f"：{err[-1]}" if err else "") + "，回退完整重启")
            proc = None
    if proc is None:
        proc = ssh(
            "sh /etc/ShellCrash/start.sh restart >/tmp/sc-public-screen.log 2>&1",
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            log(f"重启返回 {proc.returncode}")
            return False
    else:
        log("快速重启完成（复用已预检运行配置，跳过 ShellCrash 重写）")
    time.sleep(settle)
    # 节点编号每轮重排，旧吞吐缓存会张冠李戴；重启后让守卫重新测。
    try:
        ssh(
            "rm -f /tmp/ShellCrash/.bulk_guard_speed /tmp/ShellCrash/.bulk_guard_tried",
            check=False,
            retries=1,
        )
    except Exception as exc:  # noqa: BLE001 - 清理失败不该让整轮筛选失败
        log(f"WARN: 清理 bulk-guard 测速缓存失败：{exc}")
    tail = ssh("tail -3 /tmp/sc-public-screen.log", check=False).stdout.strip()
    if "校验失败" in tail:
        log(f"配置校验失败：{tail}")
        return False
    return True


def get_secret() -> str:
    global _secret_cache
    if _secret_cache:
        return _secret_cache
    line = ssh(f"grep -m1 '^secret=' {REMOTE_SECRET_CFG}").stdout.strip()
    _secret_cache = line.split("=", 1)[1].strip().strip("'\"") if "=" in line else ""
    return _secret_cache


def wait_api(timeout: int = 60) -> bool:
    """等 mihomo 控制 API 起来。重启后配置已加载但 API 可能还没就绪。"""
    secret = get_secret()
    cmd = f"curl -s -m 3 -H {shlex.quote('Authorization: Bearer ' + secret)} {API}/version"
    deadline = time.time() + timeout
    while time.time() < deadline:
        proc = ssh(cmd, timeout=20, check=False)
        if proc.returncode == 0 and '"version"' in proc.stdout:
            return True
        time.sleep(3)
    return False


def api_proxies() -> dict:
    secret = get_secret()
    cmd = (
        f"curl -s -m 20 -H {shlex.quote('Authorization: Bearer ' + secret)} "
        f"{API}/proxies"
    )
    for attempt in range(1, 5):
        proc = ssh(cmd, timeout=40, check=False)
        try:
            data = json.loads(proc.stdout)
            if isinstance(data, dict) and isinstance(data.get("proxies"), dict):
                return data["proxies"]
        except json.JSONDecodeError:
            pass
        log(f"读取 /proxies 失败（第 {attempt} 次）")
        time.sleep(10)
    raise RuntimeError("mihomo API /proxies 读取失败")


def test_existing_direct(nodes: list[dict], state: dict) -> dict[str, dict] | None:
    """不重载配置，直接用组的 delay API 复测现有节点；失败返回 None。"""
    group = f"{NAME_PREFIX}备用"
    encoded = urllib.parse.quote(group, safe="")
    url = (
        f"{API}/group/{encoded}/delay?"
        "url=http%3A%2F%2Fwww.gstatic.com%2Fgenerate_204&timeout=6000"
    )
    cmd = (
        f"curl -s -m 40 -H {shlex.quote('Authorization: Bearer ' + get_secret())} "
        f"{shlex.quote(url)}"
    )
    proc = ssh(cmd, timeout=60, check=False)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or "message" in data:
        return None

    # 控制器返回的 dict 里一条本组节点都没有（组刚重建 / 控制器重启中 / 组名变更）
    # 时不能当「全池死」：一次 API 异常会把整池打进 3 天 DEAD_COOLDOWN（L5）。
    # 按环境故障处理：不判死、不写 state，全部标 untested（与 V3 同一口径）。
    if not any(node.get("name") and node.get("name") in data for node in nodes):
        log(
            f"WARN: /group/delay 返回 {len(data)} 项，无一匹配本组节点，"
            "按未测处理（不判死、不写 state）"
        )
        return {fingerprint(node): untested_result(node, state) for node in nodes}

    now = int(time.time())
    results: dict[str, dict] = {}
    for node in nodes:
        name = node.get("name")
        delay = int(data.get(name) or 0) if name else 0
        alive = delay > 0
        results[fingerprint(node)] = {"alive": alive, "delay": delay if alive else None}
        update_state(state, node, alive=alive, delay=delay if alive else None, now=now)
    save_state(state)
    return results


def runtime_public_count() -> int:
    out = ssh(f"grep -c {shlex.quote(NAME_PREFIX + '-')} {REMOTE_RUNTIME}", check=False).stdout.strip()
    try:
        return int(out)
    except ValueError:
        return 0


# --------------------------------------------------------------------------
# 分批实测
# --------------------------------------------------------------------------
def mark_untested(results: dict[str, dict], nodes: list[dict], state: dict) -> None:
    """批次被跳过时，把该批节点以 untested 并入 results（V3）。

    原来跳过的批次一条都不进 results，pick_survivors 就把它们当「死」，
    最终整块写回时直接从路由器上删掉 —— 内核这次没起来就能清空在用的节点池。
    """
    for node in nodes:
        results.setdefault(fingerprint(node), untested_result(node, state))


def test_batches(
    nodes: list[dict],
    state: dict,
    *,
    batch_size: int,
    settle: int,
    old_content: str,
) -> dict[str, dict]:
    results: dict[str, dict] = {}
    batches = [nodes[i : i + batch_size] for i in range(0, len(nodes), batch_size)]
    # 内核路径先解析（缺失时就地补软链）。解析不到是环境故障：直接退出本轮，
    # 不碰路由器、不写 state —— 这里绝不能把候选节点判成坏节点。
    try:
        core = resolve_core()
    except RuntimeError as exc:
        log(f"中止本轮：{exc}")
        raise SystemExit(2) from exc
    try:
        for bi, batch in enumerate(batches, 1):
            log(f"批次 {bi}/{len(batches)}：{len(batch)} 条")
            block, kept = make_block(batch, "T")
            if not kept:
                continue
            ok, detail, env_fault = prevalidate(block, core=core)
            if env_fault:
                raise RuntimeError(f"批次 {bi} 预检判定为环境故障，中止本轮且不记 dead：{detail}")
            if not ok:
                log(f"批次 {bi} 预检失败，二分定位坏节点：{detail}")
                bad = isolate_bad_nodes(kept, core=core)
                bad_fps = {fingerprint(n) for n in bad}
                if bad:
                    bad_now = int(time.time())
                    for node in bad:
                        update_state(state, node, alive=False, delay=None, now=bad_now)
                    save_state(state)
                    log(f"批次 {bi} 剔除 {len(bad)} 条无法加载的节点（记 dead，3 天内不再测）")
                kept = [n for n in kept if fingerprint(n) not in bad_fps]
                if not kept:
                    log(f"批次 {bi} 没有可加载的节点，跳过")
                    continue
                block, kept = make_block(kept, "T")
                ok, detail, env_fault = prevalidate(block)
                if env_fault:
                    raise RuntimeError(f"批次 {bi} 剔除坏节点后预检判定为环境故障：{detail}")
                if not ok:
                    log(f"批次 {bi} 剔除后预检仍失败，跳过：{detail}")
                    mark_untested(results, kept, state)
                    continue
                log(f"批次 {bi} 剔除坏节点后继续，剩 {len(kept)} 条")
            content = read_remote(REMOTE_PROXIES)
            write_remote(REMOTE_PROXIES, replace_block(content, block))
            runtime_full, rt_detail = render_runtime_with_block(block)
            if runtime_full is None:
                raise RuntimeError(f"批次 {bi} 运行配置渲染失败：{rt_detail}")
            if not restart_core(settle, runtime_full=runtime_full):
                log(f"批次 {bi} 重启/校验失败，跳过")
                mark_untested(results, kept, state)
                continue
            loaded = runtime_public_count()
            if loaded < max(1, len(kept) // 2):
                log(f"批次 {bi} 运行配置只加载了 {loaded}/{len(kept)} 条，跳过")
                mark_untested(results, kept, state)
                continue
            if not wait_api():
                log(f"批次 {bi} 控制 API 未就绪，跳过")
                mark_untested(results, kept, state)
                continue
            data = api_proxies()
            now = int(time.time())
            alive_n = 0
            for idx, node in enumerate(kept, 1):
                name = node["name"]
                info = data.get(name) or {}
                history = info.get("history") or []
                delay = history[-1].get("delay") if history else None
                alive = bool(info.get("alive")) and bool(delay)
                results[fingerprint(node)] = {"alive": alive, "delay": delay if alive else None}
                update_state(state, node, alive=alive, delay=delay if alive else None, now=now)
                if alive:
                    alive_n += 1
            save_state(state)
            log(f"批次 {bi} 存活 {alive_n}/{len(kept)}")
    except Exception as exc:  # noqa: BLE001 - 任何异常都必须把设备恢复原状
        log(f"批次测试异常：{exc}")
        log("回滚到本轮开始前的配置，避免把测试节点留在设备上")
        try:
            write_remote(REMOTE_PROXIES, old_content)
            restart_core(settle)
            log("回滚完成")
        except Exception as exc2:  # noqa: BLE001 - 回滚失败只能报告
            log(f"回滚失败，需人工检查：{exc2}")
        raise
    return results


def pick_survivors(
    nodes: list[dict],
    results: dict[str, dict],
    max_keep: int,
    max_delay: int = 800,
    per_type: int = 8,
    per_base: int = 5,
    state: dict | None = None,
) -> list[dict]:
    # 不再用 results.get(fp, {}).get("alive") 一刀切（V3）：没测成不等于死。
    # untested / 没有记录时回退到 state 里的上轮结论，只有明确测出 dead 才剔除。
    scored: list[tuple[int, dict]] = []
    for node in nodes:
        rec = result_of(node, results, state)
        if not rec.get("alive"):
            continue
        delay = rec.get("delay") or 10**9
        if delay > max_delay:
            continue
        scored.append((int(delay), node))
    scored.sort(key=lambda item: item[0])
    alive = [node for _, node in scored]
    seen_base: dict[str, int] = {}
    seen_endpoint: set[tuple[str, int]] = set()
    type_count: dict[str, int] = {}
    out: list[dict] = []
    for node in alive:
        typ = str(node.get("type"))
        bk = basekey(node)
        endpoint = (str(node.get("server", "")).lower(), int(node.get("port", 0)))
        if endpoint in seen_endpoint:
            continue
        if type_count.get(typ, 0) >= per_type:
            continue
        if bk and seen_base.get(bk, 0) >= per_base:
            continue
        seen_endpoint.add(endpoint)
        type_count[typ] = type_count.get(typ, 0) + 1
        if bk:
            seen_base[bk] = seen_base.get(bk, 0) + 1
        out.append(node)
        if len(out) >= max_keep:
            break
    return out


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
WATCHDOG_PATTERN = r"guardian\.sh|start_legacy_wd\.sh|bulk-guard\.sh"


def crontab_has_watchdogs(path: str = CRON_FILE) -> bool:
    """指定 crontab 文件里是否还留着 guardian / legacy / bulk-guard 行。"""
    return ssh(f"grep -qE '{WATCHDOG_PATTERN}' {shlex.quote(path)}", check=False).returncode == 0


def pause_watchdogs() -> bool:
    """测试期间停掉 guardian / legacy / bulk-guard，避免和 start.sh restart 抢。

    历史事故：看门狗与启动并发时会出现双实例，两个启动同时写 /tmp/ShellCrash/config.yaml，
    生成出的配置带重复的 proxies:/proxy-groups: 键，校验失败后静默回退基础配置。
    bulk-guard 也要停：测试节点的编号每批重排，守卫若同时钉点会选到错误节点。
    上次异常退出留下的备份先恢复，避免把「已暂停」的 crontab 当成正常状态再备份一次。

    恢复这一步必须 check=True：传输层抖动时如果悄悄失败、后面又照常备份，
    备份里存的就是「已暂停」的 crontab，此后每次恢复都从这份坏备份读 ——
    看门狗永久停摆，而日志显示「已恢复」。
    """
    had_backup = ssh(f"test -f {CRON_BACKUP}", check=False).returncode == 0
    if had_backup:
        # 先校验备份再覆盖（L8a）：原来是先 cp 再校验，备份残缺时坏内容已经落地，
        # 校验失败抛异常也救不回原 crontab。现在校验不过就不碰 CRON_FILE。
        if crontab_has_watchdogs(CRON_BACKUP):
            ssh(f"cp {CRON_BACKUP} {CRON_FILE} && /etc/init.d/cron restart")
        else:
            log(
                f"ERROR: {CRON_BACKUP} 里没有 guardian / legacy 看门狗行，"
                f"拒绝用它覆盖 {CRON_FILE}（原文件保留）"
            )
            if not crontab_has_watchdogs():
                raise RuntimeError(
                    f"{CRON_BACKUP} 与 {CRON_FILE} 都没有看门狗行，无法建立可恢复的暂停态"
                )
    elif not crontab_has_watchdogs():
        log("WARN: 当前 crontab 本来就没有 guardian / legacy 看门狗行，备份会记录这个状态")

    ssh(
        f"cp {CRON_FILE} {CRON_BACKUP} && "
        f"grep -vE '{WATCHDOG_PATTERN}' {CRON_FILE} > /tmp/.cron.public-screen && "
        f"cat /tmp/.cron.public-screen > {CRON_FILE} && /etc/init.d/cron restart",
    )
    log("已暂停 guardian / legacy / bulk-guard 看门狗")
    return True


def resume_watchdogs() -> None:
    try:
        ssh(f"cp {CRON_BACKUP} {CRON_FILE} && /etc/init.d/cron restart")
    except Exception as exc:
        log(f"ERROR: 恢复 guardian / legacy / bulk-guard 看门狗失败，请手动把 {CRON_BACKUP} 拷回 {CRON_FILE}：{exc}")
        raise
    log("已恢复 guardian / legacy / bulk-guard 看门狗")


def run(args: argparse.Namespace) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    log("=" * 60)
    log(f"开始：full={args.full} max_new={args.max_new} max_keep={args.max_keep} batch={args.batch_size}")

    sources = fetch_all_sources()
    if not sources:
        log("所有源都拉取失败")
        return 1
    raw_nodes = interleave([nodes for _, nodes in sources])
    valid = [n for n in (normalize_node(x) for x in raw_nodes) if n]

    state = load_state()
    now = int(time.time())
    prune_state(state, now)

    # 固定按源顺序取池，保证每轮的 pool 稳定；未测过的新节点会自然进入
    # fresh 列表，不需要靠重排抢配额。per_type/per_base 只做上限，防止
    # 单一协议或单一服务商刷屏。
    pool = select_pool(valid, per_type=POOL_PER_TYPE, per_base=POOL_PER_BASE)
    log(
        f"原始 {len(raw_nodes)} 条（{len(sources)} 个源）→ 合格 {len(valid)} 条 → "
        f"多样性池 {len(pool)} 条"
    )

    old_content = "" if args.dry_run else read_remote(REMOTE_PROXIES)
    existing = parse_existing(old_content) if old_content else []

    known_alive = dedup_nodes(
        existing
        + [n for n in pool if state["nodes"].get(fingerprint(n), {}).get("status") == "alive"]
    )
    seen_known = {fingerprint(n) for n in known_alive}
    fresh = [n for n in pool if fingerprint(n) not in state["nodes"] and fingerprint(n) not in seen_known]
    retry = [
        n
        for n in pool
        if state["nodes"].get(fingerprint(n), {}).get("status") == "dead"
        and fingerprint(n) not in seen_known
        and now - int(state["nodes"][fingerprint(n)].get("last_checked", 0)) >= DEAD_COOLDOWN
    ]
    budget = 10000 if args.full else max(args.max_new, len(known_alive))
    # 冷却重测单独留固定配额（L4）：原来按「budget - 存活 - fresh」算 retry 配额，
    # 而 fresh 常态远大于 budget（实测一轮 1271 条 vs 200），差额恒为 0 ——
    # DEAD_COOLDOWN 的到期重测从来没执行过。这里先扣 retry 再用剩余预算取 fresh。
    retry_quota = min(len(retry), max(1, budget // 10))
    retry_pick = retry[:retry_quota]
    fresh_quota = max(0, budget - len(known_alive) - len(retry_pick))
    test_list = known_alive + fresh[:fresh_quota] + retry_pick
    log(
        f"状态：现有 {len(existing)}，存活 {len(known_alive)}，新节点 {len(fresh)}，"
        f"冷却到期 {len(retry)}；本轮测试 {len(test_list)} 条"
    )

    if args.dry_run:
        for n in test_list[:20]:
            log(f"  [dry] {n.get('type'):8} {n.get('server')}:{n.get('port')}")
        log("dry-run 结束")
        return 0
    if not test_list:
        log("没有需要测试的节点；结束")
        return 0

    # 先把状态里已知存活的节点保住，避免本轮全挂后丢掉现有兜底。
    existing_fps = {fingerprint(n) for n in existing}
    only_existing = bool(test_list) and all(fingerprint(n) in existing_fps for n in test_list)
    results: dict[str, dict]
    if only_existing:
        log("本轮只复测现有节点，走 API 直测（不重载配置）")
        direct = test_existing_direct(existing, state)
        if direct is not None:
            results = direct
            survivors = pick_survivors(
                existing,
                results,
                args.max_keep,
                args.max_delay,
                args.max_per_type,
                args.max_per_base,
                state=state,
            )
            if len(survivors) == len(existing) and all(
                r.get("alive") and not r.get("untested") for r in results.values()
            ):
                log("现有节点全部存活，配置不变")
                return 0
            backup = backup_remote()
            log(f"有节点失效，准备重写；已备份 → {backup}")
        else:
            log("直测失败，回退到分批重载")
            backup = backup_remote()
            log(f"已备份路由器 proxies.yaml → {backup}")
            results = test_batches(
                test_list,
                state,
                batch_size=args.batch_size,
                settle=args.settle,
                old_content=old_content,
            )
            survivors = pick_survivors(
                test_list,
                results,
                args.max_keep,
                args.max_delay,
                args.max_per_type,
                args.max_per_base,
                state=state,
            )
    else:
        backup = backup_remote()
        log(f"已备份路由器 proxies.yaml → {backup}")
        results = test_batches(
            test_list,
            state,
            batch_size=args.batch_size,
            settle=args.settle,
            old_content=old_content,
        )
        survivors = pick_survivors(
            test_list,
            results,
            args.max_keep,
            args.max_delay,
            args.max_per_type,
            args.max_per_base,
            state=state,
        )
    tested_alive = sum(1 for r in results.values() if r.get("alive") and not r.get("untested"))
    untested_n = sum(1 for r in results.values() if r.get("untested"))
    log(
        f"本轮存活 {tested_alive} 条，未测（沿用上轮结论）{untested_n} 条；"
        f"最终保留 {len(survivors)} 条"
    )
    for n in survivors:
        delay = result_of(n, results, state).get("delay")
        log(f"  保留 {n.get('type'):8} {n.get('server')}:{n.get('port')} {delay}ms")

    if not survivors:
        log("没有存活节点；保留现有配置不动")
        # 恢复到本轮开始前的块，避免留下最后一批测试节点。
        if read_remote(REMOTE_PROXIES) != old_content:
            write_remote(REMOTE_PROXIES, old_content)
            if not restart_core(args.settle):
                # 网络抖动时配置生成可能被截断，ShellCrash 会静默回退基础配置。
                # 等一会儿重试一次，别把设备留在回退状态。
                log("恢复配置后重启失败，30 秒后重试一次")
                time.sleep(30)
                if not restart_core(args.settle):
                    log("重试仍失败：设备可能回退到基础配置，需人工检查")
                    return 1
                log("重试成功")
        # 0 存活要返回非零：否则计划任务永远显示成功，公共池烂三天都没人知道
        # （2026-11-01~03 实际发生过）。
        log("本轮失败：0 条存活（公共池未更新）")
        return 1

    block, kept = make_block(survivors, "")
    try:
        ok, detail, _env_fault = prevalidate(block)
    except RuntimeError as exc:
        # 内核不可用属于环境故障：本轮测试的节点可能是好的，别写进配置，原样回滚。
        log(f"最终预检时内核不可用，回滚：{exc}")
        write_remote(REMOTE_PROXIES, old_content)
        restart_core(args.settle)
        return 1
    if not ok:
        log(f"最终配置预检失败，回滚：{detail}")
        write_remote(REMOTE_PROXIES, old_content)
        restart_core(args.settle)
        return 1
    # 写回前重读当前内容作为 base（L14）：old_content 是开场快照，运行期间 sub-sync /
    # 其它钩子对 proxies.yaml 的改动会在整块写回时被丢弃 —— 等于把这一小时的订阅
    # 更新回滚掉。重读失败才回退到开场快照。
    try:
        base = read_remote(REMOTE_PROXIES)
    except Exception as exc:  # noqa: BLE001 - 重读失败就回退到开场快照
        log(f"WARN: 写回前重读 {REMOTE_PROXIES} 失败，回退到开场快照：{exc}")
        base = old_content
    write_remote(REMOTE_PROXIES, replace_block(base, block))
    final_runtime, rt_detail = render_runtime_with_block(block)
    if final_runtime is None:
        log(f"WARN: 终写运行配置渲染失败（{rt_detail}），改用完整重启")
    if not restart_core(args.settle, runtime_full=final_runtime):
        log("最终重启失败，回滚")
        write_remote(REMOTE_PROXIES, old_content)
        restart_core(args.settle)
        return 1

    loaded = runtime_public_count()
    if loaded != len(kept):
        log(f"最终运行配置节点数 {loaded} != {len(kept)}，回滚")
        write_remote(REMOTE_PROXIES, old_content)
        restart_core(args.settle)
        return 1

    data = api_proxies()
    group = data.get(f"{NAME_PREFIX}备用") or {}
    members = group.get("all") or []
    alive_now = sum(1 for name in members if (data.get(name) or {}).get("alive"))
    log(f"验证：组 {NAME_PREFIX}备用 成员 {len(members)}，当前存活 {alive_now}，now={group.get('now')}")
    if alive_now == 0:
        # 写回去了但一条都不通：对上层计划任务而言这是失败（L12）。只 return 0
        # 会让 cron 显示成功，公共池烂三天都没人知道（2026-11-01~03 实际发生过）。
        log("ERROR: 写回后组内 0 条存活，按失败退出（exit 3）")
        return 3
    log("完成")
    return 0


def main() -> int:
    # Windows 下 stdout 被重定向到日志时默认用 GBK，统一成 UTF-8。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="公开节点本地筛选器（PC 侧）")
    parser.add_argument("--full", action="store_true", help="全量扫描（默认增量 200 条）")
    parser.add_argument("--max-new", type=int, default=200, help="单轮最多测试多少条新节点")
    parser.add_argument("--max-keep", type=int, default=16, help="最终保留多少条存活节点")
    parser.add_argument("--max-delay", type=int, default=800, help="延迟超过多少毫秒不保留（默认 800）")
    parser.add_argument("--max-per-type", type=int, default=8, help="同一协议最多保留几条（默认 8）")
    parser.add_argument("--max-per-base", type=int, default=5, help="同一 /24 或根域最多保留几条（默认 5）")
    parser.add_argument("--batch-size", type=int, default=50, help="每批加载多少条（内存友好）")
    parser.add_argument("--settle", type=int, default=25, help="重启后等待健康检查的秒数")
    parser.add_argument("--dry-run", action="store_true", help="只拉取和筛选，不碰路由器")
    args = parser.parse_args()

    if args.dry_run:
        return run(args)

    # 暂停要放在 try 之内（L8b）：pause_watchdogs 自己抛异常时，finally 里的恢复
    # 也必须走到，否则 crontab 停在「已暂停」而没人会把它改回来。
    paused = False
    try:
        try:
            paused = pause_watchdogs()
        except Exception:
            # 暂停途中失败可能已经改过 crontab：置位让 finally 恢复后再抛。
            paused = True
            raise
        return run(args)
    finally:
        # 先恢复看门狗、再做收尾自检（L7）：ensure_pool_present 会等设备回来、可能
        # 重启核心，它一旦抛异常就会把 resume 顶掉 —— guardian / bulk-guard 永久停摆。
        # 恢复只重写 crontab 并重启 cron，看门狗要等下一次 cron 触发才真正跑，
        # 这个窗口足够收尾自检完成大部分工作；顺序取舍以「绝不停摆在暂停态」优先。
        if paused:
            try:
                resume_watchdogs()
            except Exception as exc:  # noqa: BLE001
                log(f"ERROR: 恢复看门狗失败，请手动把 {CRON_BACKUP} 拷回 {CRON_FILE}：{exc}")
        if not args.dry_run:
            try:
                ensure_pool_present(args.settle)
            except Exception as exc:  # noqa: BLE001 - 兜底失败不能掩盖本轮结果
                log(f"WARN: 收尾自检异常：{exc}")


if __name__ == "__main__":
    sys.exit(main())
