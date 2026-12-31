# 部署映射

> **一句话**：本仓每个文件「本地路径 → 路由器目标路径 → 谁调我 → 怎么退回去」的正本，外加目录职责与回退清单。

## 目录结构

```bash
ShellcrashRules/
├── README.md               门面
├── CHANGELOG.md            变更记录（追加式，含版本号）
├── NOTICE                  第三方声明
├── LICENSE                 GPL-3.0 许可证全文（整仓，含 ShellCrash 的 GPL-3.0 派生件）
├── config/                 ← 设备侧配置与脚本（ShellCrash 扩展点）
│   ├── yamls/              自定义策略组 / 节点 / 顶层参数
│   ├── generated/          生成物（rules.yaml）—— 勿手改
│   ├── generators/         规则生成器 + 每周自动更新
│   ├── hooks/              生成后处理（CN 中间层 / 组去重重排）
│   ├── starts/             打补丁的上游 starts/ 脚本
│   └── archive/            一次性脚本（不部署）
├── firewall/tables/        三张独立 nft 表（quicguard / googlecn / googleroute）
├── tools/                  节点筛选 / 延迟探测 / 文档自检与密钥守卫
├── third-party/            ← 随仓分发的上游开源代码副本（每个项目带 UPSTREAM.md 来源凭证）
│   ├── ShellCrash/         上游原版 starts/ + 规则模板（GPL-3.0）
│   └── ACL4SSR/            上游原版规则列表 + 模板（CC BY-SA 4.0）
├── docs/                   文档（唯一索引：docs/README.md）
└── assets/                 logo 与社交预览
```

> `config/yamls/proxies.yaml` 是**真实节点凭据文件**，已被 `.gitignore` 排除；
> 仓库里只有模板 `proxies.example.yaml`。

## 部署映射表

> 「谁调我」写的是**设备上**的调用方；本仓文件除特别说明外都**先推到路由器再执行**。

