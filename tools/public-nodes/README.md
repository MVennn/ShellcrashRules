# 公开节点筛选器（PC 侧）

> **一句话**：每天自动拉取五个公开节点源，在本地过滤后推到路由器用 mihomo 实测，
> 只把存活且低延迟的节点留在 `🆓 公共备用` 组里。

## 为什么在 PC 上跑

路由器是 OpenWrt + BusyBox，没有 Python/PyYAML；而筛选需要解析 7000+ 条节点、
做协议/网段去重、分批调用 mihomo API。把这些放在 PC 上跑，路由器只负责
「加载候选 → 健康检查 → 回报结果」，不增加常驻依赖。

## 数据源

| 源 | 规模 | 说明 |
|---|---|---|
| `chengaopan/AutoMergePublicNodes` | ~410 条 | NoMoreWalls fork，存活率最高 |
| `ermaozi/get_subscribe` | ~520 条 | Clash YAML |
| `peasoft/NoMoreWalls` | ~430 条 | 上游主仓，更新更及时（2026-10-23 新增） |
| `Au1rxx/free-vpn-subscriptions` | ~1500 条 | Clash YAML，协议全（2026-10-23 新增） |
| `zhuhaiuk/free-nodes` | ~30 条 | 每日更新，补新鲜节点（2026-10-23 新增） |

五个源**按源轮转**合并后再进多样性池，避免第一个源把协议配额吃满。
任一源拉取失败只跳过它，不影响整轮。

> 2026-11-03：`Epodonios/v2ray-configs` 整仓 404（删库），已从源列表移除 ——
> 之前它一个源就占候选池一半以上；移除后单轮候选仍有 2900+ 条、多样性池 700+，
> 覆盖 200 条/天的增量足够。

## 前置条件

- PC：Python 3.10+，已安装 `PyYAML`（`python -c "import yaml"` 通过）。
- PC 能免密 SSH 到路由器：`ssh -o BatchMode=yes root@10.0.0.1 echo ok`。
  （默认 `root@10.0.0.1`，可用环境变量 `ROUTER_SSH` 覆盖。）
- 路由器上已有 `🆓 公共备用` 组（`config/yamls/proxy-groups.yaml`）。

## 用法

```bash
# 只看会测哪些节点，不碰路由器
python tools/public-nodes/screen.py --dry-run

# 首次全量：把「未测过 + 现有存活」都扫一遍（约 3-5 分钟，会重启 3-4 次）
# 注意：已判 dead 且还在 3 天冷却期内的节点仍会跳过。
python tools/public-nodes/screen.py --full

# 日常增量：只测现有存活 + 新节点 + 冷却到期的死节点
python tools/public-nodes/screen.py

# 调参
python tools/public-nodes/screen.py --max-new 200 --max-keep 16 --batch-size 45 --settle 25
```

- `--batch-size`：每批加载多少条。路由器内存有限，默认 50；每日任务 `run-daily.cmd` 固定 `--max-new 200 --batch-size 200`。2026-12-16 实测单批 128 条与满批 200 条（5/200 存活、84 秒、无 OOM）均通过；预检的 `CrashCore -t` 子进程固定占约 44MB（与配置或批大小无关），与生产核并存时 MemAvailable 可短时跌到 6–7MB（1–2 秒，未 OOM）。手工跑时别轻易超过 60。
- `--settle`：重启后等健康检查的秒数，默认 25。
- `--max-new`：单轮最多测多少条新节点，默认 200。
- `--max-keep`：最终最多保留多少条存活节点，默认 16。
- `--max-delay`：延迟超过多少毫秒不保留，**默认 800**；高延迟节点宁缺毋滥。
- `--max-per-type` / `--max-per-base`：同一协议 / 同一 `/24`（或根域）最多保留几条，
  默认 8 / 5，用来防止单一服务商刷屏。

运行期间会自动暂停路由器上的 `guardian.sh`、`start_legacy_wd.sh` 与 `bulk-guard.sh`，
结束后恢复 —— 前两者和 `start.sh restart` 并发时会写出带重复键的坏配置，导致整轮作废；
`bulk-guard` 会在测试批次之间按临时节点编号钉点。每批重启后还会清空
`/tmp/ShellCrash/.bulk_guard_speed` 与 `.bulk_guard_tried`，因为正式节点的编号
每轮都会重排，旧测速缓存不能跨轮复用。

