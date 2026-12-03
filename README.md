# 签发交回演练后台

一个**零三方依赖**的本地演练程序，用来回答一个问题：

> 备用站恢复了旧站昨晚的业务镜像后，旧站手里的签发能力，到底什么时候才算交回？

答案不是“镜像恢复完成”，也不是“换代命令已发出/已送达”，而是按柜满足以下两个条件之一：

1. 拿到该接收柜出具的、**持久的旧代停用回执**；或
2. 已发给该柜的旧租约，按可信班次明确到期，由代次围栏把该柜划给新代。

本程序只使用档案代号、站点代号、签发代次和虚构接收柜；不连接真实集群、真实柜子或真实档案系统。

## 启动

需要 Python 3.11+（只用标准库）。

```bash
./drill demo                 # 进程内跑全部走查、两种岔站回放和断言
./drill smoke                # 起真实 HTTP 服务，用少量调用完成切站/领单/签发/重启复查（9 项断言）
./drill paper run            # 晚班纸样检测完整剧本（资源匹配/标准夹槽/入格联/待补位，51 项断言）
python3 -m unittest discover -s tests -v

./drill serve --db handback-drill.db --port 8787
# 后台界面： http://127.0.0.1:8787/ui （底部含“晚班纸样检测·仓台看板”）
# 纸样仓台： ./drill paper board --db handback-drill.db
```

也可以直接看两种回放：

```bash
./drill replay reconnect     # 乙柜中途回联（严格按“班初唯一窗口，错过等下班”）
./drill replay offline       # 乙柜一直离线
./drill replay old-plan      # 另一边界：旧站先办完双柜，下一班整体接回
./drill replay empty         # 两个空柜的完整规则走查
./drill replay reconnect --late-ack
                             # 反事实：若班初命令确已送达、只是回执迟到，
                             # 乙在第二拍回联时可补同一命令的持久回执并办结联签
```

## 核心规则

对每个柜、每个拍点 `t`，后台推导唯一可签站：

| 条件 | 可签站/代次 | 依据 |
|---|---|---|
| 有该柜旧代停用的持久回执 | 新站 / G2 | `durable_deactivation_receipt` |
| 无回执，且 `t <= 3`（旧租约有效期内） | 旧站 / G1 | `valid_old_lease` 或 `...command_without_receipt...` |
| 无回执，但 `t > 3` | 新站 / G2 | `trusted_lease_expiry` |

因此：

- 恢复镜像中写着“我是签发站”，只记录为 `restored_image`，**不参与授权推导**。
- 换代命令仅 `QUEUED` / `DELIVERED` 而没有停用回执，且旧租约仍有效时，新站开柜会得到 `409 station_not_authorized`。
- 一个柜的回执只解决一个柜。
- 单柜凭条：授权、线路正常、柜回条齐全后办结。
- 两柜联签：同一张凭条必须固定一个签发站；两个柜分别在其当刻有效代次接受后才办结。资格完全分裂且未指定未来签发站时，直接返回 `split_authority`；若明确指定未来负责的同一站（例如尽早切柜后的新站），可以先取得当前已归一柜的半张回条，另一柜留下持久待办，之后只补另一张半条。
- 若只拿到一个柜的回条，凭条为 `partial`，已拿到的半张回条和缺柜待办持久化；重试只补缺失柜，不重签已有半张。
- 已办结凭条有唯一 `order_id` / `voucher_id`；重复请求幂等返回原凭条，`resigned=false`，acceptance 数量不增加。
- `POST /api/image/snapshot` 可保存站业务镜像；`POST /api/image/restore` 带 `snapshot_id` 或 `rewind_station_projection=true` 会真正回滚 `orders/vouchers/acceptances/todos`，但保留模拟柜状态和柜侧持久回执。重提同一单号时，后台从柜侧账本恢复旧凭条，而不是第二次签发。只传 `{}` 时仅设置“我是签发站”的陈旧自我声明。
- SQLite 文件提交即持久事实。`POST /api/admin/restart` 会关闭并重开连接；真实 Ctrl-C 后重新 `./drill serve --db handback-drill.db` 也会复查到同样状态。

## 少量 HTTP 请求的走查

服务启动后，另开终端：

