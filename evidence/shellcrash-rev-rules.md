# ShellcrashRules 代码审查分片 — 规则生成与注入（rev-rules）

> 覆盖：ai-rules-update.sh（769 行）、rules-cnip.sh（260）、rules-mid.sh（162）、rules-porn.sh（108）、fake_ip_filter（22）、fake_ip_filter.list（160）逐行读完；generated/rules.yaml 全量机器比对 + 结构抽样；RULE-AUDIT.md / PITFALLS.md / check-rules.py 作口径参考。只读，未改任何文件。共 8 条。

---

## 高

### 1. 下载失败/被截断时静默产出残缺 rules.yaml —— 退出码丢弃 + 有效规则数守卫只数硬编码规则

**F:\Project\ShellcrashRules\config\generators\ai-rules-update.sh:63-68**

```sh
uclient-fetch -q -O "$TMP" -T 30 "$SRC" 2>/dev/null
if [ ! -s "$TMP" ] || ! grep -qF "payload:" "$TMP"; then
	echo "下载或校验失败，未做任何修改"
	rm -f "$TMP"
	exit 1
fi
```

**F:\Project\ShellcrashRules\config\generators\ai-rules-update.sh:580-585**

```sh
n=$(grep -c "^- " "$OUT_TMP")
rm -f "$TMP"
if [ "$n" -lt 50 ]; then
	echo "警告: 规则条数异常($n)，请检查 $OUT_TMP"
	exit 1
fi
```

- **类型**：错误处理吞异常 / 阈值失效 / 静默失效
- **严重度**：高
- **触发**：(a) uclient-fetch 退出码被完全丢弃（无 `||`、无 `$?` 判断），`-T 30` 超时写出的部分文件只要含首行 `payload:` 就通过 64 行两道判据；(b) 上游改成带引号或 `keyword:` 形式，awk(402-409) 一条不认，只剩 `payload:` 头。
- **后果**：$OUT_TMP 通过全部断言并 `mv` 覆盖 rules.yaml，打印“已更新 $n 条”。实测该生成器 324 条 echo 字面量、输出 519 条规则 → 硬编码占 62%，阈值 50 只有硬编码量的 1/6，**上游整段丢失也过不了这道闸**。AI 组随之消失，Gemini/OpenAI 回落模板规则（即 PITFALLS §8/§23 记录的“Google 判 CN”形态）。
- **判定理由**：实测拉取上游 `category-ai-chat-!cn.yaml` = 221 行 / 219 条，首行即 `payload:`，其中 182 条 `+.`、37 条裸域、0 条引号、0 条 `keyword:`；输出 519 条与 324 条 echo 字面量为机器比对结果。截断后仍含 `payload:` 这条路径在代码与实测格式上都成立，而 586-759 的断言一条都不碰上游派生规则。

### 2. 干净出口关键规则零断言 + 子串断言 + 首次去重 → 上游一扩类就静默掉组

**F:\Project\ShellcrashRules\config\generators\ai-rules-update.sh:567-578**

```sh
} | awk '
	# 同一 (类型, 域名) 只保留第一次出现。顶部覆盖（opencode / Google 服务）
	# 在最前面，所以后面 geosite 与修正层里的同键规则会被丢掉。
	/^- / {
		line=$0
		sub(/^-[[:space:]]*/, "", line)
		split(line, a, ",")
		key=a[1] "," a[2]
		if (seen[key]++) next
	}
	{ print }
' > "$OUT_TMP"
```

**F:\Project\ShellcrashRules\config\generators\ai-rules-update.sh:606-613**

```sh
if ! grep -qF "play.googleapis.com,$CL" "$OUT_TMP"; then
	echo "警告: Google 出口覆盖规则丢失，请检查 $OUT_TMP"
	exit 1
fi
if ! grep -qF "googleapis.com,$CL" "$OUT_TMP" || ! grep -qF "bing.com,Ⓜ️ 微软服务" "$OUT_TMP"; then
	echo "警告: 分类修正层丢失，请检查 $OUT_TMP"
	exit 1
fi
```