重启默认走**预检配置直启**：`screen.py` 把预检通过的完整运行时配置上传为
`/tmp/public-nodes-fast-runtime.yaml`，临时替换 `/etc/ShellCrash/yamls/config.yaml` 后
用 `disoverride=1 sh /etc/ShellCrash/start.sh restart` 启动（`bfstart.sh` 在
`disoverride=1` 时直接链接预置配置，省掉约 20 秒的 yaml 重建与 hooks）；mihomo API
就绪后立即把 `/tmp/ShellCrash/config.yaml` 换成内容相同的真实文件并还原
`yamls/config.yaml`。快速路径异常或 60 秒未就绪会自动回退原完整 `start.sh restart`，脚本对 HUP/INT/TERM 也走 exit → EXIT trap 还原。
2026-12-16 实测单次重启的代理空窗从约 28–30 秒降到约 7–9 秒；同时实测了 3 秒超时副本（exit 6、api timeout、yaml 还原）与强杀 SSH 1.5 秒（yaml 恢复、runtime 归一、core/API/nft 正常）。

## 写入安全（2026-11-04）

路由器上 `/tmp` 是 tmpfs、`/etc` 是 UBIFS overlay，**跨文件系统 `mv` 不是原子操作**
（复制 + 删除）。原来把临时文件写 `/tmp` 再 `mv` 过去，11-04 写入一分钟内路由器
硬复位，`proxies.yaml` 直接变成 0 字节，公共池空了、Telegram 走直连断线一整天。

现在两层兜底：

1. **原子写**：staging 文件放在 `yamls/` 同目录（`.public-nodes.<pid>.tmp`），
   `sync` 后再 rename —— 断电只会看到旧文件或新文件，不会看到空文件；
2. **收尾自检**：每轮结束检查 `proxies.yaml` 是否至少 1 条公共节点。若设备中途
   重启导致 SSH 断线，先等它回来（最多 600s），仍为空就从最近一份
   `proxies.yaml.bak-public-screen-*` 恢复并重启核心。日志里能看到 `收尾自检：…`
   的结论；真到「找不到备份」那一步会打 `ERROR`，需要人工处理。

想强制重测所有 dead 节点（忽略冷却），删掉状态文件再跑：

```bash
rm -f .work/public-nodes/state.json
python tools/public-nodes/screen.py --full
```

## 对比多个源

`evaluate.py` 用同一批大小、同一台路由器实测多个源，测完自动恢复现有兜底节点：

```bash
python tools/public-nodes/evaluate.py --only ermaozi-reachable,ermaozi-all --sample 120
python tools/public-nodes/evaluate.py --only pawdroid,ripaojiedian --sample 120
```

`uri_parse.py` 负责把 Base64/V2Ray URI 订阅（vless/vmess/trojan/ss/hysteria2）
转成 Clash 节点；`evaluate.py` 会自动识别 Clash YAML 或 URI 列表。

2026-10-21 的对比结果（当前网络）：

| 源 | 原始/合格 | 样本 | 存活 | 存活率 | 延迟（min/median/max） |
|---|---|---|---|---|---|
| NoMoreWalls（当前） | 442 / 319 | 110（全量） | 5 | **4.5%** | 298 / 452 / 528 ms |
| ermaozi reachable | 444 / 310 | 120 | 3 | 2.5% | 228 / 443 / 3476 ms |
| Epodonios | 6961 / 6952 | 120 | 3 | 2.5% | 423 / 447 / 491 ms |
| Pawdroid | 20 / 19 | 9 | 2 | 22%（样本太小） | 421 / 959 / 1498 ms |
| ripaojiedian | 14 / 14 | 4 | 0 | 0% | — |

结论：没有明显更优的源。NoMoreWalls 的存活率最高；Epodonios 池子大但存活率同水平
（该仓 2026-11-03 已删库，此表仅作历史记录）；ripaojiedian 已过期（最后更新 2026-09-30）。

2026-10-23 六源实跑（当前网络）：