```bash
B=http://127.0.0.1:8787

# 1. 从两个空柜开始
curl -s -X POST $B/api/reset \
  -H 'Content-Type: application/json' \
  -d '{"scenario":"empty"}'

# 2. 只送达甲柜换代令，不拿停用回执
curl -s -X POST $B/api/switch/A/deliver
curl -s "$B/api/authority" | python3 -m json.tool
#    authority.A.station == "old-station"
#    basis == "old_lease_valid_command_without_receipt"

# 3. 建甲柜单；此时新站签发会被拒绝
curl -s -X POST $B/api/orders -H 'Content-Type: application/json' \
  -d '{"id":"O-A","cabinets":["A"],"delivery_site":"new-site","deadline_tick":1}'
curl -s -X POST $B/api/orders/O-A/issue \
  -H 'Content-Type: application/json' -d '{"station":"new-station"}'

# 4. 甲柜持久停用旧代，然后领单、签发
curl -s -X POST $B/api/switch/A/ack
curl -s -X POST $B/api/orders/O-A/claim \
  -H 'Content-Type: application/json' -d '{"station":"new-station"}'
curl -s -X POST $B/api/orders/O-A/issue -H 'Content-Type: application/json' -d '{}'

# 5. 重启复查并再次签发：只返回原凭条，不重签
curl -s -X POST $B/api/admin/restart -d '{}'
curl -s -X POST $B/api/orders/O-A/issue -H 'Content-Type: application/json' -d '{}'
```

要模拟“客户又要求乙柜共同接收”，不要改已办结的 `O-A`（已签收凭条不能重签/改单）；另建一张草稿并追加乙柜：

```bash
curl -s -X POST $B/api/orders -H 'Content-Type: application/json' \
  -d '{"id":"O-DRAFT","cabinets":["A"],"deadline_tick":3}'
curl -s -X PATCH $B/api/orders/O-DRAFT \
  -H 'Content-Type: application/json' \
  -d '{"cabinets":["A","B"]}'

# 不指定站：资格分裂，返回 split_authority
curl -s -X POST $B/api/orders/O-DRAFT/issue \
  -H 'Content-Type: application/json' -d '{}'

# 指定这张联签未来由新站负责：先取甲的半张，乙留下待办
curl -s -X POST $B/api/orders/O-DRAFT/issue \
  -H 'Content-Type: application/json' -d '{"station":"new-station"}'
```

若甲已切新代、乙仍在旧租约，不指定站会得到 `split_authority`；指定同一未来站后可保留甲半张和 `waiting_for_generation_boundary` 待办。若两柜资格已归同一新站但乙线路不通，待办会更新为 `missing_cabinet_acceptance`。

## 岔站剧本与切换边界

剧本内置两单：

- `O-NEW-A`：新址甲柜单，限定新址交付，客人只等到第 1 拍末。
- `O-JOINT-AB`：甲乙两柜联签，第 2 拍材料才齐，第 3 拍（班末）到期。

时间轴：

- 第 0 拍：班初唯一换代窗口。甲可达并取得持久停用回执；乙失联。
- 第 1 拍：新站凭甲柜回执立即签发 `O-NEW-A`。
- 第 2 拍：联签材料齐，但甲=新站/G2、乙=旧站/G1，当前不能办结。指定新站为这张联签的固定签发站后，甲可先给半张回条，乙生成“等待代次边界”的待办。
- 第 3 拍：旧租约有效期最后一拍；分裂仍在，重试不会重签甲的半张，也不能让旧站把同一张凭条换站。
- 第 4 拍：下一班开始，且 `t > lease_through=3`；即使没有乙回执，可信租约围栏也把乙判给新站。

两种回放的差异：

### 乙中途回联（严格窗口）

乙在第 2 拍恢复新址线路，但题面说明本班只有班初一次换代联络。后台因此在非窗口拍点拒绝“新送达”换代命令（`switch_window_closed`，下一窗口为第 4 拍）；班初已送达的同一命令，其持久回执仍可迟到确认。第 2、3 拍仍然：

- 新站可签所有“仅甲柜/新址”单，并持有联签的甲半张；
- 旧站可经馆内线签所有“仅乙柜”单；
- 这张联签未齐：乙仍只接受旧站 G1。

