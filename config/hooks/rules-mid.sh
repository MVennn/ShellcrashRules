#!/bin/sh
# rules-mid.sh —— 在生成的 config.yaml 中插入 CN 直连中间层
#
# 用法: rules-mid.sh /path/to/config.yaml
#
# 插入位置: rules: 段内，ProxyMedia 第一条规则
#           "DOMAIN-SUFFIX,edgedatg.com,🌍 国外媒体" 之前。
# 目的:     让服务规则优先，同时让 CN 直连先于 ProxyMedia/ProxyLite 的宽泛代理规则。
# 锚点不再依赖 "📲 电报消息" 组名（该组已删除），改用
#           Telegram 域名规则 + ProxyMedia 首条规则双重定位。
# 降级:     锚点是订阅里的具体规则行，订阅改版就会消失。此时不再直接失败（失败 =
#           CN 直连中间层整段不插入），改为插到 MATCH 兜底行之前并打 warning；
#           只有连 MATCH 都找不到才退出非 0。
#
# 由 starts/clash_modify.sh 在 merger_yaml 之后、test_yaml 之前调用。
# 特性: 幂等；先在原文件同目录写临时文件并做完整性校验，
#       全部通过后才用 mv 原子替换；任何失败都不改动原文件。

set -u

CFG="${1:-}"
RULE_LINE=' - RULE-SET,cn,🎯 全球直连'
EDGE_RULE='- DOMAIN-SUFFIX,edgedatg.com,🌍 国外媒体'
CN_RULE='- RULE-SET,cn,🎯 全球直连'

die() {
	echo "rules-mid: $*" >&2
	exit 1
}

[ -n "$CFG" ] || die "usage: $0 /path/to/config.yaml"
[ -f "$CFG" ] || die "no such file: $CFG"
[ -r "$CFG" ] || die "not readable: $CFG"
DIR=$(dirname "$CFG")
[ -w "$DIR" ] || die "directory not writable: $DIR"

# ---------- 1. 预检：rule-providers.cn 必须存在且 behavior: domain / format: mrs ----------
awk '
function indent(s) { match(s, /^[ ]*/); return RLENGTH }
/^rule-providers:[ ]*$/ { inrp=1; next }
inrp && /^[^ ]/ { inrp=0 }
inrp && !incn && /^[ ]+cn:[ ]*/ {
	incn=1
	cnind=indent($0)
	rest=$0
	sub(/^[ ]+cn:[ ]*/, "", rest)
	if (rest != "") {
		if (index(rest, "behavior: domain")) bd=1
		if (index(rest, "format: mrs")) fm=1
	}
	next
}
inrp && incn {
	if ($0 ~ /^[ ]*$/) next
	if (indent($0) <= cnind) { incn=0; next }
	if (index($0, "behavior: domain")) bd=1
	if (index($0, "format: mrs")) fm=1
}
END { exit !(bd && fm) }
' "$CFG" || die "rule-providers.cn missing or not (behavior: domain, format: mrs)"

# ---------- 2. 预检：目标策略组必须存在 ----------
awk '
/^proxy-groups:[ ]*$/ { ing=1; next }
ing && /^[^ ]/ { ing=0 }
ing && index($0, "- name: 🎯 全球直连") { found=1 }
END { exit !found }
' "$CFG" || die "proxy group not found: 🎯 全球直连"

