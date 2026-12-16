# 工具用法

> **一句话**：本仓与配套工具箱仓里那几个脚本「干什么、在哪、怎么跑、要传什么参数」的正本 ——
> 订阅更新后的**校验顺序**不在这里，见 [MAINTENANCE.md](MAINTENANCE.md) §2。

---

## 1. 工具在哪

| 工具 | 在哪 | 跑在哪 | 会不会改设备状态 |
|---|---|---|---|
| AI 接口自检 `ai-api-check.sh` | 本仓 `config/`，设备侧 `/etc/ShellCrash/` | 路由器上 | ⚠️ 少数几段带自动修复（改 log-level、修 `task.sh` 路径、重载 nft 表） |
| 健康快照 `health-snapshot.sh` | 本仓 `config/`，设备侧 `/etc/ShellCrash/` | 路由器上 | ❌ 只读（只 `nft list` 与读 `/proc`，不重启、不改配置、不写设备状态） |
| 钩子预演 `hook-dryrun.sh` | 本仓 `tools/` | PC 侧（对配置副本跑） | ❌ 只读现网（在副本上跑钩子并 `diff`，退出码 0 无差异 / 1 有差异 / 2 用法或环境错误） |
| 规则生成器 `ai-rules-update.sh` | 本仓 `config/generators/` | 路由器上 | ✅ 写 `yamls/rules.yaml`（写前校验不过就什么都不改） |
| 控制 API 客户端 `mihomo_api.py` | `OpenwrtOpsToolkit` 仓 `mihomo/` | PC 侧 | ❌ 只读 |
| 节点延迟探测 `latency_probe.py` | `OpenwrtOpsToolkit` 仓 `mihomo/` | PC 侧 | ❌ 只读 |
| 规则审计器 `rule_audit.py` | `OpenwrtOpsToolkit` 仓 `mihomo/` | PC 侧 | ❌ 只读 |
| 公开节点筛选 `screen.py` / 多源对比 `evaluate.py` | 本仓 `tools/public-nodes/` | PC 侧（免密 SSH 到路由器） | ⚠️ 会重写路由器 `yamls/proxies.yaml` 的公共节点块并重启核心（写前备份） |
| 规则审计口径与结论 | [RULE-AUDIT.md](RULE-AUDIT.md) | — | — |

> 通用诊断工具**不在本仓**（本仓是参考实现，工具箱仓是公开仓）—— 边界见
> [UPSTREAM.md](UPSTREAM.md) §6。

---

## 2. 准备凭据（跑 PC 侧工具前必做）

mihomo 控制 API 带 `secret`，工具**从环境变量读，源码里没有明文**；
**没设就抛 `RuntimeError` 明确报错退出**，不会拿着空 secret 去请求、再收到一个含义不明的 401。

```bash
# 克隆工具箱仓（公开仓）并进入
git clone https://github.com/MVennn/OpenwrtOpsToolkit.git && cd OpenwrtOpsToolkit

# 从设备上取 secret 并导出（值不落盘、不进仓库）
export MIHOMO_SECRET="$(ssh root@<REPLACE-ROUTER-LAN-IP> 'grep -m1 "^secret=" /etc/ShellCrash/configs/ShellCrash.cfg | cut -d= -f2- | tr -d "\x27\x22"')"
```

| 环境变量 | 作用 | 缺了会怎样 |
|---|---|---|
| `MIHOMO_SECRET` | 控制 API 鉴权 | **抛 `RuntimeError` 报错退出** |
| `MIHOMO_API` | 控制 API 基址，默认 `http://127.0.0.1:9999` | 用默认值 |
| `MIHOMO_HOST` / `MIHOMO_PORT` | 单独指定主机 / 端口（与 `MIHOMO_API` 二选一） | 用默认值 |

值的真源、轮换与脱敏规矩见 [SECRETS.md](SECRETS.md)。

---

## 3. 检查策略组

```bash
# 读 mihomo 控制 API：只读、不切组
python mihomo/mihomo_api.py proxies
# 输出每个策略组的 type / now / 历史延迟条数
```

- 组名不写死：默认查 `GROUP_A` / `GROUP_B` / `GROUP_C` 这类占位符，
  用 `MIHOMO_PROBE_GROUPS='🚀 节点选择,🎯 全球直连'` 换成你自己的组名。