到第 4 拍下一班窗口，乙在线，可送达并取得持久停用回执；重试同一张联签时只新增乙回条，甲半张不重签，随后办结。

如果对“中途回联”的解释是：**班初换代命令确已送达乙，只是持久回执当时未回来**，可运行 `./drill replay reconnect --late-ack`。这时第 2 拍可补同一命令的持久回执，材料也恰好齐，联签能在第 2 拍后由新站办结。这正是“已送达但无回执”和“持久回执到手”两种状态的区别。

### 乙一直离线

第 2 拍新站可先取得甲半张；第 4 拍租约到期后，资格推导上乙已归新站，但乙线路仍不通，重试不会新增回条。于是：

- 凭条状态持续为 `partial`；
- 甲的半张回条持久保留；
- 待办从“等待代次边界”更新为“代次已到但线路不可达”；
- 重启后待办仍在；以后乙恢复时，同一站重试只补乙的回条并办结。

### 另一种边界：旧站先办完双柜

如果新址客人明确同意多等一班（`flexible_next_shift=true`），调度器会选择 `old-dual-then-takeback`：

- 班初不切断甲；
- 第 2 拍旧站经馆内线取得甲乙两柜回条，办结联签；
- 第 4 拍下一班再对两柜做持久换代，新站交付延班的甲柜单；
- 旧联签重复请求只幂等返回，不能靠恢复镜像重签。

若客人坚持只等第 1 拍末，则该方案会违反新址单等待期限；调度器默认选择 `early-per-cabinet`，先保 hard deadline 的新址单，并让联签等待资格归一。

## 晚班纸样检测演练（仪器随柜 / 标准夹槽 / 入格联）

在旧演练台的甲、乙柜**有效代次**与**具名实收回条**之上，新增了一层“档案保护室登记 → 资源站事实匹配 → 纸样室检件入格”的作业台（`handback_drill/paper.py`、`handback_drill/paper_scenario.py`，表名 `pd_*`，与旧台同一个 SQLite 库）。

**回答题面问题：晚班不能直接沿用早班刻度。** 晚班（旧台第 4 拍起，与租约围栏的“下一班”边界一致）检件时，若匹配到的湿度计只有早班校准（有效期到第 3 拍），检件入口一律记 `under_inspected`（**欠检**）并留下 `missing_applicable_calibration` 待办，不发安全入格联；必须当拍重新标定，或用同地已验参考标片 + 当前同拍观测重建带明写上界的区间。

### 一条命令跑完题面剧本

```bash
./drill paper run --db handback-drill.db      # 51 项断言；重开库复查持久化
# 产物：
#   handback-drill.db              旧台表 + pd_* 纸样台账（提交即事实）
#   paper-drill-report.md          逐拍中文审计报告（谁占槽/谁真入格/每张单去向）
#   paper-drill-result.json        完整结构化结果（frames/checks/board）
./drill paper board --beat 4                  # 仓台查询：第4拍占槽与入格
./drill paper board --json                    # 全量仓台看板 JSON
./drill paper inspect --payload '{"strip_id":"P-NEW-01","beat":7,"observation":9.1,...}'
```

`./drill serve` 的 HTTP 服务与 `/ui` 也内置同一套入口（页面底部“晚班纸样检测 · 仓台看板”可一键跑剧本、查看板）：

```text
GET  /api/paper/board?beat=4          仓台看板（by_beat：占槽/签入/单据去向/待办）
GET  /api/paper/state                 仪器、回条、试纸、格位、预约、匹配、单据全量
POST /api/paper/scenario/run          在当前库上重跑题面剧本并返回断言
POST /api/paper/instruments           档案保护室登记湿度计/标片（先前校准、允用地点、放置条件）
POST /api/paper/receipts              具名实收回条（cabinet/delivered_tick/accepted/items[仪器号]）
POST /api/paper/strips                纸样室登记试纸（allowed_error 允许读数误差）
POST /api/paper/cells                 登记常温格(normal)/干燥格(dry)
POST /api/paper/cells/{id}/status     改格位 free/in_use/disabled
POST /api/paper/bookings              预约标准夹
POST /api/paper/bookings/{id}/postpone
POST /api/paper/slots/reserve         唯一校准槽按拍占用（冲突返回 slot_booking_conflict）
POST /api/paper/calibrate             Route A：标准夹重新标定实收湿度计（占槽一拍）
POST /api/paper/matches/resolve       资源站匹配（claimed 配对不成立 -> mismatch_restored/reject）
POST /api/paper/inspect               ★ 本地检件入口：任意新批次用同一入口登记读数并给去向
```