# ---------- 3. 定位：第一条 ProxyMedia 规则（CN 直连插在它之前）----------
EDGE_LINE=$(awk -v edge="$EDGE_RULE" '
/^rules:[ ]*$/ { inr=1; next }
inr && /^[^ ]/ { inr=0 }
inr && index($0, edge) { print NR; exit }
' "$CFG")
# ---------- 4. 定位：它之前的最后一条 Telegram 域名规则（顺序校验）----------
# 锚点缺失或顺序不成立都不再 die：clash_modify.sh 对钩子非 0 退出只打一条 warning，
# 直接失败等于 CN 直连中间层静默不插入（审查 L10）。改为降级到 MATCH 之前。
LAST_TG=0
DEGRADED=
if [ -n "$EDGE_LINE" ]; then
	LAST_TG=$(awk -v edge="$EDGE_LINE" '
/^rules:[ ]*$/ { inr=1; next }
inr && /^[^ ]/ { inr=0 }
inr && NR < edge && (index($0,"t.me") || index($0,"tdesktop.com") || index($0,"telegra.ph") || index($0,"telegram.me") || index($0,"telegram.org")) { n=NR }
END { print n+0 }
' "$CFG")
	[ "$LAST_TG" -gt 0 ] || DEGRADED=1
	if [ "$LAST_TG" -ge "$EDGE_LINE" ]; then
		DEGRADED=1
	fi
else
	DEGRADED=1
fi

# ---------- 5. 降级插入点：MATCH 兜底行之前 ----------
# MATCH 永远是 rules: 的最后一条，插在它前面仍保证 CN 直连先于兜底命中，
# 只是失去了「先于 ProxyMedia/ProxyLite 宽泛代理规则」的优先级。
AT_LINE=$EDGE_LINE
if [ -n "$DEGRADED" ]; then
	AT_LINE=$(awk '
/^rules:[ ]*$/ { inr=1; next }
inr && /^[^ ]/ { inr=0 }
inr && /^[ ]*-[ ]*[Mm][Aa][Tt][Cc][Hh](,|[ ]|$)/ { print NR; exit }
' "$CFG")
	[ -n "$AT_LINE" ] || die "neither ProxyMedia anchor ($EDGE_RULE) nor MATCH rule found in $CFG"
	echo "rules-mid: WARN: 原始插入点缺失（ProxyMedia 锚点或 Telegram 域名规则），降级为插入到 MATCH 行之前（第 $AT_LINE 行）" >&2
fi

# ---------- 6. 幂等：目标区间内已有该规则则不重复插入 ----------
EXIST=$(awk -v s="$LAST_TG" -v e="$AT_LINE" -v cn="$CN_RULE" '
/^rules:[ ]*$/ { inr=1; next }
inr && /^[^ ]/ { inr=0 }
inr && NR > s && NR < e {
	L=$0
	sub(/^[ \t]+/, "", L)
	sub(/[ \t]+$/, "", L)
	sub(/[ \t]+#.*$/, "", L)
	sub(/[ \t]+$/, "", L)
	if (L == cn) { print NR; exit }
}
' "$CFG")
if [ -n "$EXIST" ]; then
	echo "rules-mid: already present at line $EXIST (between $LAST_TG and $AT_LINE), no change"
	exit 0
fi

# ---------- 7. 同规则若已出现在其他位置，也不制造重复 ----------
OTHER=$(awk -v cn="$CN_RULE" '
/^rules:[ ]*$/ { inr=1; next }
inr && /^[^ ]/ { inr=0 }
inr {
	L=$0
	sub(/^[ \t]+/, "", L)
	sub(/[ \t]+$/, "", L)
	sub(/[ \t]+#.*$/, "", L)
	sub(/[ \t]+$/, "", L)
	if (L == cn) { print NR; exit }
}
' "$CFG")
if [ -n "$OTHER" ]; then
	# M-3：规则落在目标窗口外时，原来只告警 + exit 0，CN 直连中间层就永久停在
	# 错误层（早于广告段或晚于 GEOIP），而退出码 0 让上层以为已处理完。
	# 改成把错位那行删掉再走下面的插入流程，让位置收敛回窗口内。
	echo "rules-mid: WARN: $CN_RULE at line $OTHER is outside target interval $LAST_TG..$AT_LINE, relocating" >&2
	RELOC="$CFG.rules-mid.reloc.$$"
	awk -v del="$OTHER" 'NR != del' "$CFG" > "$RELOC" || die "relocate failed"
	cat "$RELOC" > "$CFG" || die "relocate write failed"
	rm -f "$RELOC"
	# 删掉一行后窗口下界前移
	[ "$OTHER" -lt "$AT_LINE" ] && AT_LINE=$((AT_LINE - 1))
fi

# ---------- 8. 写临时文件 ----------
# cp -p 先把临时文件建出来，下面的重定向只截断内容，权限位/属主沿用原文件。
# 不能用 `ls -l | substr($1,2,9)` 取 "rw-r--r--" 再 chmod：GNU chmod 不接受
# 这种符号模式（busybox 碰巧接受），PC 上复现时会静默退回 umask 默认值。
TMP="$CFG.rules-mid.$$"
trap 'rm -f "$TMP"' EXIT HUP INT TERM
cp -p "$CFG" "$TMP" || die "failed to create $TMP"
awk -v at="$AT_LINE" -v ins="$RULE_LINE" '
NR == at { print ins }
{ print }
' "$CFG" > "$TMP" || die "failed to write $TMP"

# ---------- 9. 校验：只多一行、位置正确、其余内容逐行一致 ----------
[ -s "$TMP" ] || die "output is empty"

NIN=$(awk 'END { print NR }' "$CFG")
NOUT=$(awk 'END { print NR }' "$TMP")
[ "$NOUT" -eq $((NIN + 1)) ] || die "line count mismatch ($NIN -> $NOUT)"

awk -v at="$AT_LINE" -v ins="$RULE_LINE" '
FNR == NR { a[FNR]=$0; n=FNR; next }
{
	if (FNR == at) {
		if ($0 != ins) bad=1
		next
	}
	j = (FNR > at) ? FNR - 1 : FNR
	if ($0 != a[j]) bad=1
}
END {
	if (FNR != n + 1) bad=1
	exit bad
}
' "$CFG" "$TMP" || die "content integrity check failed"

RIN=$(awk '/^rules:[ ]*$/ { inr=1; next } inr && /^[^ ]/ { inr=0 } inr && /^[ ]+- / { n++ } END { print n+0 }' "$CFG")
ROUT=$(awk '/^rules:[ ]*$/ { inr=1; next } inr && /^[^ ]/ { inr=0 } inr && /^[ ]+- / { n++ } END { print n+0 }' "$TMP")
[ "$ROUT" -eq $((RIN + 1)) ] || die "rule count mismatch ($RIN -> $ROUT)"

# ---------- 10. 原子替换 ----------
mv -f "$TMP" "$CFG" || die "failed to replace $CFG"
if [ -n "$DEGRADED" ]; then
	echo "rules-mid: inserted '$RULE_LINE' at line $AT_LINE (degraded: before MATCH)"
else
	echo "rules-mid: inserted '$RULE_LINE' at line $AT_LINE (after Telegram rule at line $LAST_TG)"
fi
exit 0