- **类型**：规则遮蔽 / 自检判据失效 / 回退缺失
- **严重度**：高
- **触发**：上游 geosite 新增一条 `+.google.com`、`+.gstatic.com` 或 `+.googleapis.com`（该分类扩类时最可能的一步）。它经 402-409 变成 `DOMAIN-SUFFIX,google.com,🤖 人工智能` 落在 geosite 段（生成物 300-520 行），**早于**分类修正层 448/467/469 行的 `$CL` 版本，去重按 (type,domain) 保留首次出现 → 三条干净出口规则整行消失且无任何输出。
- **后果**：Google 全族从 `🤖 干净出口` 掉到 `🤖 人工智能`，Gemini/Play/账号登录改走 AI 组出口（正是文件头 33-36 行注释要避免的场景）。610 行的 `grep -qF "googleapis.com,$CL"` 是子串匹配，会被 304 行 `play.googleapis.com,🤖 干净出口` 满足；而 `google.com,$CL`、`gstatic.com,$CL` 这两条最关键的规则**全文无任何断言**（tools/check-rules.py:119-124 的 must_exist 只有 workbuddy.ai / z.ai / bigmodel.cn / RULE-SET,porn 四条）。
- **判定理由**：去重键与 first-wins 见 570-576；实测生成物已有 5 组同键重复（gvt1.com、gemini.google.com、gemini.gstatic.com、generativelanguage.googleapis.com、cas-bridge.xethub.hf.co），证明“后写的那行确实被静默吃掉”；304 行使 610 行断言可被满足。上游当前 219 条里无 `+.google.com`，故这是“下次扩类即触发”，不是当前已发生的故障，不虚报。

---

## 中

### 3. 固定名 /tmp 临时文件：无 O_EXCL、cleanup 不删、产物权限随分支漂移

**F:\Project\ShellcrashRules\config\generators\ai-rules-update.sh:37 / 52-61**

```sh
TMP=/tmp/ai-rules-$$.yaml
...
OUT_TMP=""
cleanup() {
	[ -n "$OUT_TMP" ] && [ -f "$OUT_TMP" ] && rm -f "$OUT_TMP"
	rmdir "$LOCKDIR" 2>/dev/null
}
...
OUT_TMP=$(mktemp "$OUT.XXXXXX" 2>/dev/null) || OUT_TMP="$OUT.tmp.$$"
```

- **类型**：临时文件权限 / 路径安全 / 清理遗漏
- **严重度**：中
- **触发**：(a) 63 行下载期间 SIGINT/SIGTERM/断电 —— `trap cleanup EXIT` 只删 $OUT_TMP，$TMP 仅在 66/581 两条正常路径被删，`/tmp/ai-rules-<pid>.yaml` 残留；(b) 路由器 uptime 长、PID 空间小，回绕后 root 的 `-O` 直接截断同名文件；(c) /tmp 允许任何本地用户在脚本启动前预建该名（或符号链接），root 的 uclient-fetch 写穿。
- **后果**：以 root 定时任务身份造成任意文件被覆盖或 /tmp 堆积；另 mktemp 分支 0600 与回退分支 `> "$OUT.tmp.$$"`（umask 默认 0644）不一致，`mv -f` 后设备上 rules.yaml 权限随当次分支漂移。
- **判定理由**：cleanup 的删除集合只有 $OUT_TMP（54 行），$TMP 不在其中；37 行是字面量 + `$$`，无 mktemp、无 `set -C`，而 63 行 `-O` 的语义就是打开即截断。全文件无 umask/chmod/install -m。

### 4. provider 条件注入 vs 规则无条件输出：组一改名就留悬空 RULE-SET

**F:\Project\ShellcrashRules\config\hooks\rules-porn.sh:48-53**

```sh
awk -v tg="$GROUP" '
/^proxy-groups:[ ]*$/ { ing=1; next }
ing && /^[^ ]/ { ing=0 }
ing && index($0, "- name: " tg) { found=1 }
END { exit !found }
' "$CFG" || { echo "rules-porn: proxy group not found, skip"; exit 0; }
```

**F:\Project\ShellcrashRules\config\generators\ai-rules-update.sh:170**

```sh
echo "- RULE-SET,porn,📺 大流量"
```

- **类型**：失败模式不一致 / 悬空引用 / 静默降级
- **严重度**：中
- **触发**：`📺 大流量` 被改名或从 proxy-groups.yaml 移除（该组在本仓定义，改一次即触发）。rules-porn.sh 打印 skip 并 **exit 0**，而 rules.yaml 里那条 `- RULE-SET,porn,` 由 ai-rules-update.sh 170 行无条件写出，生成器侧 637 行还有断言确保它在。
- **后果**：`CrashCore -t` 因引用不存在的 rule-set 失败 → F:\Project\ShellcrashRules\config\starts\clash_modify.sh:249-260 整体回退“基础配置”，**全部自定义规则与自定义策略组一起失效**，只在 syslog 留一行 logger，两侧脚本都报成功。
- **判定理由**：53 行是 `exit 0` 而非 exit 1；170 行无任何条件；clash_modify.sh:250-259 的 fallback 分支确实把基础配置拼回去并 `mv -f config.yaml error.yaml`。rules-porn.sh 自己的注释承认“the config would be invalid anyway”，却没把 skip 升级为失败——这层是唯一“两边都报成功、整层配置消失”的路径。

### 5. `RULE-SET,cn` 已存在于目标区间外时只告警不改位，CN 直连中间层永远补不回来