### 资源匹配规则（资源站）

表（meter）与标片（slice）只有在**同一张被实际接受的柜回条**上、按回条仪器号共同具名，且回条柜在送达时刻/当拍的有效代次可由旧台 `authority_snapshot` 推出时，才确认为“到了同一个检查台 BENCH-01”。

- 一张表在多张回条出现（如 `YQ-M-007` 先在甲柜 `RCP-A-01` 第 1 拍、后在乙柜 `RCP-B-04` 第 4 拍同号具名）即识别为**已转柜的表**，取其最新实际回条的同条标片为当拍配对。
- 申报/缓存的旧配对若没有同条回条支撑（如题面突变：标片 `BP-S-022` 的回执 `RCP-B-05` 实际在**另一柜乙柜**、与 `YQ-M-008` 同条），返回 `resource_match_mismatch` / 留痕 `mismatch_restored`，**不能照用原匹配**；默认 `on_mismatch=restore_facts` 按事实恢复 `YQ-M-007 + BP-S-021` 两件同台。

### 两条标定路线与判向

| 路线 | 基准窄度 | 校准槽 | 规则 |
|---|---|---|---|
| A `standard_clamp`（本题选定） | 标准夹重标实收湿度计，±0.10；窄误差纸样可夹验 | 唯一槽每拍容量 1，标定占一拍；原约夹件 `BK-CLAMP-PBOOK` 顺延第 5 拍 | 用当拍适用校准的区间判安全带 |
| B `reference_slice_interval` | 同地已验标片 + 同拍观测的较宽区间（±0.55，**明写上界 U**） | 不占槽 | 区间整体在安全带内即可发入格联；刚好跨线 -> 补测 |

纸样判向（演练刻度，默认安全上界 `safe_upper=12.0`、干燥线 `dry_line=13.0`，均可按单覆盖）：

1. 无当拍适用基准 -> `under_inspected`（欠检，不出联）；基准窄度大于试纸 `allowed_error` -> `precision_insufficient`（补测）。
2. 区间 `[x-u, x+u]` 的上界 ≤ 安全上界 -> `normal`：签入空闲**常温格**，发 `GL-晚班-xxxx` 安全入格联（实办）。
3. 区间下界 ≥ 干燥线 -> `dry_required`：有空闲**干燥格**则实际签入（实办）；格位 `in_use` 则 `awaiting_cell`（登记待补位 + 持久待办）。
4. 区间跨线 -> `retest_required`（留待补测，不发联）。
5. `request_id`/幂等键重复提交返回原单（`replayed=true`），不重复签格。

### 题面剧本的落库结果（`./drill paper run` 实跑，51/51 断言）

| 拍 | 安排 | 去向（仓台可查） |
|---|---|---|
| 0–1 | 旧台甲柜持久停用回执=G2；乙柜租约内=G1；甲柜回条带来 M-07+S-11 | 匹配 `MATCH-1` 有效 |
| 4 | 晚班开始，乙柜租约到期围栏=G2；`RCP-B-04` 同号具名**已转柜表 M-07** 与已验 S-21；选 Route A | `DOC-CAL-01` **实办**：M-07 标准夹标定，占第4拍唯一槽（`SLOTUSE-4-*`）；冲突拦截 `slot_booking_conflict` 后 `BK-CLAMP-PBOOK` 顺延第5拍 |
| 4 | 近边界纸样 `P-NEAR-01` 读数 11.85 | 夹标窄区间 [11.75, 11.95] 全在带内 -> `DOC-PNEAR-01` **实办入 NT-01**，联 `GL-晚班-0001`；同读数若走 Route B 宽区间上界 12.40 必跨线（断言对照） |
| 4 | 原约夹件 `P-BOOKED-01` 本拍 | `DOC-PBOOK-4` 留 **欠检·顺延** 去向 + 顺延待办 |
| 5 | 空槽夹验顺延件（9.60） | `DOC-PBOOK-5` **实办入 NT-02**，预约 completed、待办关闭 |
| 6 | 突变：S-22 回执实际进乙柜 `RCP-B-05` | `MATCH-6` 判 `mismatch_restored`，恢复 M-07+S-21；远读 `P-FAR-01`（7.40）`DOC-PFAR-01` **实办入 NT-03** |
| 6 | 确定须干燥 `P-DRY-01`（14.60） | 空格 `DRY-01` 时 `DOC-PDRY-1` **实办进干燥格** `GL-晚班-0004`；随后仅把 DRY-01 置 `in_use`，同次读数再登记 `DOC-PDRY-2` -> **待补位**（`drying_cell_pending` 开放待办，不重复签格） |
| 7 | 相同入口登记不同仪器/读数 | `M-009` 仅早班刻度读 9.10 -> `DOC-PNEW-1` **欠检**；S-31 宽区间读 11.70 -> [11.15,12.25] 跨线 `DOC-PNEW-2` **补测**；新表 `M-010` 当拍夹标后读 10.20 -> `DOC-PNEW-3` **实办入 NT-04** |