- 其它子命令：`summary`（版本 / 内核参数 / 规则统计）、`rulestats`（规则类型分布）、
  `conns`（当前连接快照）、`dns`（经 mihomo 解析域名）、`delay <URL> [组名...]`、
  `raw <路径>`。`python mihomo/mihomo_api.py --help` 有完整说明。
- 路由器本机也能直接看（**路由器自己的 curl 不走透明代理**）：

  ```bash
  ssh root@<REPLACE-ROUTER-LAN-IP> 'curl -s -H "Authorization: Bearer <REDACTED-MIHOMO-SECRET>" http://127.0.0.1:9999/proxies' | head -c 800
  ```

---

## 4. 跑 AI 接口自检

```bash
# 路由器上：逐段自检（策略组 / 延迟 / 钩子 / nft 表 / 规则位置 / 出口组…）
ssh root@<REPLACE-ROUTER-LAN-IP> 'sh /etc/ShellCrash/ai-api-check.sh'
# 退出码 0 = 全过 / 1 = 有失败项
```

- **订阅更新后必跑这一条** —— 它覆盖本仓最容易悄悄坏掉的十几个点
  （hotupdate 路径被 ShellCrash 更新重置、`rules-mid.sh` 钩子丢失、QUIC 阻断表没加载、
  Google 出口规则被冲掉……）。
- 段数与逐段覆盖范围见 [MAINTENANCE.md](MAINTENANCE.md) §2.2。
- 失败怎么查见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) §1。

---

## 5. 跑规则审计

```bash
# PC 侧，纯离线：config.yaml + proxies.json + 上游 lists/ → 报告
# 输入从路由器取：
scp root@<REPLACE-ROUTER-LAN-IP>:/tmp/ShellCrash/config.yaml ./config.yaml
ssh root@<REPLACE-ROUTER-LAN-IP> 'curl -s http://127.0.0.1:9999/proxies' > proxies.json
# 审计器在 OpenwrtOpsToolkit 仓，列表目录在 ShellcrashRules 仓；两个仓根用占位符显式给出，禁止隐式切 cwd
python <OPS_TOOLKIT_ROOT>/mihomo/rule_audit.py config.yaml proxies.json <RULES_ROOT>/third-party/ACL4SSR/Clash REPORT.md
```

- 审计器在工具箱仓 `mihomo/rule_audit.py`；**不写死策略组名**，用环境变量对上你自己的组：

  | 环境变量 | 对应组 | 默认占位符 |
  |---|---|---|
  | `AUDIT_DIRECT_GROUP` | 直连组 | `DIRECT_GROUP` |
  | `AUDIT_AD_GROUP` | 广告拦截组 | `AD_GROUP` |
  | `AUDIT_AI_GROUPS` | AI 组（逗号分隔） | `AI_GROUP` |
  | `AUDIT_FCM_GROUP` / `AUDIT_TELEGRAM_GROUP` | 推送组 / 电报组 | `FCM_GROUP` / `TELEGRAM_GROUP` |
  | `AUDIT_NETFLIX_GROUP` / `AUDIT_DISNEY_GROUP` | Netflix / Disney+ | `NETFLIX_GROUP` / `DISNEY_GROUP` |
  | `AUDIT_MS_GROUP` / `AUDIT_APPLE_GROUP` | 微软服务 / 苹果服务 | `MS_GROUP` / `APPLE_GROUP` |

- 依赖 PyYAML（`pip install pyyaml`）；审计口径与结论见 [RULE-AUDIT.md](RULE-AUDIT.md)。
- 报告里大量遮蔽冲突怎么判，见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) §7。

---

## 6. 测节点延迟

```bash
# PC 侧，只读：只调 /proxies 与 /proxies/{name}/delay，不切组
python mihomo/latency_probe.py
```

| 环境变量 | 含义 | 默认 |
|---|---|---|
| `MIHOMO_PROBE_GROUPS` | 要看的策略组（逗号分隔） | `GROUP_A,GROUP_B,GROUP_C` |
| `MIHOMO_PROBE_NODES` | 要测的节点（逗号分隔） | `NODE_A,NODE_B` |
| `MIHOMO_PROBE_URLS` | 探测目标 `名字=URL`（逗号分隔） | 三个公开 AI 站点 |

> 脚本**不写死任何组名 / 节点名** —— 默认值是通用占位符，照抄订阅里的名字会一个都对不上。

---

## 7. 筛选公开节点（tools/public-nodes）

PC 侧跑：每天拉取五个公开节点源 → 过滤去重 → 推到路由器用 mihomo 实测 → 只把存活且延迟合格的节点留在 `🆓 公共备用` 组。

