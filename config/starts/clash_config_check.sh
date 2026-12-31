#!/bin/sh
# Copyright (C) Juewuy

check_config() { #检查clash配置文件
    # 完整性检查（2026-12-31）：订阅经公共转换器下载很慢（实测 ~22KB/s、740KB 要 30s+），
    # 中途断流时 curl 仍打印 http_code=200，webget 据此当成功；截断件前半段 proxies 完好，
    # 能通过下面的节点检查，写进 yamls/config.yaml 后 mihomo 校验失败 → 回退基础配置
    # （当天 14:17 截在 4981 行，强撑 3 小时才被 guardian 30 分钟限频重试救回）。
    # 只接受「有 rules: 段且最后一条非空行以 - MATCH, 开头」的完整件（转换器用 ShellClash.ini 固定如此收尾）。
    if ! grep -q '^rules:' "$core_config_new" 2>/dev/null || \
       ! grep -v '^[[:space:]]*$' "$core_config_new" | tail -n 1 | grep -qE '^[[:space:]]*-[[:space:]]+MATCH,'; then
        echo "-----------------------------------------------"
        logger "配置文件不完整（疑似下载被截断），已丢弃！" 31
        echo "-----------------------------------------------"
        rm -f "$core_config_new"
        exit 1
    fi
    #检测节点或providers
    sed -n "/^proxies:/,/^[a-z]/ { /^[a-z]/d; p; }" "$core_config_new" >"$TMPDIR"/proxies.yaml
    if ! grep -Eq 'server:|server":|server'\'':' "$TMPDIR"/proxies.yaml && ! grep -q 'proxy-providers:' "$core_config_new"; then
        echo "-----------------------------------------------"
        logger "获取到了配置文件【$core_config_new】，但似乎并不包含正确的节点信息！" 31
        cat "$TMPDIR"/proxies.yaml
        sleep 1
        echo "-----------------------------------------------"
        echo "请尝试使用6-2或者6-3的方式生成配置文件！"
        exit 1
    fi
    rm -rf "$TMPDIR"/proxies.yaml
    #检测旧格式
    if cat "$core_config_new" | grep 'Proxy Group:' >/dev/null; then
        echo "-----------------------------------------------"
        logger "已经停止对旧格式配置文件的支持！！！" 31
        echo -e "请使用新格式或者使用【在线生成配置文件】功能！"
        echo "-----------------------------------------------"
        exit 1
    fi
    #检测不支持的加密协议
    if cat "$core_config_new" | grep 'cipher: chacha20,' >/dev/null; then
        echo "-----------------------------------------------"
        logger "已停止支持chacha20加密，请更换更安全的节点加密协议！" 31
        echo "-----------------------------------------------"
        exit 1
    fi
    #检测并去除无效策略组
    [ -n "$url_type" ] && ckcmd xargs && {
        cat "$core_config_new" | sed '/^rules:/,$d' | grep -A 15 "\- name:" | xargs | sed 's/- name: /\n/g' | sed 's/ type: .*proxies: /#/g' | sed 's/- //g' | grep -E '#DIRECT $|#DIRECT$' | grep -Ev '全球直连|direct|Direct' | awk -F '#' '{print $1}' >"$TMPDIR"/clash_proxies
        while read line; do
            sed -i "/- $line/d" "$core_config_new"
            sed -i "/- name: $line/,/- DIRECT/d" "$core_config_new"
        done <"$TMPDIR"/clash_proxies
        rm -rf "$TMPDIR"/clash_proxies
    }
}