仓台查询一句话：`./drill paper board` 或 `GET /api/paper/board` 的 `by_beat["4"]` 同时给出 `slot_occupants`（本拍谁占槽：M-07 标定）与 `placements`（谁真入格：P-NEAR→NT-01/GL 联），每张 `pd_orders` 都带中文 `disposition_label`。

测试：`python3 -m unittest discover -s tests -v`（新增 `tests/test_paper_drill.py` 10 项，覆盖纯判向、欠检闸门、Route B 入格/跨线、槽冲突顺延、跨柜匹配恢复、干燥格待补位、幂等、剧本端到端与 HTTP 入口）。

## 主要 HTTP 接口

```text
POST /api/reset                         {"scenario":"empty|branch"}
GET  /api/authority?at=2
GET  /api/matrix?at=2                   每单 × 每站的可领/可办结矩阵
GET  /api/plan                          切换边界建议
POST /api/plan/apply                    执行建议中当前可安全执行的切柜
POST /api/clock/advance                 {"to":2} 或 {"beats":1}

POST /api/switch/A/deliver              仅标记换代令送达；非窗口拍点默认拒绝，可传 {"force":true}
POST /api/switch/A/ack                  生成持久停用回执
POST /api/switch/A/succeed              deliver + ack
POST /api/cabinets/B/route              {"route":"new","online":true}

POST /api/orders
GET  /api/orders
GET  /api/orders/{id}
PATCH /api/orders/{id}                  可把单柜请求追加为两柜
POST /api/orders/{id}/claim
POST /api/orders/{id}/issue             首次签发或补半张回条
POST /api/claim-next                    {"station":"new-station"}

POST /api/image/snapshot                保存站业务镜像快照
GET  /api/image/snapshots
POST /api/image/restore                 {}=仅设置“我是签发站”；带 snapshot_id/rewind 可真回滚站表
POST /api/admin/restart                 关闭并重开 SQLite，做重启复查
GET  /api/replay?case=reconnect|offline|empty|old-plan
```

## 代码结构

```text
handback_drill/domain.py    纯规则：代次、租约、共同签发站、线路
handback_drill/store.py     SQLite 持久化和事务/重开（含命名参数执行）
handback_drill/engine.py    切站、领单、签发、半张回条、幂等、重启复查
handback_drill/planner.py   根据期限/未结单/回执选择切换边界
handback_drill/scenario.py  空柜走查、两种岔站回放、旧站先办方案
handback_drill/paper.py     晚班纸样台：回执事实匹配、校准槽、两路线区间判向、格位签入/待补位
handback_drill/paper_scenario.py  题面晚班剧本（逐拍帧 + 51 项断言 + 中文报告渲染）
handback_drill/server.py    标准库 HTTP JSON API（旧签发接口 + /api/paper/*）
handback_drill/cli.py       demo/replay/smoke/recheck/serve/paper(run|board|inspect)
web/                        无构建依赖的本地演练界面（含纸样仓台看板）
tests/                      规则、剧本与纸样工作流测试（test_drill.py、test_paper_drill.py）
```