**前置**：Python 3.10+ 与 `PyYAML`；免密 SSH 到路由器（默认 `root@10.0.0.1`，用环境变量 `ROUTER_SSH` 覆盖）；设备上已有 `🆓 公共备用` 组（`config/yamls/proxy-groups.yaml`）。

```bash
python tools/public-nodes/screen.py --dry-run   # 只拉取 + 筛选，不碰路由器
python tools/public-nodes/screen.py             # 日常增量：现有存活 + 新节点 + 冷却到期的死节点
python tools/public-nodes/screen.py --full      # 全量扫描（批数随候选数增长，每批一次快重启）
```

| 参数 | 含义 | 默认 |
|---|---|---|
| `--max-new` | 单轮最多测多少条新节点 | 200 |
| `--max-keep` | 最终最多保留多少条存活节点 | 16 |
| `--max-delay` | 延迟超过多少毫秒不保留 | 800 |
| `--max-per-type` / `--max-per-base` | 同一协议 / 同一 `/24`（或根域）最多保留几条 | 8 / 5 |
| `--batch-size` | 每批加载多少条（路由器内存有限；默认 50，每日任务 `run-daily.cmd` 固定 200，2026-12-16 实测单批 128 条无 OOM） | 50 |
| `--settle` | 重启后等健康检查的秒数 | 25 |

多源对比（同一批大小、同一台路由器实测，测完自动恢复现有兜底节点）：

```bash
python tools/public-nodes/evaluate.py --only ermaozi-reachable,ermaozi-all --sample 120
```

| 参数 | 含义 | 默认 |
|---|---|---|
| `--only` | 逗号分隔，只跑指定源（名称见脚本内 `SOURCES`） | 全部源 |
| `--sample` | 每个源测多少条 | 120 |
| `--per-type` / `--per-base` | 每协议 / 每 `/24` 或根域最多进池几条 | 60 / 2 |
| `--batch` / `--settle` | 每批条数 / 重启后等待秒数 | 45 / 25 |

`uri_parse.py` 负责把 Base64 / V2Ray URI 订阅（vless / vmess / trojan / ss / hysteria2）转成 Clash 节点，`evaluate.py` 会自动识别 Clash YAML 或 URI 列表。

**产物**：路由器 `/etc/ShellCrash/yamls/proxies.yaml` 里的 `# >>> PUBLIC-NODES` 标记块（写前备份为 `proxies.yaml.bak-public-screen-<时间戳>`，设备上只留最近 20 份）；PC 侧 `.work/public-nodes/` 下 `state.json`（节点指纹 → 存活/死亡、延迟、失败次数）、`screen.log`、`task.log`，全部在 `.gitignore` 内。

**定时任务**：Windows 任务 `ShellcrashRules-PublicNodes` 每天 04:30 跑一次增量，动作是 `pythonw.exe tools\public-nodes\run-daily-hidden.pyw`，由它转调 `run-daily.cmd`（日志轮转、UTF-8、python 调用只在 `.cmd` 里维护），全程无控制台窗口。

- `run-daily.cmd` 保持纯 ASCII、不用多行 `if`：计划任务用 cmd.exe + 936 代码页跑，UTF-8 中文注释与多行 `if` 都会让脚本在 python 启动前夭折。
- 判据：一轮跑完日志里应有 `本轮存活 X 条；最终保留 Y 条` 且 `Y > 0`；`Y = 0` 时脚本返回 1。
- 数据源清单、写空事故的两层兜底、内核路径预检与回滚，见 [tools/public-nodes/README.md](../tools/public-nodes/README.md)。

---

## 8. 取结构化健康快照

`ai-api-check.sh` 是给人看的逐段断言（退出码只有 0/1），控制台和运维工具要的是机器可读的一份状态。
`health-snapshot.sh` 把同一批事实一次采齐并输出 JSON，**消费方不要再各自 curl / `nft list` / 读 `/proc` 重实现一遍**。

```bash
# 路由器上：JSON 打到 stdout（默认）
ssh root@<REPLACE-ROUTER-LAN-IP> 'sh /etc/ShellCrash/health-snapshot.sh'
# 原子写文件（先写 .tmp.$$ 再 mv，不会留半截 JSON）
ssh root@<REPLACE-ROUTER-LAN-IP> 'sh /etc/ShellCrash/health-snapshot.sh --out /tmp/ShellCrash/health.json'
# 开机早期 / 离线场景：跳过 mihomo 控制 API 探测
ssh root@<REPLACE-ROUTER-LAN-IP> 'sh /etc/ShellCrash/health-snapshot.sh --no-api'
```

