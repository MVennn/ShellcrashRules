#!/bin/sh
# match-test.sh <configA> <configB> -- 对固定域名表比较首个命中策略, 验证裁剪前后语义一致
A="${1:?configA}"; B="${2:?configB}"
DOMAINS="www.google.com googleapis.com www.googleapis.com youtubei.googleapis.com alt1-mtalk.google.com www.bing.com cn.bing.com login.microsoftonline.com onedrive.live.com xxx.sharepoint.com itunes.apple.com tv.apple.com www.apple.com www.icloud.com gateway.icloud.com cdn.auth0.com opendns.com sentry.io intercom.io statsigapi.net featuregates.org api.opera.com aspnetcdn.com ajax.aspnetcdn.com azureedge.net github.com raw.githubusercontent.com objects.githubusercontent.com pornhub.com www.pornhub.com xvideos.com claude.ai chat.openai.com api.openai.com api.anthropic.com www.netflix.com nflxvideo.net api.viu.com com.viu.pad www.baidu.com www.taobao.com www.qq.com www.zhihu.com www.bilibili.com api.bilibili.com www.douban.com mtalk.google.com alt6-mtalk.google.com www.googletagmanager.com doubleclick.net pagead2.googlesyndication.com 2mdn.net www.gstatic.com fonts.gstatic.com"
res() {
  awk -v doms="$DOMAINS" '
  function trim(s){ gsub(/^[ \t]+|[ \t]+$/,"",s); return s }
  function unq(s){ if (substr(s,1,1)=="\"" && substr(s,length(s),1)=="\"") s=substr(s,2,length(s)-2); return s }
  BEGIN { n=split(doms, D, " "); for(i=1;i<=n;i++) res[i]="(unmatched)"; inr=0 }
  {
    if (!inr) { if ($0 ~ /^rules:[ \t]*$/) inr=1; next }
    if ($0 ~ /^[^ \t]/) { inr=0; next }
    body=$0; sub(/[ \t]+#.*$/,"",body); t=trim(body)
    if (substr(t,1,2) != "- ") next
    r=substr(t,3); m=split(r,a,","); type=toupper(trim(a[1]))
    if (type=="MATCH"||type=="FINAL"){ tl=trim(a[2]); pl="*" }
    else if (type=="IP-CIDR"||type=="IP-CIDR6"||type=="RULE-SET"){ pl=trim(a[2]); tl=trim(a[3]) }
    else { pl=unq(trim(a[2])); tl=trim(a[m]) }
    for (i=1;i<=n;i++) {
      if (res[i] != "(unmatched)") continue
      d=tolower(D[i]); p=tolower(pl); hit=0
      if (type=="DOMAIN" && d==p) hit=1
      else if (type=="DOMAIN-SUFFIX" && (d==p || (length(d)>length(p) && substr(d,length(d)-length(p)) == "." p))) hit=1
      else if (type=="DOMAIN-KEYWORD" && index(d,p)>0) hit=1
      if (hit) res[i]=tl
    }
  }
  END { for(i=1;i<=n;i++) print D[i] " => " res[i] }
  ' "$1"
}
res "$A" > /tmp/mt-a.txt
res "$B" > /tmp/mt-b.txt
TOTAL=$(wc -l < /tmp/mt-a.txt)
DIFF=$(awk 'NR==FNR{a[$0]=1;next} !($0 in a)' /tmp/mt-a.txt /tmp/mt-b.txt | wc -l)
echo "checked=$TOTAL changed=$DIFF"
awk 'NR==FNR{a[FNR]=$0;next} a[FNR] != $0 {print "OLD: " a[FNR] "  NEW: " $0}' /tmp/mt-a.txt /tmp/mt-b.txt | head -20