- 9804 原始 → 9479 合格 → 1271 多样性池；本轮实测 259 条（6 条现有 + 253 条新）；
- 13 条存活，最终保留 10 条（延迟 211–584ms）；
- 逐节点 OVH 2MB 实测：`公共-08` 889 KB/s 最快；`05` 582、`10` 580、`07` 488、
  `09` 418、`04` 386、`06` 180、`01` 85 KB/s；`02/03` TLS EOF / HTTP 503；
- 公共池钉到 `公共-08` 后，`proof.ovh.net` 4MB 实测 1.9–2.2 MB/s。

## 它做了什么

1. 从五个源拉取（每个源多镜像兜底），按源轮转合并；
2. 过滤：只留 `vless/vmess/trojan/ss/hysteria2`，去掉诱饵、私网地址、
   占位 UUID、含 `#` 的字段（会被 `clash_modify.sh` 的 sed 截断）；
3. 去重 + 按协议/根域限流，按协议轮转排序；
4. 分批写入路由器 `/etc/ShellCrash/yamls/proxies.yaml` 的
   `# >>> PUBLIC-NODES` 标记块，`start.sh restart` 后用 mihomo API 读存活/延迟；
5. 把每轮结果写进 `.work/public-nodes/state.json`：
   - `alive` 下轮继续复测；
   - `dead` 冷却 3 天，期间不再测；
   - 45 天没在源里出现的条目自动清理；
6. 最终只保留存活节点；如果全部失效，保留旧配置不动。

日常增量如果只剩「复测现有节点」，会直接调 mihomo 的组延迟 API，
**不重载配置、不重启**；只有发现失效节点时才重写并重启。

## 状态与日志

- `.work/public-nodes/state.json`：节点指纹 → 存活/死亡、延迟、失败次数。
- `.work/public-nodes/screen.log`：每次运行的结构化日志。
- `.work/public-nodes/task.log`：计划任务的 stdout/stderr。

这两个目录都在 `.gitignore` 里（`/.work/`），不会入库。

## 失灵排查

**现象**：`screen.log` 里每批都是

```
批次 N 预检失败，二分定位坏节点：ash: /tmp/ShellCrash/CrashCore: not found
批次 N 剔除 50 条无法加载的节点（记 dead，3 天内不再测）
本轮存活 0 条；最终保留 0 条
```

**含义**：不是候选节点坏了，是路由器上的内核文件没了。ShellCrash 的内核装在
`/etc/ShellCrash/CrashCore.{upx,raw}`，启动时软链到 `/tmp/ShellCrash/CrashCore`
（tmpfs，省 RAM）；`start.sh stop` 会删掉这条软链，而内核进程已从 memfd 运行，
业务看不出异常 —— 但所有依赖该路径的 `CrashCore -t` 预检都会失败。

**现在不会再误伤**：`prevalidate()` 动态解析内核路径，`/tmp` 软链缺失时用
`$CRASHDIR/CrashCore.*` 就地补回；真找不到就**中止本轮**（`exit 2`）且不写
`state.json`，不会再出现「内核没了 → 整批节点记 dead」。

手工确认 / 修复：

```bash
ssh root@10.0.0.1 'ls -l /tmp/ShellCrash/CrashCore'
ssh root@10.0.0.1 'ln -sf /etc/ShellCrash/CrashCore.upx /tmp/ShellCrash/CrashCore'
```

**判据**：一轮跑完应该看到 `本轮存活 X 条；最终保留 Y 条` 且 `Y > 0`。
如果 `Y=0`，脚本现在返回 `1`，计划任务的 `LastTaskResult` 不再是 0。

## 定时任务（Windows）

已注册 `ShellcrashRules-PublicNodes`：每天 04:30 跑一次增量（2026-12-15 起从 11:00 改到 04:30，避开白天手机使用时段；此前 2026-11-06–12-14 为 11:00，原 05:10，见 `docs/release-notes/0.6.0.md`）。每日任务带 `--max-new 200 --batch-size 200`，单批测试 + 终写共 2 次重启（2026-12-16 起）。计划任务入口已于 2026-12-16 用 Start-ScheduledTask 实跑一次（LastTaskResult 0、88 秒、两次快速重启、收尾自检通过）。
任务动作是 `pythonw.exe "tools\public-nodes\run-daily-hidden.pyw"`（工作目录为仓库根）——
`run-daily-hidden.pyw` 用 `CREATE_NO_WINDOW` 转调 `run-daily.cmd`，不会弹出控制台窗口；
**任务本体仍是 `run-daily.cmd`**（日志轮转 / UTF-8 / python 调用只在它里面维护）。