| 本地路径 | 路由器目标路径 | 谁调我 | 回退方式 |
|---|---|---|---|
| `config/yamls/user.yaml` | `/etc/ShellCrash/yamls/user.yaml` | `starts/clash_modify.sh`（merger_yaml） | 删文件 → 回到 ShellCrash 内置 `set.yaml` |
| `config/yamls/proxy-groups.yaml` | `/etc/ShellCrash/yamls/proxy-groups.yaml` | 同上 | 删文件 → 自定义组消失，回到模板组 |
| `config/yamls/proxies.yaml` | `/etc/ShellCrash/yamls/proxies.yaml` | 同上 | 删文件 → 备用入口消失 |
| `config/yamls/proxies.example.yaml` | **模板，不部署** | 人工：照它重建 `proxies.yaml` | 无需回退；uuid 写 `<REPLACE-VMESS-UUID>`，真实 `proxies.yaml` 已被 `.gitignore` 排除 |
| `config/generated/rules.yaml` | `/etc/ShellCrash/yamls/rules.yaml` | `ai-rules-update.sh` **生成**（勿手改） | 重跑生成器；或用备份文件覆盖 |
| `config/generators/ai-rules-update.sh` | `/etc/ShellCrash/ai-rules-update.sh` | cron `30 4 * * 0`（经 auto-update.sh） | 停 cron 行 + 恢复旧 `rules.yaml` |
| `config/generators/auto-update.sh` | `/etc/ShellCrash/auto-update.sh` | cron `30 4 * * 0` | 删 `/etc/crontabs/root` 对应行 |
| `config/hooks/rules-mid.sh` | `/etc/ShellCrash/rules-mid.sh` | `starts/clash_modify.sh`（merger_yaml 之后） | 删文件 → 钩子失效 → 配置里没有 CN 中间层 |
| `config/hooks/rules-cnip.sh` | `/etc/ShellCrash/rules-cnip.sh` | `starts/clash_modify.sh`（rules-mid 之后、reorder-groups 之前） | 删文件 → 内联 CN IP 规则保留（13k，功能可用、内存略高） |
| `config/fakeip/fake_ip_filter` | `/etc/ShellCrash/configs/fake_ip_filter` | `starts/clash_modify.sh`（cat 进 fake-ip 排除清单） | 删文件 → Chrome LNA / Google 下载可能异常 |
| `config/fakeip/fake_ip_filter.list` | `/etc/ShellCrash/configs/fake_ip_filter.list` | 同上 | 同上 |
| `config/hooks/reorder-groups.sh` | `/etc/ShellCrash/reorder-groups.sh` | 同上 | 删文件 → 去重/重排失效（**会退回重复 key 拒载的老坑**） |
| `config/hooks/rules-porn.sh` | `/etc/ShellCrash/rules-porn.sh` | `starts/clash_modify.sh`（merger_yaml 之后） | 删文件 → 不注入 `porn` provider，`RULE-SET,porn` 失效（手写大站名单仍在，小站回落默认出口） |
| `config/hooks/rules-prune.sh` | `/etc/ShellCrash/rules-prune.sh` | `starts/clash_modify.sh`（rootfix-autopool 之后、test_yaml 之前） | 删文件 → 规则不裁剪（功能不受影响，仅规则多 9%）；备份 `<config>.bak-prune-*` 在 `/tmp/ShellCrash` 只留最近 `RPRUNE_KEEP`（默认 3）份 |
| `config/hooks/rootfix-autopool.sh` | `/etc/ShellCrash/rootfix-autopool.sh`（**同时**放 `/etc/ShellCrash/local-patches/`） | `starts/clash_modify.sh`（reorder-groups 之后、rules-prune 之前） | 删文件 → 组探活 url 不回 https、tolerance 不回 200、自动选择池收敛（`APPLIED keep-all` 不再生效） |
| `config/archive/rules-dedup.sh` | **不部署（离线工具）** | 人工：在 PC 上对 scp 下来的 config.yaml 副本跑 | **禁止在路由器上跑** —— O(N²) 扫描会拖垮 CPU/内存（2026-10-22 实测断网） |
| `config/starts/fw_nftables.sh` | `/etc/ShellCrash/starts/fw_nftables.sh` | ShellCrash 启动；`post-sc-update.sh` 恢复 | 从 `/etc/ShellCrash/local-patches/` 恢复；上游副本存为 `starts/*.upstream.*` |
| `config/starts/start_legacy_wd.sh` | `/etc/ShellCrash/starts/start_legacy_wd.sh` | cron 每分钟 | 同上（local-patches 恢复） |
| `config/starts/sub-sync.sh` | `/etc/ShellCrash/starts/sub-sync.sh`（**同时**放 `/etc/ShellCrash/local-patches/sub-sync.sh`） | `starts/clash_modify.sh` 生成配置前调用 | 删文件 → 回到转换器丢节点的老状态；回退用同目录 `.bak-<时间戳>`。写 `proxies.yaml` 用同目录 staging + `sync` + rename（跨文件系统 `mv` 非原子，2026-11-04 因此被硬复位清空过） |
| `guardian/memgate.sh`（**不在本仓**，来自 AX3000TOpenwrt 仓 `guardian/`） | `/etc/ShellCrash/memgate.sh` | `config/starts/start_legacy_wd.sh` 拉起前调用（`$CRASHDIR/memgate.sh check`，内存不足则跳过本轮） | 删文件 → 回到 U13 前行为（无内存闸门）；脚本缺失时 fail-open 并告警一次 |
| `config/starts/clash_modify.sh` | `/etc/ShellCrash/starts/clash_modify.sh` | ShellCrash 启动 / 订阅更新 | 本仓维护（与设备侧哈希一致） |
| `config/starts/clash_config_check.sh` | `/etc/ShellCrash/starts/clash_config_check.sh`（**同时**放 `/etc/ShellCrash/local-patches/`） | `starts/core_config.sh` 的 `get_core_config`（source 后调 `check_config`） | 从 `local-patches/` 或同目录 `*.upstream.*` 恢复；删文件 → 不再校验下载完整性（2026-12-31 截断事故会复现） |
| `config/post-sc-update.sh` | `/etc/ShellCrash/post-sc-update.sh` | 人工（ShellCrash 官方脚本更新后） | 删 `local-patches/` 即不再恢复 |
| `config/ai-api-check.sh` | `/etc/ShellCrash/ai-api-check.sh` | 人工（订阅更新后必跑）+ `daily-ai-check.sh`（每日 05:05） | 只读为主；少数段带自动修复，删掉即不修 |
| `config/daily-ai-check.sh` | `/etc/ShellCrash/daily-ai-check.sh` | cron `5 5 * * *` | 删 crontab 对应行；日志在 `/etc/ShellCrash/logs/`，保留最近 14 份 |
| `config/health-snapshot.sh` | `/etc/ShellCrash/health-snapshot.sh` | 人工 / 控制台与运维工具按需调用（只读，JSON 打到 stdout） | 删文件即可：只 `nft list` + 读 `/proc`，不改配置、不写设备状态 |
| `config/archive/geo-test.sh` | **不部署** | 无（一次性诊断，已归档） | 归档件，保留备查 |
| `firewall/tables/quicguard.nft` | `/etc/quicguard.nft` | `rc.local`（`AX3000TOpenwrt` 仓）+ 守护进程补载；**设备上的文件由 `quicguard-sync.sh` 生成**（含 CN 镜像集合） | `nft delete table inet quicguard`，或 `nft -f` 任意 `/etc/quicguard.nft.bak.*` |
| `firewall/quicguard-sync.sh` | `/etc/quicguard-sync.sh` | 人工投放；按 ShellCrash 的 `cn_ip` / `cn_ip6` 重写 `/etc/quicguard.nft`（订阅更新 / ShellCrash 重启后要重跑） | 删文件 + 恢复旧 `/etc/quicguard.nft` |
| `firewall/tables/googlecn.nft` | `/etc/googlecn.nft` | 同上 | `nft delete table inet googlecn` |
| `firewall/tables/googleroute.nft` | `/etc/googleroute.nft` | 同上（**等 1053 端口就绪后**才加载） | `nft delete table inet googleroute` |
| `tools/latency/archive/**` | **不部署** | 无（早期探测残留，已归档） | 归档件，保留备查 |
| `tools/public-nodes/screen.py` + `run-daily.cmd` | **不部署（PC 侧）** | 手动或 Windows 计划任务 `ShellcrashRules-PublicNodes`（每天 04:30，`/IT` 交互式登录会话；`StartWhenAvailable=True` 开机/唤醒后补跑） | 删计划任务 + 删文件；节点回滚用路由器上的 `proxies.yaml.bak-public-screen-*` |
| `tools/public-nodes/evaluate.py` + `uri_parse.py` | **不部署（PC 侧）** | 手动：对比多个公开节点源（Clash YAML / V2Ray URI） | 删文件即可 |