| 退出码 | 含义 |
|---|---|
| 0 | 健康 |
| 1 | 有告警（内存偏低 / `/tmp` 满 / nft 表缺失 / 上次自检失败 / API 不可达 / 没有 curl） |
| 2 | 严重：核心没跑、运行配置 `/tmp/ShellCrash/config.yaml` 缺失，或内存可用低于 `MEM_CRIT_KB` |

字段（`"schema": "shellcrash.health/1"`，**只增不改**，新增字段消费方必须容忍缺省）：

| 字段 | 含义 |
|---|---|
| `ts` / `epoch` / `uptime_s` | RFC3339 时间（带 `+08:00` 冒号偏移）/ 秒级时间戳 / 开机秒数 |
| `mem.total_kb` / `avail_kb` / `used_pct` | `/proc/meminfo`；老内核没有 `MemAvailable` 时用 `MemFree+Buffers+Cached` 兜底，都拿不到就报 0 而不是假的 100% |
| `tmp.total_kb` / `used_kb` / `used_pct` | `/tmp` 是 tmpfs，写满会 OOM 杀核心再触发整机重启，必须盯 |
| `core.running` / `pid` / `rss_kb` | `pidof CrashCore` + `/proc/<pid>/status` 的 `VmRSS` |
| `api.enabled` / `reachable` / `version` | 控制 API 探测结果；secret 只从 `MIHOMO_SECRET` 或设备 cfg 读，**绝不回显** |
| `nft.quicguard` / `googleroute` / `googlecn` | 三张独立表各自是否在（ShellCrash 重启只重写 `inet shellcrash`，这三张得自己活下来） |
| `rules.runtime` / `yamls` / `runtime_config` | 运行配置与 `yamls/rules.yaml` 的规则条数、运行配置是否存在 |
| `checks.last_failure` / `ai_check_log_age_s` / `ai_check_lock` / `auto_update_lock` | `logs/LAST_FAILURE` 是否在、自检日志多久前更新、两把单实例锁是否被占 |
| `cron.lifeline_wd` / `lifeline_task` | 两条 cron 生命线（`start_legacy_wd.sh`、`task/task.sh`）是否还在 —— 订阅更新会把它们重置 |
| `status` / `reasons` | `ok` / `warn` / `critical`；`reasons` 只放 ASCII 枚举码，不放句子。全部码：`mem_critical`（低于 `MEM_CRIT_KB`，同时把 `status` 抬到 `critical`）、`mem_low`（低于 `MEM_WARN_KB`）、`tmp_high`、`core_down`、`nft_missing:<表名>`、`api_unreachable`、`no_curl`（没有 curl，`api.reachable` 恒 false，靠这个码区分「连不上」与「没工具」）、`no_runtime_config`、`last_failure_present`、`no_secret` |

阈值可用环境变量覆盖：`MEM_WARN_KB`（默认 40960）、`MEM_CRIT_KB`（默认 20480）、`TMP_WARN_PCT`（默认 80）；
`CRASHDIR` 与 `MIHOMO_API` 的默认值与其它脚本一致，PC 侧调试时用它们指到 fixture 目录。

> 快照里不含主机名、内网 IP、节点名与 secret —— 它会被贴进 issue 和聊天窗口，少一个字段就少一处泄露面。

兄弟仓 `AX3000TOpenwrt` 的 `system/router-health/health-snapshot.sh --json` 已把本脚本 `--no-api` 的输出内嵌成 `shellcrash` 子对象（路径由 `SHELLCRASH_SNAP` 覆盖，来源缺失或输出半截一律写 `null`），那边的面板与脚本不必再单独调一次。

---

## 9. 相关文档

| 要查什么 | 去哪 |
|---|---|
| 订阅更新后的校验顺序与判据 | [MAINTENANCE.md](MAINTENANCE.md) §2 |
| 凭据位置、取值、轮换、脱敏 | [SECRETS.md](SECRETS.md) |
| 规则审计口径与结论 | [RULE-AUDIT.md](RULE-AUDIT.md) |
| 脚本所在的工具箱仓边界 | [UPSTREAM.md](UPSTREAM.md) §6 |
| 自检失败怎么排 | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| 踩坑的根因与根治 | [PITFALLS.md](PITFALLS.md) |
