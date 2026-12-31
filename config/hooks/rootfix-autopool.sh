#!/bin/ash
# ROOTFIX_AUTOPOOL_V5
# A) 所有分组探活 url http->https; B) tolerance -> 200; C) 自动选择池保留全部节点 (不收敛)
CONFIG="$1"
[ -n "$CONFIG" ] && [ -f "$CONFIG" ] || exit 0
OUT="$CONFIG.rootfix"
awk '
  /^[[:space:]]*url:[[:space:]]*http:\/\// { i=index($0,"http:"); print substr($0,1,i-1) "https:" substr($0,i+5); next }
  /^[[:space:]]*tolerance:/ { match($0,/^[[:space:]]*/); print substr($0,1,RLENGTH) "tolerance: 200"; next }
  { print }
' "$CONFIG" > "$OUT"
[ -s "$OUT" ] || { echo "SKIP empty"; exit 0; }
mv -f "$OUT" "$CONFIG"
echo "APPLIED keep-all"
exit 0