## 部署后必须加执行位

仓内 `.sh` 的 git mode 全是 `100644`（没有执行位），设备侧却是 `[ -x ]` 判断后才执行：
`starts/clash_modify.sh` 的 `run_hook` 对没有执行位的脚本直接返回（2026-11-25 起会打一行
`警告：钩子 xxx.sh 存在但没有执行位，已跳过`，更早的版本完全静默）。
**照映射表拷完必须补 `chmod +x`**，否则配置生成期的钩子全部不生效，而 `test_yaml` 照样通过。

需要执行位的路由器侧文件：

```bash
cd /etc/ShellCrash
chmod +x \
  starts/clash_modify.sh starts/sub-sync.sh starts/fw_nftables.sh starts/start_legacy_wd.sh \
  starts/clash_config_check.sh rules-mid.sh rules-cnip.sh rules-porn.sh reorder-groups.sh \
  rules-prune.sh rootfix-autopool.sh \
  ai-rules-update.sh auto-update.sh post-sc-update.sh \
  ai-api-check.sh daily-ai-check.sh health-snapshot.sh
chmod +x /etc/quicguard-sync.sh
# memgate.sh 来自 AX3000TOpenwrt 仓（见上表），同样要 +x
chmod +x /etc/ShellCrash/memgate.sh
```

图省事也可以一次补齐整个目录（ShellCrash 自带的 `libs/*.sh` 是 source 用的，加执行位无害）：

```bash
find /etc/ShellCrash -maxdepth 2 -name '*.sh' -exec chmod +x {} \;
```

自查（输出为空 = 全部就位）：

```bash
find /etc/ShellCrash -maxdepth 2 -name '*.sh' ! -perm -0100
```

`tools/` 与 `config/archive/` 下的脚本是 PC 侧 / 归档件，不部署，不需要这一步。

**告警去哪看**：`run_hook` 的告警走 `logger`，真机上落 syslog，**不会出现在 stdout/stderr**。
盯控制台看不到任何东西，部署后要这样确认：

```bash
logread | grep 钩子
```

输出里应有 `警告：钩子 xxx.sh 存在但没有执行位` 或 `退出码 N，配置可能不完整`。
2026-11-25 之前这个分支是静默 `return 0`，所以旧版本漏加执行位时连 syslog 都没有痕迹。

> **通用工具不在本仓**：规则审计、mihomo 控制面诊断、站点可达性专项
> （`mihomo/` 与 `cdn/` 两个目录）都在 **`OpenwrtOpsToolkit` 仓**（公开）——
> 本仓只留**分流配置与文档**。

## 待补

当前无待补。2026-12-31 已做一次全量哈希 diff 并按结论同步：设备侧 `starts/clash_modify.sh`
（补回 `rootfix-autopool.sh` 调用）、`fake_ip_filter`（注释行）、`local-patches/fw_nftables.sh`
（旧版缺空名单判断）与 `local-patches/clash_modify.sh`（旧版缺 rules-prune 调用）已对齐；
规则快照 `config/generated/rules.yaml` 更新为设备 12-27 版本（`check-rules.py` 11 项全过）；
`rootfix-autopool.sh` 与 `clash_config_check.sh` 补入本仓。
2026-10-22 曾同步设备侧 `rules-cnip.sh` 与 `fake_ip_filter`；
`config/starts/clash_modify.sh` / `fw_nftables.sh` / `start_legacy_wd.sh` 的哈希均与设备侧一致。