**F:\Project\ShellcrashRules\config\hooks\rules-mid.sh:110-119**

```sh
if [ -n "$OTHER" ]; then
	echo "rules-mid: WARN: $CN_RULE already exists at line $OTHER (outside target interval $LAST_TG..$EDGE_LINE), no change" >&2
	exit 0
fi
```

- **类型**：静默失效 / 幂等判据过宽
- **严重度**：中
- **触发**：`- RULE-SET,cn,🎯 全球直连` 落在 `LAST_TG..EDGE_LINE` 窗口外 —— 模板更新把某条 Telegram 域名规则挪到插入点之后（窗口下界随之上移，见 76-83 行动态推导），或维护时手工在 rules 尾部补过这条，或 ProxyMedia 首条锚点被改写成带尾注释而 68 行 `index($0, edge)` 找不到。
- **后果**：以退出码 0 结束、构建继续，`RULE-SET,cn` 留在 ProxyMedia 宽泛代理规则**之后** —— 正是脚本头部要修的故障（国内域名被宽泛代理规则抢走），只剩一行 stderr WARN，调用方不判它。
- **判定理由**：116-119 是 `exit 0`；判据窗口是随模板漂移的量，不是稳定锚点。

### 6. `*.126.net` 违反“*.X 只匹配单标签”的既有结论，网易云 CDN 仍拿假 IP

**F:\Project\ShellcrashRules\config\fakeip\fake_ip_filter.list:36-39**

```text
#放行网易云音乐
music.163.com
*.music.163.com
*.126.net
```

- **类型**：通配语义误用（文档已定，代码仍违反）
- **严重度**：中（已在 docs/PITFALLS.md §3 记录，本行违规仍在）
- **触发**：网易云音频 CDN 主机是 `m701.music.126.net` / `m804.music.126.net` 这类**两级**前缀，`*.126.net` 只匹配 `music.126.net` 一级。
- **后果**：这些主机继续返回 fake-IP（198.18.0.0/15），客户端按假 IP 建连 → 走规则兜底（`MATCH,🐟 漏网之鱼`），而该段本意是让音乐 CDN 拿真实 IP；受影响的是最吃带宽那条链路。
- **判定理由**：PITFALLS.md:94-111 明确 `*.X` 单标签、`+.X` 任意深度，:109 要求 fake-ip 清单一律用 `+.域名`；clash_modify.sh:45 原样拼进 `fake-ip-filter`（只 `grep -v '#'` 加引号），不做语义转换。同文件 73/84-86/98-101 的中段通配不在本条主张范围（见分片结论）。

### 7. 生成器写 16 个策略组名却零存在性预检（三个钩子都做了）

**F:\Project\ShellcrashRules\config\generators\ai-rules-update.sh:331-345（示例段，全文件同类共 16 个组名）**

```sh
echo "- DOMAIN-SUFFIX,ai.com,🤖 人工智能"
...
echo "- DOMAIN-SUFFIX,character.ai,🤖 人工智能"
echo "- DOMAIN-SUFFIX,you.com,🤖 人工智能"
```

- **类型**：输入未校验 / 回退缺失
- **严重度**：中
- **触发**：生成的规则引用了最终配置里不存在的组名。实测 generated/rules.yaml 用到 13 个组（`🤖 人工智能` 255 条、`📺 大流量` 62、`🤖 干净出口` 58、`🎯 全球直连` 39、`🚀 节点选择` 34、`🛑 广告拦截` 26、DIRECT 20、`🔗 GitHub 出口` 8、`🎬 B站解锁` 3、`🎥 DisneyP` 3、`Ⓜ️ 微软服务` 2、`🌍 国外媒体` 2、`𝕏 媒体` 1），而本仓 config/yamls/proxy-groups.yaml 只定义 15 个、其中不含 🎯 全球直连 / 🤖 人工智能 / 🚀 节点选择 / 🌍 国外媒体 / 🛑 广告拦截 / 🎥 DisneyP 等——这些全来自上游 ShellCrash 模板。模板一改组名（post-sc-update.sh 存在的理由），生成器仍写旧名。
- **后果**：`CrashCore -t` 拒载 → clash_modify.sh:249-260 回退基础配置 → 自定义规则与策略组整层静默失效，生成器仍打印“已更新 N 条”。
- **判定理由**：全文件无 proxy-groups 字样（除注释）；rules-cnip.sh:71-76、rules-mid.sh:60-65、rules-porn.sh:48-53 三处都有组存在性预检，唯一没有这道闸的正是产出 519 条规则的那个脚本。本条不断言任何组当下已失效（设备侧 remap/上游模板可提供），只断言“缺这道预检”与三个钩子不一致。

---

## 低

