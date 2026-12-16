# 踩坑总汇

> **一句话**：本仓长期维护的坑清单 —— 每条给「现象 → 根因 → 解法」，
> 带日期与出处；**新踩一个坑就往这里加一条**，别只留在聊天记录里。

排查某个具体现象的命令级步骤见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)；
本篇只负责「为什么会这样、怎么根治」。

**目录**

1. [顶层 `rule-providers` 重复 = mihomo 直接拒载](#p1)
2. [`rules.yaml` 是生成物，手改必丢](#p2)
3. [`*.X` 只匹配单标签，`+.X` 才是任意深度](#p3)
4. [`start_old=ON` 时重启必须用 `start.sh start`](#p4)
5. [路由器自己的 curl 不走透明代理](#p5)
6. [hotupdate 必须写 `/etc/ShellCrash/config.yaml`](#p6)
7. [QUIC 只走 UDP，会直出绕过透明代理](#p7)
8. [Google 国内边缘段 `203.208.32.0/19`：要剔除、要 `no-resolve`](#p8)
9. [机场节点的地理标签不可信：27 个节点里只有 1 个印度](#p9)
10. [`.lan` 搜索域污染 fake-ip 匹配](#p10)
11. [ShellCrash 每次重启重写 `inet shellcrash` 整表](#p11)
12. [两个「主人」= 双 mihomo 实例，白占 50 MB 内存](#p12)
13. [`/tmp` 是 tmpfs，重启即清空](#p13)
14. [Chrome LNA 把 fake-IP 判成「本地地址」](#p14)
15. [规则存在 ≠ 规则生效：先匹配先赢](#p15)
16. [分类正确 ≠ 功能可达](#p16)
17. [代理的「通」要按真实出口耗时判定](#p17)
18. [判断 Google 302 要用 GET，不能用 HEAD](#p18)
19. [策略名为空会写出尾逗号规则，mihomo 起不来](#p19)
20. [改完 nft 规则不清 conntrack，等于没改](#p20)
21. [凭据不再写在源码里：不设环境变量就报错退出](#p21)
22. [urldecode 的八进制往返会静默变成空串](#p22)
23. [宽泛 Google 规则遮蔽模板广告 REJECT](#p23)
24. [在路由器上跑全量规则去重/审计会拖垮 CPU/内存](#p24)
25. [init.d 与 legacy 双启 + 并发 start.sh：双 CrashCore / rules-cnip 校验失败](#p25)
26. [url-test / fallback 只测首包，不测带宽](#p26)
27. [「主备自动」的兜底实际不生效](#p27)
28. [手写域名名单不可能穷举](#p28)
29. [「IP 属地」不是独立检测接口，改不了显示只能改出口](#p29)
30. [B站「看一会儿转圈一下」是 MCDN/PCDN 节点劣化，不是 API 走香港](#p30)
31. [凭据扫描的占位符不能整行放行](#p31)
32. [`ls -l` 的符号模式不能喂给 GNU chmod](#p32)
33. [备份类操作：先确认「当前状态是正常的」，恢复失败要显式报错](#p33)
34. [机场伪节点名：`过滤掉N条线路` 也是真节点，且会拖垮主备组](#p34)
35. [`start.sh restart` 后台生成 + 看门狗并发，会留下半成品配置](#p35)
36. [公共节点的健康检查 URL ≠ 大流量探测 URL](#p36)
37. [公共节点编号每轮重排，旧测速缓存会张冠李戴](#p37)
38. [新增代理组只改 yaml、不改 `reorder-groups.sh`，会掉到面板最后](#p38)
39. [nft 里「引用了但没定义」的集合会让整份文件校验失败](#p39)
40. [`$$var` 不是变量，是当前 shell 的 PID](#p40)
41. [解析已有节点名时多剥一层，会把含空格的名字拆坏](#p41)
42. [`url-test` 的健康检查通过，不代表数据面能用](#p42)
43. [门禁脚本用 `✓` / `✗` 打结论，GBK 控制台下把自己判成失败 【通用】](#p43)
44. [升级后验收写死 `CrashCore.raw`，upx 内核的设备会漏掉 `-t` 校验 【通用】](#p44)
45. [转换器 `new_name=true` 会改写节点名，按名字比对必然全部 miss 【通用】](#p45)
46. [热更新 `PUT /configs` 的内存峰值会把小内存路由器打 OOM 【通用】](#p46)
47. [两处静默失效：`type: file` 的规则集永不更新、`🛑 广告拦截` 默认成员是 DIRECT 【通用】](#p47)
48. [规则表里两处「看不见的漏」：支付域被更早的 IP-CIDR 抢走、日均 65 MB 的域名全落 MATCH 兜底 【通用】](#p48)
49. [单实例锁超时即接管，删掉的是活着的进程的锁 【通用】](#p49)
50. [flush 之后逐条 nft add，失败就是半成品表且无回滚 【通用】](#p50)
51. [`reorder-groups.sh` 第一遍不幂等，是刻意保留的 【通用】](#p51)


<a id="p1"></a>

## 1. 顶层 `rule-providers` 重复 = mihomo 直接拒载

**现象**：自定义策略组、AI 分流、CN 中间层**一起消失**，路由看起来「像没改过」。
日志里最多一句「自定义配置文件校验失败」，**没有**「哪一行重复」的提示。
实测报错形态：`mapping key "type" already defined`。

**根因**：YAML 同一层不允许同名 key。mihomo 解析到重复的**顶层** `rule-providers:` 就
**拒绝加载整个配置**；ShellCrash 遇到校验失败会**静默回退基础配置**继续跑 ——
这是「宁可少功能也不能断网」的设计，代价是所有自定义无声消失。
本仓的合并链路天然会制造重复：基础 config.yaml 是上一次合并结果的快照（已含上次的自定义组），
`merger_yaml` 又把本次的用户自定义组追加进去，同名组必然出现。

**解法**：

- **不要把 `rule-providers` 写进 `others.yaml` / 用户 yaml** —— 顶层 `rule-providers` 重复会直接拒载。
  规则集统一复用既有 provider（如 `rule-providers.cn`）。
- 由 `reorder-groups.sh` 做同名组去重（保留**第一次**出现 —— merger_yaml 把最新定义放在最前）
  与组内重复 key 清理。
- 合并后**必须**跑 `CrashCore -t` / `mihomo -t` 校验，通过才热加载。
- 巡检：`ai-api-check.sh` 第 5、8、12 段。

**判据**：面板里**自定义组还在不在**。在 → 配置加载了，问题在规则顺序；
不在 → 配置被拒载了。详见 [ARCHITECTURE.md](ARCHITECTURE.md) §5。

---

<a id="p2"></a>

## 2. `rules.yaml` 是生成物，手改必丢

**现象**：在 `/etc/ShellCrash/yamls/rules.yaml` 里加的规则，几天后不见了。

**根因**：这个文件是 `config/generators/ai-rules-update.sh` 的**输出**。
cron `30 4 * * 0` 每周重跑，生成器**整文件重写**。
文件头两行就是自证：`# AI 服务分流规则 — 由 MetaCubeX/meta-rules-dat ... 生成` +
`# 更新于 <时间戳>`。

**解法**：

- 要改规则 → 改**生成器**（`config/generators/ai-rules-update.sh`），
  规则写进「分类修正层」，重跑生成器，再跑 `ai-api-check.sh` 校验。
- 本仓的 `config/generated/rules.yaml` 是**生成物快照**（目录名即约定），
  作用是「离线也能看到当前生效的规则长什么样」，不是编辑入口。
- 唯一例外：上游 geosite 分类确实错了（某域名应该归 AI 结果归了媒体），
  这也要写进生成器的修正层 —— 否则下次更新照样被覆盖。

---

<a id="p3"></a>

## 3. `*.X` 只匹配单标签，`+.X` 才是任意深度

**现象**：fake-ip 排除清单里写了某域名，客户端访问**照样拿到假 IP**；
或者清理 `.lan` 搜索域后，`.lan` 变体变成 NXDOMAIN 而不是回落绝对名。

**根因**：mihomo 的 fake-ip 匹配语法有两种：

| 写法 | 匹配范围 |
|---|---|
| `*.X` | **只匹配单标签**（`a.X`，不匹配 `b.a.X`） |
| `+.X` | **任意深度后缀**（`a.X`、`b.a.X`、`b.c.a.X` 都匹配） |
| 裸 `*` | **完全失效**（什么都匹配不了） |

**解法**：

- fake-ip 排除清单一律用 `+.域名` 形式（`+.google.com`、`+.gstatic.com`、`+.googleapis.com`）。
- 清理失效条目：裸 `*` 直接删；`*.lan` 改成 `+.lan`。
- 与 mihomo 的 `rule-set:` 是同一层语义（`rule-set:` 才是任意深度）。

---

<a id="p4"></a>

## 4. `start_old=ON` 时重启必须用 `start.sh start`

**现象**：按常规方式重启代理（面板点重启 / procd 重启 / `start.sh restart`），
代理起不来或配置不生效；日志显示走的是另一条启动路径。

**根因**：ShellCrash 开了 `start_old=ON`（旧版启动模式），
此时**生效的启动路径是 `start.sh`**，别的重启方式走不到那条路径，
于是看起来「重启了但什么都没变」。

**解法**：一律用 `/etc/ShellCrash/start.sh start` 重启。
需要确认是否生效，读组状态：面板里看 `🤖 AI接口` 的 `now`，
或 `curl -s -H "Authorization: Bearer <REDACTED-MIHOMO-SECRET>" http://127.0.0.1:9999/proxies/<组名>`。

> 配套：改完配置要**重启**才生效（不只是 hotupdate）；
> 而 hotupdate 本身有独立的路径坑，见 §6。

---

<a id="p5"></a>

## 5. 路由器自己的 curl 不走透明代理

**现象**：在路由器上 `curl https://opencode.ai/` 超时或拿到异常结果，
但客户端（PC / 手机）访问正常；于是误判成「代理挂了」。

**根因**：**路由器本机流量走 OUTPUT 链，不走 PREROUTING** → 透明代理只作用于 LAN 客户端流量，
路由器自己的 `curl` 是直出。同理，路由器本机 `nslookup` 走 dnsmasq → WAN DNS，
拿到的是**污染过的解析结果**（实测 `gemini.google.com` 被解析到 Meta 段 `69.63.184.142`），
**不能代表 LAN 客户端**。

**解法**：

- 测 API 一律显式走代理口：`-x http://127.0.0.1:7890`。
- 判断客户端 DNS 一律用 `nslookup x <REPLACE-ROUTER-LAN-IP>` 或 `127.0.0.1:1053`（mihomo 自己的 DNS 口），
  不要用路由器本机的 `nslookup`。
- 验证 LAN 行为**必须从客户端发起** —— 本仓三张 nft 表都是 prerouting 链，对路由器本机无效。

---

<a id="p6"></a>

## 6. hotupdate 必须写 `/etc/ShellCrash/config.yaml`

**现象**：`task/task.sh hotupdate` 执行后**没有任何报错**，但配置没更新；
或者热更新被 mihomo 拒绝，ShellCrash 照旧静默回退。

**根因**：两处叠加：

1. **mihomo `SAFE_PATHS`**：控制 API 只允许写入白名单路径。
   `/tmp/ShellCrash/config.yaml` 不在白名单里 → 写入被拒。
2. **`put_save` 丢弃 HTTP 状态码**：写失败（403/400）ShellCrash 不看状态码，
   当成成功 → **静默失败**，日志里什么都看不到。

**解法**：

- hotupdate 必须写 **`/etc/ShellCrash/config.yaml`**（持久路径），
  不是 `/tmp/ShellCrash/config.yaml`（tmpfs 运行副本）。
- **校验 HTTP 状态码**，别信 `put_save` 的返回值。
- 改完用「探针规则」验证：先插一条只在本配置里成立的探针规则，
  hotupdate 后确认它生效 —— 这是本仓当时用的验证手段。
- 巡检：`ai-api-check.sh` 第 6 段检查 `task/task.sh` 里是不是 `$CRASHDIR/config.$format`，
  被重置会自动 sed 修回。

---

<a id="p7"></a>

## 7. QUIC 只走 UDP，会直出绕过透明代理

> **覆盖范围正本**：[ARCHITECTURE.md](ARCHITECTURE.md) §2.2 ——
> Redir 只代理 TCP、UDP 一律直出 WAN，以及代理端口集与非白名单端口直出的规则。
> 本条只讲「它怎么坑人、怎么根治」。

**现象**：Chrome 打开 Gemini **页面外壳能开，但只剩输入框**（推荐区、侧栏不出现）；
无痕模式同样坏；而 Electron 内置浏览器（ZCode）**完全正常**。
或者「你坏、它好」—— 同一台机器两个浏览器行为相反。

**根因**：

1. Chrome 优先用 HTTP/3（QUIC），**Redir 模式代理不了 UDP** → UDP 一律直接出 WAN。
2. fake-ip-filter 里的 Google 域名拿的是**真实 IP**（不是假 IP），
   而原先的 QUIC 拦截只覆盖「假 IP 段」与「国内边缘段」→ 真实 IP 的 QUIC 直接带
   **国内出口 IP** 出 WAN，Google 看到的就是中国 IP。
3. Electron **默认不启用 QUIC** → 一直正常。**浏览器类问题要先看传输层，不要只看 HTTP 层。**

**解法**：

- 全局拒绝 UDP 443/8443（`firewall/tables/quicguard.nft`），浏览器立刻回落 TCP，
  全部流量走代理 → 同一会话单一出口 IP。
- 同时拒掉其它 QUIC/DoQ 端口：`4433 5226 5228 8081 8883 19302`。
- 代价：国内应用的 QUIC 也一并回落 TCP（流量略增），换来出口 IP 一致。
- 判别手法：把 UDP 443 全局拦掉再复测；或在 mihomo 连接里看 `destinationIP`
  与下载字节是否停在半截。
- 巡检：`ai-api-check.sh` 第 16 段（文件与 live 表都要查）。

---

<a id="p8"></a>

## 8. Google 国内边缘段 `203.208.32.0/19`：要剔除、要 `no-resolve`

**现象**：Gemini 主端点走了日本节点，但 gstatic / gvt1 / googletagmanager /
app-measurement / tools.google.com 等 **13 个 Google 端点全部以中国出口 IP 直连**
（`58.254.x` / `203.208.x`），与 API 的日本出口割裂；
实测 `connectivitycheck.gstatic.com → dst=203.208.41.2 → rule=IPCIDR 203.208.32.0/19 → chains=DIRECT`。

**根因**：**没有 `no-resolve` 的 `IP-CIDR` 规则会在规则匹配时触发真实 DNS 解析** ——
本来按域名来的流量被解析到国内边缘 IP，然后被这条 IP 规则命中并直连。
再加上 TLS 嗅探缺 `override-destination`：客户端解析到国内边缘 IP 时，
mihomo 只用 SNI 做规则匹配，**连接目标仍是原来的国内边缘 IP** →
即使走日本节点，Google 仍按「你在中国的边缘」返回限制页。

**解法**（三件事一起做，缺一件就复现）：

1. **加 `,no-resolve`**：相关 IP-CIDR 规则末尾加 `no-resolve`，避免按域名触发真实解析。
2. **剔除国内边缘段**：`203.208.32.0/19`（及 IPv6 段 `2401:3800::/32`）不放在
   「国内直连」侧 —— 改为由 `firewall/tables/googlecn.nft` 把 LAN 发往该段的
   TCP `{80,443}` **重定向进 mihomo**，让域名规则（AI 组 / 直连）有机会生效。
3. **TLS 嗅探开 `override-destination`**：`clash_modify.sh` 里
   `sniffer.tls` 加 `override-destination: true`（原来只有 http 有）。

**顺带**：非白名单端口的真实 IP 目标直接放行 —— FCM 5228 / DoQ 19302 必须加进代理端口集。

---

<a id="p9"></a>

## 9. 机场节点的地理标签不可信：27 个节点里只有 1 个印度

**现象**：Gemini 报「不支持此国家/地区」；`support.google.com` 页里 `var cc='CN'`；
`www.google.com` 302 到 `www.google.com.hk/url?...&hl=zh-CN`；
Play 自动给 USD 而不是 JPY。
但第三方 GeoIP（ipinfo / ip-api / Cloudflare）**全都说「东京 / 新加坡」**。

**根因**：**服务侧的地区判定看的是出口 IP 的注册地，不是机房位置。**
全量实测 27 个节点：除印度外**全部 `cc=CN`** —— 连 Linode 美国段 `<REDACTED-EXIT-IP>`、
Hetzner 德国段 `<REDACTED-EXIT-IP>`、Azure 英国段 `<REDACTED-EXIT-IP>` 都是 CN
（IP 是正经海外机房地址，但**注册主体在中国**）。
只有印度那条 `<CLEAN-EXIT-IP>`（DigitalOcean，注册地印度）判定为 **IN**（5/5 稳定）。
解码原始订阅确认：**全订阅只有 1 个印度节点**。
台湾那条判定会随连接在 CN↔TW 之间跳变（轮换 IP 池），也不可靠。

**解法**：

- **换国家没用**，换 IP 池也未必（判定看注册地）。
- `🤖 AI网页` / `🤖 干净出口` 组用 **`select` 不用 `url-test`** ——
  url-test 按延迟会漂到被判 CN 的节点（实测 28 节点里印度延迟排第 17，url-test 永远选不到它），
  而且漂一次出口 IP 就变一次，会话直接废。
- 出口优先钉到印度入口；2026-10-21 复测机场落地已在 TW/CN 间轮换，
  只有 `台湾-优化3` / `台湾-优化2-GPT` 能出 cc=TW，所以 3.6 的候选改为**台湾优先、印度兜底**
  （`guardian.sh`，在 `AX3000TOpenwrt` 仓）。
- **同地区多入口 = 免费冗余**：机场印度只给 p6 一个入口，
  但 m2 / ct2 显然是同端口同 Host 服务的 → 在 `config/yamls/proxies.yaml` 自建
  `🇮🇳 印度-备用m2` / `🇮🇳 印度-备用ct2`。三条入口**共用同一出口 IP**，
  切入口不换 IP（Google 会话不受影响），只换一条链路。
- **候选入口全劣化时只告警，不乱切** —— 切到被判 CN 的节点会让 Google 直接报「不支持此国家」。

**配套教训**：健康探测要能抓到真实症状。小响应 API 端点正常不代表大页面下载正常
（订阅入口的 p6 对 `gemini.google.com`（784 KB）实测 22.3 s / 25 s 超时，
而同节点的小响应 API 端点始终 0.9 s）→ 探测要用**真实页面**并截断到 128 KB 测总耗时。

---

<a id="p10"></a>

## 10. `.lan` 搜索域污染 fake-ip 匹配

**现象**：客户端把查询拼成 `xxx.lan`（路由器 `dhcp.@dnsmasq[0].domain='lan'`），
fake-ip-filter 的精确 / 后缀匹配**全部失配** → 假 IP 没被排除 → 该走直连的域名走了代理。

**根因**：搜索域 + 匹配语法两件事叠加（见 §3：`.lan` 这种单标签域必须用 `+.lan`）。

**解法**：

- 两条修法都验证过：
  ① 用**空值** DHCP option 119/15 覆盖 → **Windows DHCP 客户端会丢弃整个 DHCPOFFER**，
     PC 拿不到租约（IP 变 APIPA `169.254.x`，SSH 全断）→ **不可用**；
  ② 服务端把 `*.lan` 改成 `+.lan` → `.lan` 变体返回 **NXDOMAIN**，客户端自动回落绝对名 ✓（采用）。
- 同时 `uci set dhcp.@dnsmasq[0].domain=''` 停止下发 option 119 搜索域。
- 删除失效的裸 `*` 条目。

---

<a id="p11"></a>

## 11. ShellCrash 每次重启重写 `inet shellcrash` 整表

**现象**：`nft add rule inet shellcrash ...` 加的规则，代理重启后全没了。

**根因**：ShellCrash 启动时用 `starts/fw_nftables.sh` **整表重建** `inet shellcrash`。

**解法**：

- 要持久 → 改 `fw_nftables.sh`（本仓拥有，会被 `post-sc-update.sh` 在官方更新后恢复）；
- 要独立 → **独立 nft 表**（本仓 `firewall/tables/` 三张表就是这么来的）
  + `rc.local` 开机加载 + 守护进程补载。
- 独立表还有额外好处：ShellCrash 重建 `inet shellcrash` 的那几秒里，
  LAN 的 53 端口查询会漏到 dnsmasq → 拿到污染结果 → 站点超时；
  `googleroute.nft` 独立存在就没有这个死窗口。

---

<a id="p12"></a>

## 12. 两个「主人」= 双 mihomo 实例，白占 50 MB 内存

**现象**：mihomo 有两个进程；后者抢不到端口但白占约 50 MB 内存
（MemAvailable 从 86 MB 掉到 12 MB）。重启验证时才发现。

**根因**：**两个主人**。看门狗调 `start.sh start` 时会先停掉 procd 的实例，
而 procd 配了 respawn 会立刻拉回来 → 变成「procd 实例 + legacy 实例」并存。

**解法**：只留一个主人 —— `etc/init.d/shellcrash disable`（停用 procd 的 `S99shellcrash`），
只留看门狗走 legacy 路径。实测：杀光实例后看门狗 5 秒拉起，**单实例**独占 4 个端口，
内存回到 56 MB。

**2026-10-22 复发**：`init.d/shellcrash` 被重新启用，叠加手动 `start.sh start` 与
`guardian.sh` / `start_legacy_wd.sh` 并发，出现双实例，并连带 `rules-cnip` 行数校验失败；
处置与恢复顺序见 §25。

---

<a id="p13"></a>

## 13. `/tmp` 是 tmpfs，重启即清空

**现象**：重启后 mihomo **6 分钟没起来**；开机自启失败后没有任何自愈。

**根因**：`/tmp` 是 tmpfs，`/tmp/ShellCrash` 重启后整个目录不存在 →
看门狗的 `mkdir` 锁目录永远失败 → 每分钟 exit 1 → 开机自启失败后无任何兜底。
另一个同源问题：`/tmp` 只有 116 MB，写满会 OOM 杀核心并触发 `mtk-wdt` **整机重启**
（实测 12:45 就是这么重启的，13:00 快照 tmp 99.4% 满）。

**解法**：

- 看门狗启动前先 `mkdir -p /tmp/ShellCrash`（`config/starts/start_legacy_wd.sh` 已带）。
- 陈旧锁自愈：锁目录存在且超过 300 秒就删掉重建。
- `pidof CrashCore` 存活短路：进程还在就直接退出（pid 文件在 tmpfs，重启后会丢，
  老逻辑会误判「没有进程」从而停掉一个健康运行的代理再重启它）。
- 守护进程加 `/tmp` 水位守卫（≥ 80% 清临时大文件）。

---

<a id="p14"></a>

## 14. Chrome LNA 把 fake-IP 判成「本地地址」

**现象**：Chrome（登录态）打开 `gemini.google.com` **只剩输入框**，页头/侧栏/推荐区全无；
**无痕模式同样坏**；Electron 内置浏览器完全正常。
控制台报：`Permission was denied for this request to access the 'local' address space`
（被拒的是 `www.gstatic.com/bg3/boq-bard-web/islands/assets/islands-*.js`）。

**根因**：Chrome 138+/155 的 **Local Network Access（LNA）** 把 mihomo 的
**fake-IP `198.18.0.0/15`** 判为「本地地址」→ 从公网页面加载的**子资源**被 CORS 拒。
Gemini 的页头/侧栏/推荐区由 `www.gstatic.com/.../islands/*.js` 懒加载渲染 →
bundle 被拒 → 只剩主 bundle 画出的输入框。
`gemini.google.com` 本身早就在 fake_ip_filter 里（`+.google.com`）→ 真实 IP → 页面壳正常。
（与 10-19 的「扩展安装报 Image decode failed」是**同一个 LNA 机制**。）

**解法**：`/etc/ShellCrash/configs/fake_ip_filter` 增加 `+.gstatic.com`、`+.googleapis.com`
（连同已有的 `+.google.com`，共 21 条）→ 静态资源域名给客户端真实 IP，LNA 不再拦。

**判别心得**：Chrome 与 Electron 的差别不在网络，在**浏览器策略**（Electron 不启用 LNA）。
判断页面是否渲染要看截图或 `document.body.innerText` ——
`--dump-dom` + grep 会命中 JS 源码里的字符串（假阴性）。

---

<a id="p15"></a>

## 15. 规则存在 ≠ 规则生效：先匹配先赢

**现象**：规则表里明明写着某域名走 A 组，实际流量走的是 B 组。

**根因**：mihomo 的规则是**先匹配先赢**。上游模板的顺序是
`自定义 → LAN → 广告 → FCM/GoogleCN → 流媒体 → AI → 微软/苹果/电报 → 媒体代理 → 通用代理 → CN 直连 → IP → MATCH`。
问题出在「媒体/通用代理」排在「CN 直连」**之前** → 宽泛 TLD / 关键词抢先。

**解法**：

- 具体服务规则必须在宽泛关键词/TLD 之前。
- 用 `OpenwrtOpsToolkit` 仓的 `mihomo/rule_audit.py` 离线算「每条域名规则的真实生效目标」——
  它按先匹配先赢的语义逐条算，能直接列出**声明目标 ≠ 实际目标**的规则。
- CN 直连中间层（`rules-mid.sh` 插入的 `RULE-SET,cn`）一次性解决宽泛代理与 CN 直连的顺序冲突。
- 结论与量化口径见 [RULE-AUDIT.md](RULE-AUDIT.md)。

---

<a id="p16"></a>

## 16. 分类正确 ≠ 功能可达

**现象**：`onedrive.live.com` 的规则目标是「微软服务」组（**分类正确**），
但该组当前是 DIRECT，而直连实测 10 秒超时 → OneDrive 不可用。

**根因**：规则审计只看「目标组」，没看「这个组的实际出口可达吗」。
组选 DIRECT 还是代理，是**运行时状态**，不是规则的一部分。

**解法**：

- 审计必须同时看**目标组**和**组的实际出口 / 可达性**，
  否则会把「分类正确但功能不通」误判成通过。
- 把关键服务的可达性探测并进自检脚本（`ai-api-check.sh`）。
- 分流与「哪个组现在选了什么」是两件事，改规则不会自动改组的当前选择 ——
  组的当前选择由 `profile.store-selected` 持久化，或由守护进程维护。

---

<a id="p17"></a>

## 17. 代理的「通」要按真实出口耗时判定

**现象**：PC 侧大部分站点 15 秒超时（Gemini / Google / Play / YouTube / GitHub），
但 Cloudflare 与百度正常；**路由器自身的显式代理探测全部正常**（Google cc=IN、OpenAI 401）。
mihomo `/connections` 显示连接**确实进了 mihomo**，链路正常，DNS 正常。

**根因**：**节点劣化**，不是规则问题。逐节点实测 GitHub 耗时：日本 0.82 s、
台湾 4.36 s、新加坡 4.79 s、**德国 5.01 s**（早前还是 5 s）、美国 LA 6.44 s。
`🚀 节点选择` 被钉在 `🇩🇪 德国节点`（不是 `♻️ 自动选择`）→ url-test 的自动择优被绕过。

**解法**：三种故障模式各有各的判据，别混：

| 故障模式 | 判据 |
|---|---|
| 规则错 | 看 mihomo `/rules` 的首匹配 |
| 旁路漏 | 看 nft 计数器 |
| **节点劣化** | **看真实出口耗时**（两次 `api.ipify.org` 取均值，> 3 s 即判劣化） |

守护进程加 `EXIT_HEALTH`（通用池）与 `CLEAN_EXIT_HEALTH`（干净出口）两条守卫：
劣化时复位 / 轮换入口。**只盯规则命中会把「节点劣化」误判成「规则没生效」。**

---

<a id="p18"></a>

## 18. 判断 Google 302 要用 GET，不能用 HEAD

**现象**：`curl -I`（HEAD）测不出 302，误以为「没有跳转 = 没被判定成境外」。

**根因**：Google 对 HEAD 请求的返回与 GET 不同。

**解法**：

- 用 `curl -o /dev/null -w '%{redirect_url}'`（GET）看跳转。
- 精确判定：抓 `https://support.google.com/gemini/answer/13575153` 页面里的 `var cc='XX'`。
  该页整页 1.6 MB，`cc` 变量在 1 MB 之后 —— 用 `--max-filesize` 截断抓不到。
- 切节点后**必须校验切换是否生效**（读组的 `now`）+ **连测两次出口 IP**，
  否则测的是上一个节点。

---

<a id="p19"></a>

## 19. 策略名为空会写出尾逗号规则，mihomo 起不来

**现象**：配置校验失败 → 「服务启动失败」→ `/tmp/ShellCrash/CrashCore: not found`。
报错形态：`rules[16] [DOMAIN-SUFFIX,i.google.dev,] error: format invalid`。

**根因**：生成规则的脚本（`ai-rules-update.sh` / `reorder-groups.sh` → `yamls/rules.yaml`）
在某条规则上写出了**空的策略名**，YAML 里就成了尾逗号。

**解法**：

- 生成器写规则时**不允许空策略名**（历史故障里已手工修成
  `- DOMAIN,ai.google.dev,🤖 人工智能`）。
- 巡检：`ai-api-check.sh` 第 12 段（规则文件完整性：空组名 / 原子写 / 组定义）。
- 校验必须过 `CrashCore -t` 才能热加载。

---

<a id="p20"></a>

## 20. 改完 nft 规则不清 conntrack，等于没改

**现象**：规则改了、配置也重启了，但老连接的行为完全没变。

**根因**：**硬件 offload 的存量连接不会重新走链** —— 已建立的连接按 conntrack 里的旧状态走，
不会重新经过 nft 链。

**解法**：改端口 / 改规则后**清理 conntrack** 再复测。

**边界**：本仓**只确认了存量连接这一层**。offload 的流量是否整体绕过 Redir 重定向，
**尚无直接实测** —— 详见 [ARCHITECTURE.md](ARCHITECTURE.md) §2.4 的「待补」两行。

---

<a id="p21"></a>

## 21. 凭据不再写在源码里：不设环境变量就报错退出

**现象**：`python mihomo/mihomo_api.py proxies`（脚本在 `OpenwrtOpsToolkit` 仓）立刻抛
`RuntimeError: 缺少环境变量 MIHOMO_SECRET（mihomo 控制台 secret）`，
**一条命令都跑不下去**。换台机器、换个终端跑同一个脚本，同样起不来。

**根因**：以前控制台 secret 是**硬编码在源码里**的 —— 规则扫描与 5 个链路诊断脚本各存一份。
代价有三个：凭据进版本库、
换 secret 要同时改 6 处、漏改一处就变成**静默 401**（看不出是凭据问题还是链路问题）。
现在 secret 改为**从环境变量 `MIHOMO_SECRET` 读**；
`HOST` / `PORT` 改为可用 `MIHOMO_API` / `MIHOMO_HOST` / `MIHOMO_PORT` 覆盖（默认 `http://127.0.0.1:9999`）；
**取不到就抛 `RuntimeError`，不继续往下跑**。

**解法**：

```bash
# 从设备上取 secret 并导出（值不落盘、不进仓库）
export MIHOMO_SECRET="$(ssh root@<REPLACE-ROUTER-LAN-IP> 'grep -m1 "^secret=" /etc/ShellCrash/configs/ShellCrash.cfg | cut -d= -f2- | tr -d "\x27\x22"')"
```

- **报错退出是有意的，不是 bug** —— 宁可当场喊「你没给凭据」，
  也不要拿着空 secret 去请求、再把一个含义不明的 401 当成「链路故障」去排查。
- 换 secret 后**只需重新 `export` 一次**，不用再改 6 处源码。
- 设备侧真源是 `/etc/ShellCrash/configs/ShellCrash.cfg` 的 `secret=` 行；
  完整的取值说明见本仓 [SECRETS.md](SECRETS.md)。

**出处**：2026-10-20 凭据外置批次 —— 规则扫描与
`mihomo/{mihomo_api,mihomo_log,capture_live,qq_domain_classify,qq_rule_probe}.py` 一族，
共 **6 个脚本**（见仓库根 [CHANGELOG.md](../CHANGELOG.md)）。
**2026-10-20 迁仓后**：这些脚本在 `OpenwrtOpsToolkit` 仓（公开）的 `mihomo/` 与 `cdn/` 下，
报错文案里的「见 docs/SECRETS.md」也一并去掉了 —— 那是本仓的路径。

---

## 新增一条的格式

新踩一个坑，往这里加一条，**必须包含**：

1. **现象** —— 看到的症状（尽量给原文报错）
2. **根因** —— 为什么是这样（要有机制，不是「因为配置错了」）
3. **解法** —— 具体怎么做（命令 / 改哪个文件）
4. **出处** —— 哪天、哪次任务、哪个文件（指向仓库根 [CHANGELOG.md](../CHANGELOG.md) 的版本段）

写完在上面的目录里加一行锚点链接。

---

<a id="p22"></a>

## 22. urldecode 的八进制往返会静默变成空串

**现象**：在路由器上（uhttpd 环境）用 shell 脚本做 URL 解码，**所有组名查找都失败** ——
组名带 emoji 或百分号编码时，解出来是空字符串。脚本不报错，只是"查不到组"。

**根因**：早期版本的解码实现把每个字节先转成**八进制序列**（`\ooo`），
再交给 `printf` 展开还原。在 uhttpd 环境下这条往返**静默失效** ——
`printf` 拿到的是已经被 shell 消费掉的一层转义，还原出来是空的。
本地终端跑却正常，所以极难复现。

**解法**：**不要做往返**。直接用 awk 的字节表把 `%XX` 解成原始字节输出：

```bash
printf '%s' "$1" | awk '
function hexval(c) { return index("0123456789abcdef", tolower(c)) - 1 }
BEGIN { for (i = 0; i < 256; i++) ord[sprintf("%c", i)] = i }
{ ... 直接 append 原始字节 ... }'
```

字节表覆盖 0..255，**UTF-8 的组名（emoji、国旗）能原样存活**。

**可复现的最小样例**：[`../tools/reference/dec_test.sh`](../tools/reference/dec_test.sh)
（三个用例：`/proxies/GLOBAL`、带 emoji 的日文组名、`♻️ 自动选择`）。

**下次怎么避**：凡是"编码 → 字符串 → 再解码"的两步流程，先问一句**中间那层格式是谁消费的** ——
多一次转义就多一次静默失败的机会。

---

<a id="p23"></a>

## 23. 宽泛 Google 规则遮蔽模板广告 REJECT

**现象**：Google 广告/追踪域名没有被拦截，反而走 `🤖 干净出口` 并真实下载数据 ——
`pagead2.googlesyndication.com` 单次 63 KB、`www.google-analytics.com` 59 KB。
模板 BanAD 里明明有这些域名的 REJECT 规则。

**根因**：自定义层为了「一次 Google 会话一个出口 IP」，在模板规则之前放了
`DOMAIN-SUFFIX,google.com,🤖 干净出口` 和 `DOMAIN-KEYWORD,google,🤖 干净出口`。
模板 BanAD 的 `DOMAIN-SUFFIX,googlesyndication.com,🛑 广告拦截` 等规则排在后面，
先匹配先赢，永远轮不到。`doubleclick.net` 更隐蔽：父域规则本身不含 `google`，
按规则值做遮蔽审计不会报；但真实广告主机 `googleads.g.doubleclick.net` 含 `google`，
仍被关键词抢走。

**解法**：在 Google 块之前加广告 carve-out（`doubleclick.net`、`googlesyndication.com`、
`googleadservices.com`、`google-analytics.com`、`googleadsserving.cn`、
`ads/adservice/pagead*.google.com`、`mobileads.google.com`、`afd.l.google.com`、
`badad.googleplex.com`、`csi.gstatic.com`、`collector.githubapp.com`、`app-measurement.com`），
并让 `ai-api-check.sh` 的 carve-out 断言段（现役 17 段，原第 18 段已随第 4 段模型测试一并移除） 在 `google.com` / `google` 关键词之前。
`googletagmanager.com` / `googletagservices.com` 改走 `🚀 节点选择`；
`googlecommerce.com` 保留代理（Google Shopping/Merchant，不一定是广告）。

**出处**：2026-10-22 广告 carve-out 批次，见仓库根 [CHANGELOG.md](../CHANGELOG.md)。
审计结论与实测数字见 [RULE-AUDIT.md](RULE-AUDIT.md) §7。

---

<a id="p24"></a>

## 24. 在路由器上跑全量规则去重/审计会拖垮 CPU/内存

**现象**：在路由器上执行 `rules-dedup.sh --check /tmp/ShellCrash/config.yaml`（4,154 条规则）
后，SSH 连接被重置、WiFi 有信号但整网断流；重新连上后 `CrashCore` 不在，
日志显示看门狗/OOM 重启。

**根因**：去重判定要对每条域名规则回扫之前的所有规则（`DOMAIN` / `DOMAIN-SUFFIX` /
`DOMAIN-KEYWORD`，先匹配先赢），是 **O(N²)**：4,154 条规则约 800 万次匹配。
路由器的 CPU 和 239 MB 内存扛不住这个峰值；当时只有一个 CrashCore（约 50 MB），
可用内存只剩几十 MB，直接触发 OOM / `mtk-wdt` 看门狗重启。

**解法**：

- 规则级审计/去重**只在 PC 上跑**：`scp root@<REPLACE-ROUTER-LAN-IP>:/tmp/ShellCrash/config.yaml ./`，
  对副本跑 `config/archive/rules-dedup.sh` 或 `rule_audit.py`；
- **不要**把 `rules-dedup.sh` 挂到 `starts/clash_modify.sh`，也不要部署到 `/etc/ShellCrash/`；
- 211 条规则的收益（-5.1%）不值得在路由器上再冒一次断网风险。

**出处**：2026-10-22 去重批次；事故经过见 [CHANGELOG.md](../CHANGELOG.md)「事故与结论」。

---

<a id="p25"></a>

## 25. init.d 与 legacy 双启 + 并发 start.sh：双 CrashCore / rules-cnip 校验失败

**现象**：`ps` 里出现两个 CrashCore；`start.sh start` 输出
`rules-cnip: line count mismatch (expected ..., got ...)`；配置没有生效、CrashCore 起不来，
PC 显示 WiFi 已连接但无法上网 / 部分域名 DNS 失败。

**根因**：`start_old=ON` 时正确路径是 legacy `start.sh start`，但 `init.d/shellcrash` 处于
enabled，procd 也会拉一个实例；再加上手动 `start.sh start`、`guardian.sh`、
`start_legacy_wd.sh` 可能并发触发，两个启动同时写 `/tmp/ShellCrash/config.yaml`。
`rules-cnip.sh` 的分析与写回看到的是被另一个进程改到一半的配置，行数校验失败并中止
（它不会 `mv`，所以原文件没坏，但这次配置生成作废）。双实例还会白占约 50 MB，放大 OOM。

**解法**：

1. `/etc/init.d/shellcrash disable`（`post-sc-update.sh` 已自动做）；
2. `killall CrashCore`，确认 `pidof CrashCore` 为空；
3. 维护窗口内先暂停 `guardian.sh` / `start_legacy_wd.sh` 的 cron；
4. 只跑一次 `/etc/ShellCrash/start.sh start`；
5. 验证：`ps | grep CrashCore` 只有一个、`netstat -lntp | grep -E ':7890|:7892'` 有监听、
   `free -m` 可用内存 > 30 MB；再恢复 cron；
6. 如果 `rules-cnip.sh` 仍失败，先把它临时 `.disabled` 让 13k 配置跑起来（功能可用、
   内存略高），再在维护窗口单独修/重跑，不要在断网状态下反复重启。

**出处**：2026-10-22 去重批次事故；恢复命令见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) §9。

---

<a id="p26"></a>

## 26. url-test / fallback 只测首包，不测带宽

**现象**：想让「公共池跑不满就切回机场」，配了 `url-test` 甚至 `fallback` 也不生效 ——
公共节点实测只有 1 MB/s，健康检查却一直判它正常，组永远不切。

**根因**：mihomo 的 `url-test` / `fallback` 健康检查只发一次请求、读到响应头就结束，
**不读正文**。实测 `/proxies/<节点>/delay` 请求 3MB 文件只花 233ms，
和请求 `generate_204` 的 199ms 是同一量级 —— 正文根本没传。
所以「延迟低」不等于「带宽够」，组类型本身无法表达吞吐。

**解法**：用脚本按真实下载速率判定（`OpenwrtOpsToolkit` 的 `openwrt/bulk-guard.sh`）。

1. 探测文件至少 **4MB**：小样本被 TCP 慢启动 + 300–500ms RTT 拖低。
   同一公共节点实测 2MB 1.19、4MB 1.65、8MB 2.07、20MB 2.67 MB/s ——
   2MB 会低估约一倍，用它定阈值会把好节点误判成坏节点。
2. 探测域必须在规则里**固定指向被测组**，否则探测会走默认出口，测的是别的组。
3. 切组 = 重置 TCP，正在跑的下载必断；所以**空闲时**用探测下载决定。
   有活跃连接时改用 `/connections` 的累计字节采样真实速率 ——
   连续两个 30s 窗口都低于 200 KB/s 才切，0 字节窗口跳过（暂停 / 已传完）。
   这个组只承载大文件下载域，不存在「音频流本来就只要 0.2 Mbps」的误判。
4. 阈值要按探测文件大小校准：4MB 的实测值约为持续速率的 0.62 倍，
   `800 KB/s` 对应持续约 10 Mbps。

**出处**：2026-10-22 大流量批次；实测数据见 [CHANGELOG.md](../CHANGELOG.md)「未发布」。

---

<a id="p27"></a>

## 27. 「主备自动」的兜底实际不生效

**现象**：以为「机场全挂会自动落到公共备用」，但 `🚀 节点选择` 在面板里显示的
一直是 `♻️ 自动选择`；机场真挂时不会落到 `🆓 公共备用`。

**根因**：`🛟 主备自动` 只是 `🚀 节点选择` 的**默认成员**。两件事会让它失效：

1. `profile.store-selected: true` 会记住面板里最后一次手动选择（本仓故意开的，
   否则干净出口组重启后会被重置）；
2. 设备侧守护进程的 `POOL_FALLBACK_GROUP` 默认是 `♻️ 自动选择` ——
   出口劣化时它把 `🚀 节点选择` **复位到自动选择**，直接绕过了 `fallback` 组。
   `♻️ 自动选择` 里没有公共节点，全挂时不会落到公共池。

**解法**：二选一，别以为配了 `fallback` 就自动生效。

- 要兜底生效：把守护进程的 `POOL_FALLBACK_GROUP` 改成 `🛟 主备自动`
  （复位动作仍然收敛，且能落到公共池）；
- 只把公共池当手动/大流量通道：保持现状，但别在故障时指望它自动接管。

**出处**：2026-10-22 实测（`🚀 节点选择` → `♻️ 自动选择`，`🛟 主备自动` → `♻️ 自动选择`）；
守护脚本在 `AX3000TOpenwrt` 仓 `guardian/guardian.sh`。

---

<a id="p28"></a>

## 28. 手写域名名单不可能穷举

**现象**：把常用站点写进规则后，以为这一类流量都走指定组了；实际没列到的域名
**静默走默认出口**，看起来像「规则没生效」。

**根因**：域名分流是按**名单**匹配，不是按内容或类别。手写名单只能覆盖已知站点，
长尾站点（尤其是频繁换域名、换 CDN 的站）永远补不完。关键词规则（`DOMAIN-KEYWORD,porn`）
能多盖一些，但命中率取决于命名，且容易误伤（`Sussex`、`adult education`）。

**解法**：用上游维护的**类别规则集**，以 rule-provider 方式接入。

1. provider 条目由钩子注入（`config/hooks/rules-porn.sh`），规则只留一条
   `- RULE-SET,porn,📺 大流量`；
2. 域名表放在 `.mrs` 里，mihomo 按 `interval` 自行更新（category-porn 约 6,520 条，日更）；
3. 内存成本是一次 mmap + 哈希查找，不是把 6,520 条展开成配置行；
4. 手写的大站名单保留，作为规则集下载失败时的兜底。

**注意**：provider 的键必须与现有 `cn:` 子项**同缩进**，否则会变成顶层重复键
（`CrashCore -t` 报 `mapping key already defined`，ShellCrash 静默回退基础配置）。

**出处**：2026-10-22 大流量批次；实现见 `config/hooks/rules-porn.sh` 与
[ARCHITECTURE.md](ARCHITECTURE.md) §1.2。

---

<a id="p29"></a>

## 29. 「IP 属地」不是独立检测接口，改不了显示只能改出口

**现象**：想让 B站 / 微博 / 小红书 的评论与主页属地显示国外，同时「所有流量走国内」；
或者以为像 B站港澳台解锁那样，只把某个「IP 检测」请求送出去就行。

**根因**：属地由平台按**发评论/发帖那一刻请求的源 IP** 计算，不存在独立的「IP 检测」
请求可以单独路由；而且路由器层只能按域名拆，发评论与刷首页走同一批 API 域名。
「流量全在国内、属地显示国外」在结构上不成立。

**解法**：把该 App 的 **API 域名整体**指向国外组，CDN 域名直连 —— 大头（视频）仍是国内，
但 API 那部分真的出国。B站见 `🎬 B站解锁` 与 `rules.yaml` J 段；**评论接口是
`cm.bilibili.com`，只加 `api.bilibili.com` 不够**（2026-10-22 实测：手机端评论仍显示广东）。
另：只加域名规则也不够 —— 手机 App 会用 HTTPDNS 拿真实 CN IP 或走 QUIC（UDP 443），
两者都被 `cn_ip`/`cn_ip6` 的直连豁免放行；必须同时在 nft 层把 B站 IP 段 TCP 443
重定向到 mihomo，并在 quicguard 里 reject 这些段的 QUIC。
CDN 直连也不等于快：DNS 选错边缘或 IPv6 绕路都会缓冲（B站实测 Akamai IPv6 22 KB/s、
AliDNS 边缘 12 KB/s；上游光猫 DNS 的 IPv4 边缘 1.4–2.1 MB/s）。CDN 规则要用字面 `DIRECT`，
并对 CDN 域单独指定上游 DNS；必要时 `ipv6_dns=OFF`。
抖音对境外 IP 有内容/风控限制，小红书相对可用。另：机场的 HY2 池到大陆方向可能不通，
选节点前先用 B站 `x/web-interface/zone` 实测属地，别只看节点名字。

**出处**：2026-10-22 B站批次；实测见 [RULE-AUDIT.md](RULE-AUDIT.md) §7.6。

---

<a id="p30"></a>

## 30. B站「看一会儿转圈一下」是 MCDN/PCDN 节点劣化，不是 API 走香港

**现象**：B站视频播放中途偶尔转圈几秒又恢复；`api.bilibili.com` 已按 §7.6 走香港、
CDN 规则是字面 `DIRECT`，问题依旧。

**根因**：播放器的媒体分段不是从 `playurl` 的 `upos-*` 取的，而是优先走 MCDN/PCDN：
`xy<ip>xy.mcdn.bilivideo.cn:8082`（P2P 节点）和 `*.edge.mountaintoys.cn:4483`（MCDN 边缘）。
节点质量参差（2026-10-22 实测 9 个 PCDN 节点：7 个 2.5–5.4 MB/s、2 个只有 6–11 KB/s），
踩到慢节点时分段卡住，等超时才切下一个 → 表现为「转圈一下」。
这两个端口**不在** ShellCrash 的 7892 重定向集合（22/80/443/5228/8080/8443/19302）里，
流量根本不进 mihomo，`/connections` 看不到，域名规则也拦不到。

**解法**：在 `clash_modify.sh` 生成的 `hosts:` 里把两个域名指到 `127.0.0.1`，让连接立即失败，
播放器回落 `playurl` 里的 `upos-*`（实测 6.5–20 MB/s）。不要为此把 API 改回直连 ——
属地会跟着变回国内。

**验证陷阱**：mihomo 的 `/dns/query` API **不读 `hosts`**，改写后它仍返回真实 IP；
要用 LAN 客户端 `nslookup <peerhost> <REPLACE-ROUTER-LAN-IP>` 查，返回 `127.0.0.1` 才算生效。
`hosts` 的 `*.` 通配与 `fake_ip_filter.list` 的写法一致，mihomo 1.19.28 实测可用。

**出处**：2026-10-22 B站播放卡顿排查；实测见 [RULE-AUDIT.md](RULE-AUDIT.md) §7.6。

<a id="p31"></a>

## 31. 凭据扫描的占位符不能整行放行

**现象**：`tools/check-secrets.py` 对一行里同时有示例和真值的情况完全失明。

**根因**：`if PLACEHOLDER.search(line): continue` —— 整行 `continue`。
行内只要出现 `example.com` / `<...>` / `YOUR-`，同一行的真 `sk-` token、真实节点 URI
都不会被报。CI 里这是唯一的自动凭据防线。

**解法**：只豁免**匹配片段本身** —— 拿到 `m.group(0)` 再判占位符；
示例 URL 仍按预期放行，真值不再逃检。7 个仓共用同一份脚本，改一处要同步其余仓。


<a id="p32"></a>

## 32. `ls -l` 的符号模式不能喂给 GNU chmod

**现象**：规则钩子在 PC 上复现时，`config.yaml` 的权限变成 umask 默认值（可能全局可读）。

**根因**：`PERM=$(ls -l "$CFG" | awk '{print substr($1,2,9)}')` 取到 `rw-r--r--`，
`chmod "$PERM"` 在 GNU coreutils 下直接报 `invalid mode`（busybox 碰巧接受），
错误又被 `2>/dev/null || true` 吞掉。

**解法**：`cp -p "$CFG" "$TMP"` 先建临时文件、再截断写入，权限与属主沿用原文件
（`rules-cnip.sh` / `rules-porn.sh` 早就是这个写法）。配置文件里有节点 UUID，
权限一旦变松就是凭据暴露。


<a id="p33"></a>

## 33. 备份类操作：先确认「当前状态是正常的」，恢复失败要显式报错

**现象**：公开节点筛选跑完，guardian / legacy 看门狗永久停摆，而日志写着「已恢复」。

**根因**：`screen.py` 的 `pause_watchdogs()` 先用 `check=False` 恢复上次残留备份，
再把**当前** crontab 存成新备份。第一步传输抖动失败、第二步成功时，备份里存的就是
「已暂停」的 crontab；此后恢复和下一次暂停都从这份坏备份读。

**解法**：恢复改 `check=True` 并校验备份里确实有看门狗行；备份前若当前 crontab
本来就没有看门狗行，记 WARN 但不拒绝（那是真实状态）；`resume_watchdogs()` 失败
记 ERROR 并抛出让脚本非零退出。

**下次怎么避**：任何「备份 → 改动 → 恢复」的流程，先证明「备份里的状态是可恢复的」，
再动手；恢复失败绝不能静默。


<a id="p34"></a>

## 34. 机场伪节点名：`过滤掉N条线路` 也是真节点，且会拖垮主备组

**现象**：2026-10-23 15:11 实测 `🛟 主备自动 now = 🆓 公共备用`，所有通用流量
在不知情的情况下走了公共节点；`♻️ 自动选择` 的当前项是一个叫
`过滤掉14条线路` 的节点。

**根因**：机场把「剩余流量 / 套餐到期 / 过滤掉N条线路」也写成**真节点形状**。
`过滤掉14条线路` 与 `🇯🇵 日本-优化` **同 server / port / uuid**
（`p6-olduser.linuxlh.xin:16617`），不是信息节点，而是一条重复线路；
模板的 `♻️ 自动选择` 没有排除它，url-test 因延迟低而选中。该节点到
`gstatic.com/generate_204` 的健康检查在 07:03–07:23 多次返回 0，
fallback 于是把整个 `♻️ 自动选择` 判为不健康，整组回落到 `🆓 公共备用`。

**解法**：`config/hooks/reorder-groups.sh` 在生成阶段从 `proxies:` 定义和**所有**
`proxy-groups` 成员列表里剔除名字匹配 `剩余流量|套餐|到期|过滤掉|官网` 的条目。
只删 flow 形式定义（`- {name: ...}`），不碰 block 形式，避免留下孤儿字段。
`ai-api-check.sh` 第 5 段加静态回归检查。

**验证**：配置副本执行后删除 3 行、`yaml.safe_load` 通过；运行配置 0 处伪节点；
`♻️ 自动选择` 首位回到 `🇯🇵 日本-优化`，`🛟 主备自动 now = ♻️ 自动选择`。


<a id="p35"></a>

## 35. `start.sh restart` 后台生成 + 看门狗并发，会留下半成品配置

**现象**：部署伪节点过滤后重启，`/tmp/ShellCrash/config.yaml.decoy` 还在
（内容是过滤后的 0 处伪节点），而最终 `config.yaml` 仍有 3 处伪节点；
`reorder-groups.sh` 的日志只出现在 `.decoy` 的生成阶段。

**根因**：`start.sh start` 把 `bfstart && ... && afstart` 放到后台执行；
`start_legacy_wd.sh` 每分钟检查一次核心，`guardian.sh` 每 5 分钟一次。
手动 `start.sh restart` 与看门狗撞上时，两个生成流程同时写
`/tmp/ShellCrash/config.yaml`，后写覆盖前写；`.decoy` 中间文件是其中一路
在 `awk` 之后、`mv` 之前被打断的残留。`test_yaml` 没有报错（`error.yaml`
仍是旧文件），所以不会自动回退。

**解法**：任何手动重启/重新生成前，暂停 `guardian.sh`、`start_legacy_wd.sh`、
`bulk-guard.sh` 三条 cron，串行执行；`screen.py` 已把三条都纳入
`pause_watchdogs()`。验证时同时看「运行配置内容」和「是否残留 `.decoy` /
`.dedup` 中间文件」，不要只看核心进程是否起来。


<a id="p36"></a>

## 36. 公共节点的健康检查 URL ≠ 大流量探测 URL

**现象**：`bulk-guard.sh` 把 `🆓 公共-02` 钉进 `📺 大流量`，但
`proof.ovh.net` 4MB 三次都是 000；同一节点对 `gstatic.com/generate_204`
的延迟测试却返回 200 / 335ms。

**根因**：`node_alive()` 只测 `ALIVE_URL`（gstatic 204），而大流量实际走
`PROBE_URL`（`proof.ovh.net`）。公共节点可以「能出网」但到 OVH 的 TLS 握手
EOF / HTTP 502；mihomo 的 `/delay` 对后者返回 503 + message，原逻辑只看
HTTP 状态码，钉点/候选都没有用大流量 URL 复核。2026-10-23 实测 10 条公共节点
里 3 条（02/03/06）属于这一类。

**解法**：新增 `node_bulk_alive()`，要求 `/delay?url=$PROBE_URL` 返回
HTTP 200 **且响应体含 `"delay"`**；`pool_health()`、`pick_live_node()`、
`handle_slow()` 全部改用它。未钉住时也检查 URLTest 当前节点，不合格就先钉
一个合格节点。修复后公共池钉 `公共-08`，OVH 4MB 实测 1.9–2.2 MB/s。


<a id="p37"></a>

## 37. 公共节点编号每轮重排，旧测速缓存会张冠李戴

**现象**：筛选器把 10 条节点写成 `🆓 公共-01..10`，下一轮同名编号可能对应
完全不同的节点；`bulk-guard` 的 `/tmp/ShellCrash/.bulk_guard_speed` 仍按
名字记着上一轮的 889 KB/s，可能把慢节点排到最前。

**根因**：`screen.py` 的 `make_block()` 每轮按最终保留顺序重新编号，节点身份
（fingerprint）没有写进名字；`bulk-guard` 的缓存键是名字，不是指纹。

**解法**：`screen.py` 每次重启后删除 `.bulk_guard_speed` 与 `.bulk_guard_tried`，
让守卫重新实测；筛选期间同时暂停 `bulk-guard`，避免它按测试批次的临时编号
钉点。长期若要让缓存跨轮复用，应把缓存键改成节点指纹而不是编号。


<a id="p38"></a>

## 38. 新增代理组只改 yaml、不改 `reorder-groups.sh`，会掉到面板最后

**现象**：在 `config/yamls/proxy-groups.yaml` 里加了一个新组，配置校验通过、
组也能用，但面板里它排在所有组之后；下次订阅更新后顺序依旧不受控。

**根因**：面板顺序不由 `proxy-groups.yaml` 的文件顺序决定，也不由订阅顺序决定。
`config/hooks/reorder-groups.sh` 在每次生成配置时按 `order[]` 重排；数组里没有的组
会被当作「未知组」，按原顺序追加到末尾。改名同理：旧名字留在 `order[]` 里，
新名字不在，组也会掉到最后。

**解法**：按 [ARCHITECTURE.md](ARCHITECTURE.md)「代理组排序规则（新增组必须遵守）」
选分段，然后同步三处：

1. **组顺序** `order[]`（必须）；
2. 需要出现在 `🚀 节点选择` 的，加到**成员顺序** `order[]`（内部子组不要加）；
3. 节点需要排序的组，加到 node-order pass 的目标列表；新地区补 `rank()`。

改完用配置副本跑一遍 `sh reorder-groups.sh /tmp/test.yaml`，检查
「组顺序 / 主选择器成员 / 节点顺序」三处，再部署。


<a id="p39"></a>

## 39. nft 里「引用了但没定义」的集合会让整份文件校验失败

- **现象**：未开 IPv6 / fake-ip 的设备上，`quicguard-sync.sh` 生成的 nft 表
  安装失败，CN QUIC 豁免永远不生效，QQ/微信图片一直等握手超时。
- **根因**：`cn_ip6_mirror` 集合只在 `CN6` 非空时才输出，但表体无条件写
  `ip6 daddr @cn_ip6_mirror return`。nft 对未定义集合直接报错，`nft -c -f` 整份失败。
- **解法**：被引用的集合**始终定义**，元素列表可以为空（`elements = { }` 合法）；
  只在「整条规则都不需要」时才按变量裁掉规则本身。
- **验证**：在没有 `cn_ip6` 的设备上跑 `sh quicguard-sync.sh`，确认
  `nft list table inet quicguard` 成功且 `cn_ip6_mirror` 存在。


<a id="p40"></a>

## 40. `$$var` 不是变量，是当前 shell 的 PID

- **现象**：`vm_redir=ON` 但 `vm_ipv4` 为空时，prerouting_vm 链仍被创建，
  首条源地址过滤因空集合 `{}` 语法错误添加失败，全部 LAN TCP 被双重劫持。
- **根因**：`[ -n "$$vm_ipv4" ]` 里的 `$$` 展开成 PID，拼上 `vm_ipv4` 字面量后恒非空。
- **解法**：改 `$vm_ipv4`；改完在 `sh -n` 之外用 `set -x` 或回显确认变量确实为空。
- **验证**：`vm_redir=ON` + 空 `vm_ipv4` 跑一遍，确认不建链。


<a id="p41"></a>

## 41. 解析已有节点名时多剥一层，会把含空格的名字拆坏

- **现象**：订阅里 `HK 01`、`US LA 01` 这类带空格的节点，转换后重复进入
  `proxies.yaml`，mihomo 因重名拒载整份配置，ShellCrash 静默回退基础配置。
- **根因**：`awk -F'name: ' '{print $2}'` 之后又接了一行 `sed "s/^[^ ]* //"`，
  把名字的第一段（`HK`）删掉，`have` 列表记成 `01`，与订阅侧完整名比对必然「缺失」。
- **解法**：`name: ` 之后已经是纯名字，不要再剥；比对时用完整名。
  过滤伪节点也别用单独的高频词（「流量」会误杀「大流量专线」）。
- **验证**：拿含空格节点的订阅跑一次 `sub-sync.sh`，确认 `proxies.yaml` 无重名、
  `CrashCore -t` 通过。


<a id="p42"></a>

## 42. `url-test` 的健康检查通过，不代表数据面能用

- **现象**：2026-10-27 机器人侧调用 `opencode.ai` 间歇失败 —— zgate 记
  `TLS handshake timeout` 后 502，回落 WorkBuddy 免费池又撞 429，一次回复拖到 22–32s。
  同一时刻控制面板上 `🤖 AI接口` 显示 alive、组延迟 1068ms；`github.com` 走同一
  fake-IP 段 20/20 正常，路由器直连 `opencode.ai` 200 / 0.44s。
- **根因**：`🤖 AI接口` 的健康检查打的就是 `https://opencode.ai/`，但**没写 `interval`**，
  吃 mihomo 默认 300s。被选中的 `🇺🇸 美国LA-优化-GPT` 在故障窗口内根路径与
  `/zen/go/v1/models` 同时死（`/proxies/<节点>/delay?url=https://opencode.ai/` 返回
  `{"message":"Timeout"}`），而 url-test 要等下一轮复测才换节点 —— 最长 5 分钟里
  所有 AI API 流量都压在这条死路上。复测切到 `🇯🇵 日本JP-HY2` 后客户端 25/25、
  路由器 25/25 全部 200，TLS 0.32s，证明服务端、DNS、fake-IP 层都没问题。
- **解法**：`config/yamls/proxy-groups.yaml` 给 `🤖 AI接口` 显式写 `interval: 60`
  （顺带 `timeout: 5000`，与 `🔗 GitHub 出口` 一致）。**别用 `put` 切 url-test 组**：
  那会写 `fixed` 把自动选路永久钉死，症状缓解但根因还在。
- **同一处还有第二个坑**：健康检查 URL 原来是首页 `https://opencode.ai/`，**70 KB**。
  mihomo 复测会把响应体整个读完，24 个成员按 60s 复测 ≈ **2.4 GB/天**（300s 时也有
  0.5 GB/天）—— 全是白烧的机场流量。改成 `https://opencode.ai/robots.txt`
  （220 B、固定 200、不重定向、不需要鉴权）后降到约 8 MB/天；口径与
  `🔗 GitHub 出口`（同样用 `robots.txt`）一致。**缩短 interval 前先看探针多大**。
- **验证**：`grep -A12 'name: 🤖 AI接口' /tmp/ShellCrash/config.yaml` 应看到
  `interval: 60`；故障窗口内客户端连续探测的失败样本应在 1 分钟内收敛。


<a id="p43"></a>

## 43. 门禁脚本用 `✓` / `✗` 打结论，GBK 控制台下把自己判成失败 【通用】

- **现象**：Windows 中文控制台（cp936）跑 `python -I tools/check-docs.py`，最后一行
  `print(f"✓ …")` 抛 `UnicodeEncodeError: 'gbk' codec can't encode character '\u2713'`，
  脚本以**退出码 1** 结束 —— 检查其实全过，门禁却报红。CI 是 UTF-8，看不到，能长期潜伏。
- **根因**：`✓` U+2713 / `✗` U+2717 / `⚠` U+26A0 不在 cp936 码表，`sys.stdout` 在这个环境里
  就是 `gbk`；`python -I` 会把 `PYTHONIOENCODING` / `PYTHONUTF8` 一起忽略，所以「设个环境变量」
  不是解法 —— 必须改脚本。
- **解法**：结论行只用 ASCII（`[OK]` / `[FAIL]` / `[!]`）；入口再加
  `if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(errors="replace")`，
  非 GBK 字符降级成 `?` 而不是抛异常。同一问题首次记录见 ModelBus 仓「踩坑总汇」第 36 节（跨仓引用，非本仓路径）。
- **验证**：`python -I tools/check-docs.py` → `[OK] …`、退出码 0；反证：把 `✓` 改回原样，
  同一命令退出码 1 并抛 `UnicodeEncodeError`。

<a id="p44"></a>

## 44. 升级后验收写死 `CrashCore.raw`，upx 内核的设备会漏掉 `-t` 校验 【通用】

- **现象**：ShellCrash 1.9.5beta3 起提供 upx 压缩内核（`CrashCore.upx`），设备安装后
  `/etc/ShellCrash/` 里只有 `CrashCore.upx` + `/tmp/ShellCrash/CrashCore` 软链，
  **没有** `CrashCore.raw`。跑完 `post-sc-update.sh` 后：本仓版在验收段直接报
  `ash: /etc/ShellCrash/CrashCore.raw: not found`（`-t` 没跑）；OpenwrtOpsToolkit 通用版
  因为有 `[ -x "$CORE_BIN" ]` 保护，连报错都没有 —— 校验被**静默跳过**，日志照写
  「===== 5. 验收 =====」，配置错了也看不出来。2026-11-10 真机核对确认该布局。
- **根因**：两处验收段把内核文件名当常量写死 —— `config/post-sc-update.sh:96` 是
  `"$CRASHDIR"/CrashCore.raw -t …`；OpenwrtOpsToolkit `openwrt/post-sc-update.sh:64`
  默认 `CORE_BIN=$CRASHDIR/CrashCore.raw`、:196 用 `[ -x "$CORE_BIN" ]` 短路。
  文件名随版本分支变：精简/标准版用 `.upx`，旧版用 `.raw`，运行态统一是
  `$RUNTIME_DIR/CrashCore` 软链。写死任意一个都会漏掉另两种。
- **解法**：验收段按 **`CrashCore.upx` → `CrashCore.raw` → `$RUNTIME_DIR/CrashCore`**
  顺序探测第一个 `[ -x ]` 的可执行内核，找到就 `log "配置校验内核：$CHECK_BIN"` 再跑 `-t`；
  三者都不在时**显式 log 告警**（`!! 未找到可执行内核…跳过 -t 校验`），不要静默跳过。
  Ops 版保留 `CORE_BIN` 配置显式覆盖优先（`-x` 命中就不回退探测），启动链路
  `pidof "$CORE_PROC"` 一行不动。
- **下次怎么避**：凡是要 exec 内核二进制做校验 / 取版本号，路径一律走「候选列表 + `-x`
  探测」，别把 `-t` 挂在某个具体文件名上；验收段的「跳过」分支必须留日志，否则巡检会假绿。
- **验证**：五场景 fixture（upx+raw 并存→选 upx、仅 raw→选 raw、仅软链→选软链、
  全无→显式告警、`CORE_BIN` 显式覆盖→不回退）全过；设备实况探测命中
  `/etc/ShellCrash/CrashCore.upx`（`Mihomo Meta v1.19.28`）；两脚本 `sh -n` rc=0。

<a id="p45"></a>

## 45. 转换器 `new_name=true` 会改写节点名，按名字比对必然全部 miss 【通用】

- **现象**：`sub-sync.sh` 每天在 `sub-sync.log` 里写
  `WARN: 待补节点 31 个，超过安全上限 20，疑似基准解析异常，保留现有块`，
  但待补的其实是**已存在**的节点。结果 `SUB-SYNC` 块里的 hysteria2 三条线一直停在
  2026-10-22 抓的旧服务器，机场换服务器后从面板上看节点还在，实际连不上。
- **根因**：ShellCrash 的订阅转换（`url_id` 走 server 转换）开了 `new_name=true`，
  把订阅里的 `日本-优化` 改名成 `🇯🇵 日本-优化` 并加序号。`sub-sync.sh` 用
  「转换后配置里的节点名」当 `have` 列表，拿原始订阅的**原名**去比对 → 一条都不命中；
  待补数恒等于节点总数（31），越过 20 条保护线后就永久走「保留现有块」分支 ——
  保护逻辑把真问题掩盖成了「基准解析异常」。
- **解法**：比对基准里再抽一张端点表
  （`sed -n 's/.*server: *\([^,[:space:]]*\), *port: *\([0-9][0-9]*\).*/\1:\2/p'`），
  先比名字，未命中的再比 `server:port`；上限别写死，按基准数量折半再夹到 10~40。
  日志把两种命中分开打印（`名字命中` / `端点命中（转换器改名）`），改名再变动时一眼能看出来。
- **下次怎么避**：凡是拿「订阅侧名字」去比「转换后配置」的脚本，都要给一个与名字无关的
  稳定键（端点、`uuid`、`password`）。名字在转换链路上是**展示字段**，不是标识。
- **验证**：设备跑一次得到 `名字命中 0，端点命中 27，待补 4 条`，补完 4 条 HY2 实测
  48–117 ms 全通；`sh -n` rc=0。

<a id="p46"></a>

## 46. 热更新 `PUT /configs` 的内存峰值会把小内存路由器打 OOM 【通用】

- **现象**：点「更新订阅」/ 每周 `auto-update.sh` 跑完，路由器短暂全网断代理；
  `dmesg` 留 `Out of memory: Killed process (CrashCore) … anon-rss:64780kB`，
  `guardian.log` 同时报「可用内存仅 27MB」。用户侧就是「更新完订阅就连不上，过几分钟自己好」。
- **根因**：mihomo 热更新是 `PUT /configs` 带上整份新配置做 reload，新旧两份配置、
  规则集与 DNS 缓存在切换窗口内同时驻留，峰值约等于常驻的两倍。AX3000T 总内存
  239 MB、CrashCore 常驻 66–72 MB，余量只有 30 MB 左右，必然被 OOM killer 挑中。
  进程被杀后端口不再监听，而唯一兜底的 `guardian` 是 `*/5` 分钟一轮 —— 最长 5 分钟空窗。
- **解法**：`auto-update.sh` 的 hotupdate 成功分支之后加**探活 10s**
  （`pidof CrashCore` + `netstat -lnt | grep :7890`），不活就立刻 `start.sh start`，
  不等 guardian。要根治得降峰值：拆小规则集、`rule-providers` 走 `on-demand`、
  或把整份 reload 换成「先 stop 再 start」（牺牲可用性换内存，按需选）。
- **下次怎么避**：任何「整份配置 reload」的自动化都要在**自己这一步**兜底拉起，
  不能假定外部看门狗会及时救；探活判据用「进程在 + 端口在」两个条件，只看 `pidof` 会漏
  掉进程活着但监听失败的半死状态。
- **验证**：改后 `sh -n` rc=0，md5 与设备 `/etc/ShellCrash/auto-update.sh` 一致；
  手动 `start.sh start` 后 7890/7892 恢复监听、`google`/`opencode` 均 200。

<a id="p47"></a>

## 47. 两处静默失效：`type: file` 的规则集永不更新、`🛑 广告拦截` 默认成员是 DIRECT 【通用】

- **现象**（两处都不报错，只能靠横向比对发现）：
  ① 设备 `ls -l /etc/ShellCrash/ruleset/` 里 `cnip.mrs` 停在 `Sep 11`（冻结 62 天），
  同目录 `cn.mrs` / `porn.mrs` 都是 `11-12` —— 同一份配置里出现了两种「新鲜度」；
  ② `🛑 广告拦截` 组在面板里显示 `DIRECT`，而规则表里 1,630 条反广告规则全部指向它 ——
  只要 `cache.db` 被清、换核心或换设备重装，这批规则就集体放行，界面上看不出异常。
- **根因 ①**：`rule-providers` 的 `type: file` 是**纯本地文件**，内核既不下载也不校验，
  `interval` 写不写都不生效；只有 `type: http` / `inline` 才参与定时更新。
  `config/hooks/rules-cnip.sh:34` 原来就是 `type: file`，设备上那份文件因此是
  **第一次部署时的快照**，之后 62 天没动过（同目录别的 provider 都是 `http` + `interval`，
  所以只有它冻住 —— 这个反差就是判据）。
- **根因 ②**：这个组的定义**不在本仓**，来自上游订阅模板：`third-party/ShellCrash/rules/ShellClash.ini:24`
  ``custom_proxy_group=🛑 广告拦截`select`[]DIRECT`[]REJECT``，默认成员 `DIRECT` 在前；
  合并后的设备配置快照（`.work/rule-audit/config.snapshot.yaml:540-544`，gitignored 审计产物）
  就是这个顺序。运行态之所以真在拦截，靠的是 mihomo 的 `store-selected` 把面板上手选的
  `REJECT` 记进了 `cache.db` —— 默认值从来不是 `REJECT`，只是被运行态覆盖了。
- **解法 ①**：`rules-cnip.sh:41` 换成 http provider 带日更：
  `{type: http, behavior: ipcidr, format: mrs, path: ./ruleset/cnip.mrs, interval: 86400,
  url: https://testingcf.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geoip/cn.mrs}`。
  源地址**必须是 `@meta` 分支**：`@release/geo/geoip/cn.mrs` 与
  `github.com/.../raw/release/geoip/cn.mrs` 实测都是 404。`:51` 的「文件必须存在」校验
  保留（首装无缓存时的守卫），`:54-62` 注释改成「`path` 是内核的下载缓存，本地副本只是
  url 不可达时的兜底」。`RULE_LINE` 一行不动：cnip 排在域名规则**之前**且不加 `no-resolve`
  是故意的 —— 域名不在 geosite cn 表里、但解析到国内 IP 的服务靠它兜底直连。
- **解法 ②（尚未实施，判断为低收益高风险）**：不在本仓塞覆盖组 —— 组归属上游模板，
  硬塞进 `config/yamls/proxy-groups.yaml` 会和模板更新打架（`clash_modify.sh` 的拼接顺序、
  `reorder-groups.sh` 的同名去重都得替它让路）。**但 `guardian.sh` 巡检这条也暂缓**：
  11 天流量统计里 `🛑 广告拦截` 命中 0 行，收益≈0；而设备上的 `guardian.sh`
  （25,435 B，2026-11-06 调优版）比仓内 `openwrt/guardian.sh`（20,450 B 通用版）新，
  为这 0 收益改动核心守护脚本不划算。真要修，正确姿势是在**设备版**基础上加一段
  「`now != REJECT` 就 PUT 复位」，并加 `/etc/ShellCrash/.ad_group_manual` 开关文件
  尊重面板手切；期望状态在 `AX3000TOpenwrt` 仓 `docs/OPERATIONS.md:65` 已写成
  `🛑 广告拦截 = REJECT`。
- **下次怎么避**：① 新增 / 迁移 provider 一律 `type: http` + `interval`，`type: file`
  只当「url 不可达时的本地兜底」，永远不当日常来源；② 凡是「默认值靠运行态覆盖」的配置项
  （`store-selected`、`store-fake-ip`、面板手选项），都要假设**覆盖会丢** ——
  cache 一清就回落到配置文件里的默认值，所以默认值本身必须是安全值（拦截优先于放行）。
- **验证**：`bash -n config/hooks/rules-cnip.sh` rc=0；`curl -sI` 打到
  `.../@meta/geo/geoip/cn.mrs` = `200` / 37,470 B，同域 `@release` 分支 = `404`；
  广告拦截组的运行态选中项由 `guardian.log` 每 5 分钟一轮的巡检行核对。

<a id="p48"></a>

## 48. 规则表里两处「看不见的漏」：支付域被更早的 IP-CIDR 抢走、日均 65 MB 的域名全落 MATCH 兜底 【通用】

- **现象**：两者都**不报错、不断网**，只能靠逐条比对流量统计（`traffic-stats` 的 stats 行）发现：
  ① 11 天统计里出现 `🎥 NETFLIX / m.stripe.com / 37313 / 15287` —— 一个支付域被记在
  Netflix 组下；② MATCH 兜底吃掉 89.2 MB / 74 个域名（占总量 9.7%），其中
  `gh-proxy.com` 26.1 MB、`cdn.ldstatic.com` 13.8 MB、`s.immersivetranslate.com` 9.8 MB、
  `cloudflare-dns.com` 6.7 MB、`c.tenor.com` 6.1 MB、`api.gemai.cc` 4.7 MB ——
  这些**都是高频域**，却在规则表里一条都不存在。
- **根因 ①**：模板里的 `IP-CIDR,34.208.0.0/12,🎥 NETFLIX` 比
  `DOMAIN-SUFFIX,stripe.com,🌍 国外媒体` 更早（先匹配先赢），而 stripe 的 CDN 就在
  34.208/12 段里 → 域名规则永远轮不到。**IP 段规则能吃掉任何排在它之后的域名规则**，
  这类遮蔽在规则数上万时人眼查不出来。
- **根因 ②**：规则表只覆盖「订阅模板 ∪ 自定义 507 条」，既不在模板也不在自定义的域名
  一律落 `MATCH,🐟 漏网之鱼`。11 天里真实流量只碰到 78 条域名规则（占 4,350 条的 2.1%），
  3,599 条 0 命中 —— **覆盖率低不是问题，没覆盖到的高频域名才是**。
- **解法**：在 `config/generators/ai-rules-update.sh` 的 P0 段（生成物最前，早于所有 IP-CIDR）
  补支付域与兜底域：`stripe.com` / `cdn.ldstatic.com` / `s.immersivetranslate.com` /
  `cloudflare-dns.com` → 🚀 节点选择，另有 `gh-proxy.com`+`ghfast.top` → 🔗 GitHub 出口、
  `c.tenor.com` → 🌍 国外媒体、`api.gemai.cc` → 🤖 人工智能。八条全带 grep 自检，
  另加一条 awk 断言「stripe 必须在第一条 IP-CIDR 之前」——自检比规则本身更重要，
  否则下次有人把新规则加到「分类段」（IP-CIDR 之后）就静默失效。
- **下次怎么避**：① 凡是**支付 / 登录 / 鉴权**域，必须放进 P0 段（早于所有 IP-CIDR），
  不能和普通分类规则混在一起；② 域名规则与 IP 段规则混排时，先问「这段 IP 属于谁的 CDN」——
  `34.208.0.0/12` 是 AWS us-west-2，挂在任何业务组下都会连带吃掉一批无关域名；
  ③ 定期看 `traffic-stats` 的 MATCH 行，兜底流量占比超 5% 就说明有高频域没被显式覆盖。
- **验证**：生成器实跑 678 行 / 519 条；运行态 `rules:` 段首条即 stripe（第 583 行），
  早于 `IP-CIDR,34.208.0.0/12`（第 2921 行）2,338 条；实测 `gh-proxy.com` →
  `DomainSuffix` → 🔗 GitHub 出口、`s.immersivetranslate.com` → `DomainSuffix` → 🚀 节点选择；
  `ai-api-check.sh` 17 段全过。

<a id="p49"></a>

## 49. 单实例锁超时即接管，删掉的是活着的进程的锁 【通用】

- **现象**：两轮生成撞上时，偶尔出现「配置被写了两遍、第二遍结果比第一遍少几个组」，
  日志里没有任何错误；重跑一次又正常。233 MB 的机器上 8 个 `awk` pass 跑 10 秒以上是常态。
- **根因**：`mkdir` 锁等 10 秒拿不到就 `rm -rf` 接管 —— 但「等超时」不等于「持有者已死」。
  删掉的是活着进程 A 的锁；A 收尾时 `trap` 又无条件 `rm -rf`，把 B 刚接管的锁删掉，
  第三个进程于是也能进来，锁整体失效。
- **解法**：锁目录里写持有者 `pid`；超时后先 `kill -0` 判活，活着就打印「另一轮仍在重排（pid N），本轮跳过」
  并 `exit 0`（重排是幂等的，跳过等价），只有持有者已退出才接管；`trap` 释放前比对
  `"$(cat "$LOCK/pid")" = "$$"`，只删自己的锁。
- **下次怎么避**：任何「超时接管」的锁都必须能回答「持有者还活着吗」，否则超时语义等于
  「谁慢谁被抢」。`trap` 里的清理动作一律带归属判定。
- **验证**：本机预置锁 + 活 pid 842 → 打印跳过、配置零字节变化、锁仍在；`kill -9 842` 后接管 →
  锁清干净、产物 `SHA256=5F1CBA5F…49901` 与改动前一致；真并发 ×5 轮两钩子同时跑，
  最终哈希唯一值 `4D73BC55…82BC2`，无残留锁与临时文件。


<a id="p50"></a>

## 50. flush 之后逐条 nft add，失败就是半成品表且无回滚 【通用】

- **现象**：改了 `config/starts/fw_nftables.sh` 或某条 add 的参数在设备上不合法时，
  表现为「能上网但分流全没了」或直接断网，日志里一个字都没有，重启 ShellCrash 才恢复。
- **根因**：`nft flush table inet shellcrash` 之后是几十条独立的 `nft add`，每条各起一个
  nft 进程、各自可能失败；中间没有任何事务边界，失败点之前的规则已生效、之后的全缺。
- **解法**：flush 前把现有表 dump 到 `/tmp/ShellCrash/.nft.bak.$$`（只在备份里确实有
  `chain` 时才当保险，避免拿空表兜底），全部 add 完自检「这一轮至少建起一条链」；
  不满足就 `nft -f` 恢复上一份表，并往 stderr 留一行，不让故障静默。
- **下次怎么避**：nft 里只有 `nft -f 文件` 是原子的，逐条 `add` 永远不是事务。
  要真原子就得在内存里拼完整份 `.nft` 再 `nft -f` 一次 —— 那才是终态做法。
- **验证**：本机无 nft，用一个只按 `$1` 分派 `list`/`flush`/`add`/`-f` 的假 `nft` 跑三情形
  （`STUB_FAIL=1` 让 `add` 全失败，假 `nft` 放在临时 `PATH` 首位）：有备份 + add 全失败 →
  恢复并打印「已从备份恢复上一份表」，链数回到 1；有备份 + add 成功 → 不恢复、无输出；
  无备份 + add 全失败 → 不误恢复、链数 0。


<a id="p51"></a>

## 51. `reorder-groups.sh` 第一遍不幂等，是刻意保留的 【通用】

- **现象**：第一次生成时四个 `#自定义策略组` 的成员被补在成员表末尾，第二遍才按
  `order[]` 排到前面，看起来像 bug。
- **根因**：`order[]` 排序在「补成员」之后跑，第一遍补进去的成员还没有已知位置，只能追加。
- **为什么保留**：修法是补成员时直接插到 `order[]` 指定位置，但那会把 `🚀 节点选择`
  的首成员从 `DIRECT` 改成 `🛟 主备自动` —— select 组的首成员是缓存为空时的默认出口，
  等于把「直连」换成「走备用组」，备用组挂了就全断。这是可用性语义变化，证不出等价，
  故不动成功路径。
- **下次怎么避**：要动这里，先确认「首成员必须保持 `DIRECT`」这条业务约束还在；
  真要改顺序，得同时改默认出口策略并准备好回滚。
- **验证**：改动前后同一 fixture 产物 `SHA256=5F1CBA5F…49901` 一致；两遍生成后成员顺序
  与 `order[]` 一致。