```cmd
schtasks /Query /TN "ShellcrashRules-PublicNodes" /V /FO LIST
schtasks /Run /TN "ShellcrashRules-PublicNodes"     :: 手动触发
```

「全自动」的四个关键设置（用 PowerShell 配的，不是默认值）：

- `StartWhenAvailable = True` —— 04:30 时机器关机/休眠，下次开机或唤醒后补跑；
- `DisallowStartIfOnBatteries = False` —— 电池供电也跑；
- `RestartCount = 2 / RestartInterval = 10min` —— 失败自动重试两次；
- `ExecutionTimeLimit = 1h` —— 卡死会被终止，不会挡住第二天的运行。

重建任务：

```cmd
cd /d <仓库根>
schtasks /Create /TN "ShellcrashRules-PublicNodes" ^
  /TR "\"<pythonw.exe 的绝对路径>\" \"%CD%\tools\public-nodes\run-daily-hidden.pyw\"" ^
  /SC DAILY /ST 04:30 /IT /F
```

> 直接用 `run-daily.cmd` 也能跑，但会闪一个控制台窗口；用 `pythonw.exe` 包一层才是
> 无窗口的当前配置。`pythonw.exe` 的路径按本机 Python 安装位置填（`where pythonw` 可查）。

然后用 PowerShell 补上上面四项设置：

```powershell
$t = Get-ScheduledTask -TaskName 'ShellcrashRules-PublicNodes'
$t.Settings.StartWhenAvailable = $true
$t.Settings.DisallowStartIfOnBatteries = $false
$t.Settings.StopIfGoingOnBatteries = $false
$t.Settings.ExecutionTimeLimit = 'PT1H'
$t.Settings.RestartCount = 2
$t.Settings.RestartInterval = 'PT10M'
Set-ScheduledTask -TaskName 'ShellcrashRules-PublicNodes' -Settings $t.Settings
```

删除：

```cmd
schtasks /Delete /TN "ShellcrashRules-PublicNodes" /F
```

> 计划任务以 `/IT` 注册，仅在交互式登录会话中运行；04:30 时若机器关机/休眠，`StartWhenAvailable = True` 会在下次开机/唤醒后补跑（与上文设置一致）。
> 手动补跑可执行 `run-daily.cmd`、`schtasks /Run /TN "ShellcrashRules-PublicNodes"` 或 `python tools/public-nodes/screen.py`。
> 不要并发跑两个实例（会同时改路由器的 `proxies.yaml`）。

## 回滚

每次要写路由器前会备份，并在路由器上只保留最近 20 份（flash 有限）：

```
/etc/ShellCrash/yamls/proxies.yaml.bak-public-screen-<时间戳>
```

回滚：

```bash
ssh root@10.0.0.1 '
  cp /etc/ShellCrash/yamls/proxies.yaml.bak-public-screen-<时间戳> \
     /etc/ShellCrash/yamls/proxies.yaml
  sh /etc/ShellCrash/start.sh restart
'
```

## 安全边界

- 公开节点由陌生人运营，可能记录/篡改流量；**只用于 `📺 大流量`（无登录态的大文件/媒体）
  与机场全挂时的网页兜底**，禁止 AI / 网银 / 邮箱 / 账号登录。
- `🆓 公共备用` 挂在 `🚀 节点选择` 末尾；`🛟 主备自动` 默认走 `♻️ 自动选择`，
  机场全挂时才落到公共池。`📺 大流量` 默认钉公共池，`bulk-guard` 按真实吞吐切回机场。
- `🤖 AI接口` / `🤖 AI网页` / `🤖 干净出口` 的 `exclude-filter` 已包含 `公共`，
  自动组不会把公开节点选走。改这些组时别把 `公共` 删掉。