### 8. `Mijia Cloud` 是分类标题不是域名，该段小米放行等于没写

**F:\Project\ShellcrashRules\config\fakeip\fake_ip_filter.list:128-133**

```text
#shark007 Codecs
shark007.net
#Mijia
Mijia Cloud
#Xiaomi
+.market.xiaomi.com
```

- **类型**：无效条目 / 静默无害化
- **严重度**：低
- **触发**：`grep -v '#'` 只剔含 `#` 的行，`Mijia Cloud` 不含 `#` → 被 clash_modify.sh:45 拼成 `    - 'Mijia Cloud'` 写进 fake-ip-filter。
- **后果**：该条目永远匹配不到主机名（含空格）；更实际的是 `#Mijia` 之下**一条真实小米域名都没有**，米家设备域名照旧拿 fake-IP。clash_modify.sh:72 的 sniffer skip-domain 里也带同一个串，属同源复制。
- **判定理由**：131 行是裸文本无点号；上游该处是注释式分类标题，去掉 `#` 后残留。只主张“该条目无效 + 该段为空”，不主张米家必然异常。

---

## 已在 docs/ 记录，本次核对的现状

| 文档条目 | 现状核对 |
|---|---|
| PITFALLS §3（`*.X` 单标签 / `+.X` 任意深度，:94-111） | 规则仍被违反：fake_ip_filter.list:39（发现 6） |
| PITFALLS §47（rules-cnip 的 type: file 冻结 62 天） | **已修**：rules-cnip.sh:41 现为 type: http + interval: 86400，与 :34-37 注释一致，不计入发现 |
| PITFALLS §48（stripe 早于所有 IP-CIDR / P0 段） | **已实现**：生成器 79-86 为 P0 段、760-763 为 awk 顺序断言；实测输出 stripe 第 9 行、首个 IP-CIDR 第 123 行 |
| PITFALLS §25（并发 start.sh → rules-cnip 行数校验失败） | 代码侧**仍无锁**，仅靠“disable init.d”的运维规避；属已知问题，未计入 8 条 |
| PITFALLS §23（宽泛 Google 遮蔽广告 REJECT） | **已实现**：生成物 530-552 为 17 条 carve-out，早于 582/583 的 google.com 与 DOMAIN-KEYWORD,google（实测行号） |
| PITFALLS §28（名单不可穷举，用 provider） | **已实现**：rules-porn.sh 注入 provider、规则只留 1 条；但两侧失败语义不一致（发现 4） |

---

## 分片结论

**最危险的 3 个点**

1. **发现 1**：下载不判退出码 + 阈值只有硬编码量的 1/6 —— 上游整段丢失时脚本会主动覆盖一份看似正常、实际只剩硬编码的 rules.yaml，并打印成功。静默失效叠加无回滚，本地没有任何信号。
2. **发现 2**：`google.com` / `gstatic.com` 两条干净出口规则零断言，`googleapis.com,$CL` 又是可被子串满足的断言；配合 first-wins 去重，上游加一条 `+.google.com` 就能把 Google 全族推回 AI 组，而 15 组断言全绿。
3. **发现 4**：provider 条件注入 vs 规则无条件输出 —— 唯一“两侧都报成功、整层自定义配置被回退成基础配置”的路径，排查时极易误判成“配置没生效”。

**最没把握、需主线复核的 2 个点**

1. **中段通配是否真失效**：fake_ip_filter.list:73 `localhost.*.weixin.qq.com`、84-86 `xbox.*.*.microsoft.com` / `*.*.xboxlive.com` / `xbox.*.microsoft.com`、98-101 `+.stun.*.*` 共 7 行只靠中段 `*` 生效。PITFALLS 只固化了 `*.`/`+.` **前缀**两种语义，未覆盖中段 `*`；若 mihomo 对该类串走 wildcard 匹配这 7 行有效，否则是 7 条死条目（微信登录、Xbox、STUN 的 fake-IP 排除全落空）。差的证据：设备上 CrashCore 版本 + 该版本 fake-ip-filter 匹配实现，或一条实测（临时加 `a.*.example.test` 观察是否命中）。
2. **rules-cnip.sh:99-101 的 cn: 缩进取值**（`if (cn_line == 0 && $0 ~ /^[ ]+cn:[ ]*/) { cn_line=NR; cn_ind=ind($0) }`）：它拿 rule-providers 块里第一条缩进后以 cn: 开头的行当新条目缩进；若块内更早存在嵌套 cn:（别的 provider 子键），cnip: 会被插进别人的子层，而 223-226 行两道自检（块内出现 1 次 + 不是顶层键）在文本层仍全部通过。差的证据：一个含嵌套 cn: 的 rule-providers 用例（当前设备配置与仓内快照都无此结构，无法现场证实）。
