#!/bin/sh
# rules-prune.sh -- 对 mihomo config.yaml 的 rules 段做「零行为变化」裁剪。
# 删除: 完全重复 / 同目标冗余 / 被前序规则永久遮蔽(不可达) / find-process-mode=off 时的 PROCESS-NAME
# 用法: rules-prune.sh <config.yaml> [--check]
# 环境: RPRUNE_LOG(默认同目录 rules-pruned.log) / RPRUNE_MAX_PCT(默认 30, 超限拒绝写入)
set -eu

CFG="${1:?usage: rules-prune.sh <config.yaml> [--check]}"
CHECK=0
[ "${2:-}" = "--check" ] && CHECK=1
LOG="${RPRUNE_LOG:-$(dirname "$0")/rules-pruned.log}"
TMP="${CFG}.prune.$$"
MAXPCT="${RPRUNE_MAX_PCT:-30}"
FPM=$(awk '/^find-process-mode:/{v=$2; gsub(/[ \t"\x27]/,"",v); print v; exit}' "$CFG")

run_awk() {
  awk -v mode="$1" -v LOG="$LOG" -v FPM="$FPM" '
  function trim(s){ gsub(/^[ \t]+|[ \t]+$/,"",s); return s }
  function unq(s){ if (substr(s,1,1)=="\"" && substr(s,length(s),1)=="\"") s=substr(s,2,length(s)-2); return s }
  BEGIN { inr=0; total=0; del=0; kwn=0 }
  {
    if (!inr) {
      if ($0 ~ /^rules:[ \t]*$/) { inr=1 }
      print
      next
    }
    if ($0 ~ /^[^ \t]/) { inr=0; print; next }
    if ($0 ~ /^[ \t]*$/ || $0 ~ /^[ \t]*#/) { print; next }

    body=$0
    sub(/[ \t]+#.*$/, "", body)
    t=trim(body)
    if (substr(t,1,2) != "- ") { print; next }
    r=substr(t,3)
    n=split(r, a, ",")
    type=toupper(trim(a[1]))

    if (type == "MATCH" || type == "FINAL") { target=trim(a[2]); payload="*" }
    else if (type == "IP-CIDR" || type == "IP-CIDR6") { payload=trim(a[2]); target=trim(a[3]) }
    else if (type == "RULE-SET") { payload=trim(a[2]); target=trim(a[3]) }
    else { payload=unq(trim(a[2])); target=trim(a[n]) }
    if (target == "" && n >= 3) target=trim(a[3])

    total++
    reason=""
    key=type "|" payload "|" target
    if (type == "PROCESS-NAME" && FPM == "off") reason="process-off"
    else if (key in seen) reason="exact-dup"
    else seen[key]=1

    if (reason == "" && (type == "DOMAIN" || type == "DOMAIN-SUFFIX" || type == "DOMAIN-KEYWORD")) {
      d=tolower(payload)
      if (substr(d,1,2) == "+.") d=substr(d,3)
      else if (substr(d,1,1) == "+") d=substr(d,2)
      hit=""
      if (d in dT) hit=dT[d]
      if (hit == "") {
        m=split(d, lab, ".")
        for (k=1; k<=m; k++) {
          s=""
          for (j=k; j<=m; j++) s=s (j>k ? "." : "") lab[j]
          if (s in sT) { hit=sT[s]; break }
        }
      }
      if (hit == "" && type != "DOMAIN-KEYWORD") {
        for (i=1; i<=kwn; i++) if (index(d, kwS[i]) > 0) { hit=kwT[i]; break }
      }
      if (hit != "") {
        if (hit == target) reason="redundant"
        else reason="shadowed-by:" hit
      }
      if (type == "DOMAIN") { if (!(d in dT)) dT[d]=target }
      else if (type == "DOMAIN-SUFFIX") { if (!(d in sT)) sT[d]=target }
      else if (!(d in kwT)) { kwn++; kwS[kwn]=d; kwT[d]=target }
    }

    if (reason != "") {
      del++
      if (mode == "count") next
      printf "%s | %s,%s,%s | %s\n", strftime("%Y-%m-%d %H:%M:%S", systime()), type, payload, target, reason >> LOG
      next
    }
    if (mode == "count") next
    print
  }
  END {
    if (mode == "count") {
      if (total > 0) pct = del * 100.0 / total; else pct = 0
      printf "%d %d %.2f\n", total, del, pct
    }
  }
  ' "$CFG"
}

STAT=$(run_awk count | tail -1)
TOTAL=$(echo "$STAT" | cut -d" " -f1)
DEL=$(echo "$STAT" | cut -d" " -f2)
PCT=$(echo "$STAT" | cut -d" " -f3)

echo "rules: total=$TOTAL would-remove=$DEL ($PCT%) find-process-mode=${FPM:-unset}"

if [ "$CHECK" = "1" ]; then
  exit 0
fi
if [ "$TOTAL" -eq 0 ]; then
  echo "rules-prune: 未解析到 rules 段, 拒绝写入" >&2
  exit 3
fi
OVER=$(awk -v d="$DEL" -v t="$TOTAL" -v m="$MAXPCT" 'BEGIN{print (t>0 && d*100.0/t > m) ? 1 : 0}')
if [ "$OVER" = "1" ]; then
  echo "rules-prune: 删除比例超过 ${MAXPCT}%, 拒绝写入(解析可能出错), 用 RPRUNE_MAX_PCT 覆盖" >&2
  exit 2
fi
if [ "$DEL" -eq 0 ]; then
  echo "rules-prune: 无需裁剪"
  rm -f "$TMP"
  exit 0
fi

BAK="${CFG}.bak-prune-$(date +%Y%m%d-%H%M%S)"
cp -f "$CFG" "$BAK"
# 备份只留最近 KEEP 份：$CFG 在 /tmp/ShellCrash（48MiB tmpfs），每次生成都会
# 多留一份约 250KB 的整份配置；不清会把 /tmp 写满 → ENOSPC → 配置生成失败
# 退回基础配置（2026-12-31 实测堆到 178 份 / 44MB，占满 99%）。
KEEP="${RPRUNE_KEEP:-3}"
case "$KEEP" in ''|*[!0-9]*|0) KEEP=3 ;; esac
ls -1t "${CFG}".bak-prune-* 2>/dev/null | tail -n +$((KEEP + 1)) | while IFS= read -r old; do
  [ "$old" = "$BAK" ] || rm -f "$old"
done
: > "$LOG"
run_awk emit > "$TMP"
# 输出行数必须等于 原文行数 - 删除条数
OUT=$(wc -l < "$TMP")
IN=$(wc -l < "$CFG")
EXP=$((IN - DEL))
# 原文末行无换行符时 awk 会补一个, 允许 +1 偏差
if [ "$OUT" -lt "$EXP" ] || [ "$OUT" -gt $((EXP + 1)) ]; then
  echo "rules-prune: 行数校验失败 in=$IN out=$OUT del=$DEL, 放弃" >&2
  rm -f "$TMP"
  exit 4
fi
mv -f "$TMP" "$CFG"
echo "rules-prune: 已裁剪 $DEL 条, 明细见 $LOG"