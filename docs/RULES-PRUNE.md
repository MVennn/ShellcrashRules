# 规则裁剪 hook：rules-prune.sh

> **一句话**：把永不生效的规则从生成配置里线性剔掉的正本 —— 判据、接入位置、幂等、回滚与 2026-12-10 落地数据。

2026-12-10 落地。目标是把「永不生效」的规则从每份生成配置里线性剔掉，规则数下降而分流结果逐条不变。

## 为什么需要

节点规则来自三处叠加：自定义层 `yamls/rules.yaml`、上游模板 `rules.yaml`、`hooks/*.sh` 的 sed 插入。三处各自维护，必然出现同域重复、同目标冗余、以及被更早规则永久遮蔽的「死规则」。2026-12-10 实测运行配置 4372 条里，429 条永不生效（9.81%）。

历史工具 `config/archive/rules-dedup.sh` 做同一件事，但对每个域名遍历全部已见规则，复杂度 O(N²)；2026-10-22 在设备上由定时任务触发后直接断网，已归档禁用。本 hook 用 awk 关联数组分桶，复杂度 O(N × 域名标签数)，4.3k 条在 MT7981 上耗时 1 秒内。

## 判据（全部零行为变化）

mihomo 规则先匹配先赢，一条规则只要在它之前已有规则能命中同一域名，它就永不触发，删除不改变任何结果：

| 判据 | 说明 |
| --- | --- |
| exact-dup | 类型、域名、目标三者全同，保留第一条 |
| redundant | 前面已有同域名同目标规则覆盖（含后缀/关键词覆盖） |
| shadowed-by | 前面已有不同目标规则覆盖，本条永久不可达 |
| process-off | `find-process-mode: off` 时 PROCESS-NAME 永不命中 |

IP-CIDR / IP-CIDR6 只做 exact-dup，不做 CIDR 包含判定（保守）。MATCH 与 GEOIP 不参与。

## 用法

```
sh /etc/ShellCrash/rules-prune.sh /tmp/ShellCrash/config.yaml --check   # 只报数字
sh /etc/ShellCrash/rules-prune.sh /tmp/ShellCrash/config.yaml           # 就地裁剪
```

- 写入前要求：解析到的规则数 > 0；删除比例不超过 `RPRUNE_MAX_PCT`（默认 30%，超限视为解析错误直接退出）；输出行数必须等于原文行数减删除数（允许 1 行偏差，原文末行无换行）。
- 自动备份到 `<config>.bak-prune-<时间戳>`，**只保留最近 `RPRUNE_KEEP` 份（默认 3）**：`$CFG` 在 `/tmp/ShellCrash`（48MiB tmpfs），不清会把 `/tmp` 写满 → ENOSPC → 配置生成失败退回基础配置（2026-12-31 实测堆到 178 份 / 44MB、占满 99%）；
- 删除明细覆盖写入脚本同目录 `rules-pruned.log`（每行带时间、规则原文、判据）。
- 幂等：对已裁剪文件再跑一次得到 `would-remove=0`。

## 接入位置

`starts/clash_modify.sh` 的 hook 链，在 `rootfix-autopool.sh` 之后、`test_yaml` 之前：

```
run_hook "$CRASHDIR"/reorder-groups.sh     "$TMPDIR"/config.yaml
run_hook "$CRASHDIR"/rootfix-autopool.sh   "$TMPDIR"/config.yaml
run_hook "$CRASHDIR"/rules-prune.sh        "$TMPDIR"/config.yaml
test_yaml
```

放在最后是因为前面所有 hook 都可能追加规则，裁剪必须看到完整规则表。

## 2026-12-10 落地数据

- 运行配置：4372 条 → 3943 条（-429，9.81%），文件 4966 行 / 255,275 B → 4536 行 / 233,850 B。
- 逐条判据：exact-dup 123、redundant/shadowed 306（含 4 条 PROCESS-NAME）。
- 等价验证：54 个域名（Google/YouTube/Microsoft/Apple/AI/流媒体/广告/国内）在裁剪前后首个命中策略完全一致，0 处变化。
- 热重载：`PUT /configs {"path":"/etc/ShellCrash/config.yaml"}` 返回 204，`GET /rules` 报 3943 条，端到端 6 个站点探活正常。
- 回滚：`cp /tmp/ShellCrash/config.yaml.bak-prune-<时间戳> /tmp/ShellCrash/config.yaml` 后同样 PUT 一次。

## 已知分叉（2026-12-31 已合并）

原先设备版 `starts/clash_modify.sh` 多一条 `rootfix-autopool.sh` 调用、仓库版没有。2026-12-31 按 `docs/DEPLOY.md` 全量 diff 后合并：仓库版补回 `rootfix-autopool.sh`（脚本同时收进 `config/hooks/rootfix-autopool.sh`），仓库/设备/local-patches 三份哈希一致。

## 未做

- 宽泛 `DOMAIN-KEYWORD` 的收窄：`DOMAIN-KEYWORD,google,🤖 干净出口` 会吞下 YouTube，但生成器 `ai-rules-update.sh` 的注释写明这是有意为之（通用池出口被 Google 判为 CN，单会话单 IP），因此保留。
- 规则按 target 重排、AI 段合并：会改变匹配语义，需要逐段人工确认，不在零行为变化范围内。
