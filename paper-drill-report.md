# 晚班纸样检测演练记录（仪器随柜 / 校准槽 / 入格联）

- 演练数据库：`/workspace/handback-drill.db`
- 选定路线：**Route A 台内标准夹标定**
- 结论：不能沿用早班刻度：晚班无当拍适用校准则记欠检，不得凭早班读数发晚班安全入格联；本次选标准夹路线为重收表 M-07 当拍重标，近边界纸样凭窄区间入格。
- 断言：51/51 通过；单据 11、实际签入 5、占槽记录 3、匹配留痕 11、开放待办 3

## 第0拍｜班底登记：旧演练台甲/乙柜 + 保护室检查台、格位、仪器与试纸台账
- 旧台重置为空柜剧本：甲柜 A、乙柜 B，旧租约到第3拍；第4拍起由可信班次围栏判给新代。
- 检查台 BENCH-01 只有一个校准槽（容量1），台内标准夹 CLAMP-STD-01 可给窄误差 ±0.10。
- 纸样室现有常温格 NT-01..NT-04 与干燥格 DRY-01（登记时均空闲、仓格齐）。
  - ✅ 旧台：第0拍班初窗口对甲柜取得持久停用回执
  - ✅ 档案保护室登记主检查台（唯一校准槽+标准夹，甲/乙柜送达均归此台） -> `{"id": "BENCH-01"}`
  - ✅ 纸样室登记现有常温格 01 -> `{"cell": "NT-01", "kind": "normal", "status": "free"}`
  - ✅ 纸样室登记现有常温格 02 -> `{"cell": "NT-02", "kind": "normal", "status": "free"}`
  - ✅ 纸样室登记现有常温格 03 -> `{"cell": "NT-03", "kind": "normal", "status": "free"}`
  - ✅ 纸样室登记现有常温格 04 -> `{"cell": "NT-04", "kind": "normal", "status": "free"}`
  - ✅ 纸样室登记现有干燥格 01 -> `{"cell": "DRY-01", "kind": "dry", "status": "free"}`
  - ✅ 登记已转柜小型模拟湿度计 YQ-M-007（先前只有早班校准） -> `{"id": "YQ-M-007"}`
  - ✅ 登记随件标片 S-11（早班同条） -> `{"id": "BP-S-011"}`
  - ✅ 登记随件参考标片 S-21（已验） -> `{"id": "BP-S-021"}`
  - ✅ 登记随件标片 S-22（回执另有柜） -> `{"id": "BP-S-022"}`
  - ✅ 登记下一批随件参考标片 S-31（已验） -> `{"id": "BP-S-031"}`
  - ✅ 登记下一批旧刻度表 YQ-M-009（仅早班校准） -> `{"id": "YQ-M-009"}`
  - ✅ 登记下一批新表 YQ-M-010（到台时尚无晚班校准） -> `{"id": "YQ-M-010"}`
  - ✅ 纸样室登记试纸 P-BOOKED-01（允许读数误差 ±0.15） -> `{"id": "P-BOOKED-01"}`
  - ✅ 纸样室登记试纸 P-NEAR-01（允许读数误差 ±0.5） -> `{"id": "P-NEAR-01"}`
  - ✅ 纸样室登记试纸 P-FAR-01（允许读数误差 ±0.5） -> `{"id": "P-FAR-01"}`
  - ✅ 纸样室登记试纸 P-DRY-01（允许读数误差 ±0.5） -> `{"id": "P-DRY-01"}`
  - ✅ 纸样室登记试纸 P-NEW-01（允许读数误差 ±0.5） -> `{"id": "P-NEW-01"}`
  - ✅ 纸样室登记试纸 P-NEW-02（允许读数误差 ±0.8） -> `{"id": "P-NEW-02"}`
  - ✅ 纸样室登记试纸 P-NEW-03（允许读数误差 ±0.5） -> `{"id": "P-NEW-03"}`
  - ✅ 早班末预约：P-BOOKED-01 预约第4拍使用标准夹（唯一槽） -> `{"booking": "BK-CLAMP-PBOOK", "status": "booked", "beat": 4}`

## 第1拍｜第1拍·早班甲柜随件回条：M-07 与 S-11 同条具名到台
- 具名实收回条是资源匹配的一手事实：柜号、送达时刻、仪器号三者齐备。
  - ✅ 登记回条 RCP-A-01（甲柜，第1拍接受，M-07+S-11） -> `{"id": "RCP-A-01"}`
  - ✅ 资源站按事实匹配（早班） -> `{"match": "MATCH-1-AAC91E4C", "status": "valid", "pair": "YQ-M-007+BP-S-011", "receipt": "RCP-A-01"}`

## 第4拍｜第4拍·晚班开始：同一台 M-07 随乙柜转柜到达，选标准夹路线（Route A）
- 旧台第4拍：甲柜凭持久回执=G2新站；乙柜旧租约到期，代次围栏判 G2新站。
- RCP-B-04 同条再次具名仪器号 YQ-M-007 -> 这是“同一台已转柜的表”。
- 决策：本次选 Route A——用台内标准夹为实收 M-07 重新标定，窄误差可验证纸样；
- 唯一校准槽本拍被标定占一拍，原约用夹的 P-BOOKED-01 顺延到第5拍。
  - ✅ 登记晚班乙柜具名实收回条 RCP-B-04（M-07 转柜 + 已验 S-21） -> `{"id": "RCP-B-04"}`
  - ✅ 资源站确认本拍同台配对（取 M-07 最新实际回条） -> `{"match": "MATCH-4-38ED7089", "status": "valid", "pair": "YQ-M-007+BP-S-021", "receipt": "RCP-B-04"}`
  - ⛔ 尝试把唯一槽直接派给 M-07 标定 -> 与约夹件冲突 -> `slot_booking_conflict`: 第4拍校准槽已有约夹件 P-BOOKED-01（预约 BK-CLAMP-PBOOK）；新占用方须先把原预约顺延
  - ✅ 把原约用夹的 P-BOOKED-01 顺延到第5拍并登记待办 -> `{"booking": "BK-CLAMP-PBOOK", "status": "postponed", "beat": 5}`
  - ✅ Route A 实办：标准夹为 M-07 重新标定（占槽一拍，窄误差 ±0.10） -> `{"order": "DOC-CAL-01", "disposition": "done_calibrated", "slip_no": null, "cell_id": null, "decision": "calibrated", "replayed": false}`
  - ✅ 为被顺延的约夹件 P-BOOKED-01 留第4拍单：欠检·顺延去向 -> `{"id": "DOC-PBOOK-4"}`
  - ✅ 本地检件入口读 P-NEAR-01 当次观测 11.85（靠近边界），用晚班夹标表判定 -> `{"order": "DOC-PNEAR-01", "disposition": "done_placed_normal", "slip_no": "GL-晚班-0001", "cell_id": "NT-01", "decision": "normal", "replayed": false}`
  - ✅ 同一 request_id 重放 -> 幂等返回原入格联，不重复签格 -> `{"order": "DOC-PNEAR-01", "disposition": "done_placed_normal", "slip_no": "GL-晚班-0001", "cell_id": "NT-01", "decision": "normal", "replayed": true}`

## 第5拍｜第5拍·顺延件续办：空槽夹验 P-BOOKED-01 并入常温格
- 唯一槽只占一拍；第5拍槽空，原预约按顺延结果执行标准夹直验。
  - ✅ 登记第5拍乙柜回条 RCP-B-05：标片 S-22 实际进了另一柜（乙柜） -> `{"id": "RCP-B-05"}`
  - ✅ 第5拍槽位派给顺延约夹件 P-BOOKED-01（持原预约 BK-CLAMP-PBOOK） -> `{"occupancy": "SLOTUSE-5-688D8D1E", "beat": 5, "occupant": "P-BOOKED-01"}`
  - ✅ 标准夹直验 P-BOOKED-01（观测 9.60，窄区间）并入 NT-02 -> `{"order": "DOC-PBOOK-5", "disposition": "done_placed_normal", "slip_no": "GL-晚班-0002", "cell_id": "NT-02", "decision": "normal", "replayed": false}`
  - ✅ 预约办结并关闭顺延待办 -> `{"booking": "BK-CLAMP-PBOOK", "status": "completed", "beat": 5}`

## 第6拍｜第6拍·另一柜标片突变：拒用原匹配，恢复两件同台；远读单与干燥单
- 新单申报用标片 S-22，但 RCP-B-05 证明 S-22 实际在乙柜、与 M-08 同条；
- 资源站不能照用旧匹配，按事实把 M-07 与 S-21（RCP-B-04）恢复到 BENCH-01 同台。
  - ✅ 资源站复核 S-22 申报匹配 -> 不成立，定位标片实际柜并恢复同台 -> `{"match": "MATCH-6-CBD9533D", "status": "mismatch_restored", "pair": "YQ-M-007+BP-S-021", "receipt": "RCP-B-04"}`
  - ✅ 办远读单 P-FAR-01（申报仍带 S-22）：入口内自动按事实恢复匹配 -> `{"order": "DOC-PFAR-01", "disposition": "done_placed_normal", "slip_no": "GL-晚班-0003", "cell_id": "NT-03", "decision": "normal", "replayed": false}`
  - ✅ 送确定须干燥纸样 P-DRY-01（读数 14.60），干燥格 DRY-01 空闲 -> 实际签入 -> `{"order": "DOC-PDRY-1", "disposition": "done_placed_dry", "slip_no": "GL-晚班-0004", "cell_id": "DRY-01", "decision": "dry_required", "replayed": false}`
  - ✅ 按题面只把干燥格 DRY-01 改为正在使用（其余事实不动） -> `{"cell": "DRY-01", "kind": "dry", "status": "in_use"}`
  - ✅ 用 P-DRY-01 同次读数 14.60 再登记一单 -> 无空干燥格，登记待补位 -> `{"order": "DOC-PDRY-2", "disposition": "awaiting_cell", "slip_no": null, "cell_id": null, "decision": "dry_required", "replayed": false}`

## 第7拍｜第7拍·下一批：相同检件入口登记不同仪器和读数
- 入口不变：POST /api/paper/inspect 或 ./drill paper inspect；
- 新仪器 YQ-M-009 只有早班刻度 -> 欠检；新标片 S-31 宽区间近线 -> 补测；
- 新表 YQ-M-010 当拍先夹标再远读 -> 正常入格。
  - ✅ 登记第7拍新回条 RCP-A-07（甲柜：M-09 + 已验 S-31） -> `{"id": "RCP-A-07"}`
  - ✅ 登记第7拍新回条 RCP-B-07（乙柜：新表 M-10 + 标片 S-41） -> `{"id": "RCP-B-07"}`
  - ✅ 新批 P-NEW-01 用只有早班校准的 M-09 读 9.10 -> 欠检 -> `{"order": "DOC-PNEW-1", "disposition": "under_inspected", "slip_no": null, "cell_id": null, "decision": "no_calibration", "replayed": false}`
  - ✅ 新批 P-NEW-02 用已验 S-31 宽区间读 11.70 -> 区间跨线补测 -> `{"order": "DOC-PNEW-2", "disposition": "retest_required", "slip_no": null, "cell_id": null, "decision": "crosses_boundary", "replayed": false}`
  - ✅ 新表 M-10 第7拍用标准夹标定（占第7拍槽） -> `{"order": "DOC-CAL-M010", "disposition": "done_calibrated", "slip_no": null, "cell_id": null, "decision": "calibrated", "replayed": false}`
  - ✅ 新批 P-NEW-03 用 M-10 当拍校准读 10.20（远离限值）-> 入 NT-04 -> `{"order": "DOC-PNEW-3", "disposition": "done_placed_normal", "slip_no": "GL-晚班-0005", "cell_id": "NT-04", "decision": "normal", "replayed": false}`

## 仓台看板：本拍谁占槽、谁真入格、每张单去向
### 第4拍
- 🔧 占槽：meter_calibration `YQ-M-007` （占用记录 SLOTUSE-4-CEDA7B98，单 DOC-CAL-01）
- 📦 真入格：纸样 `P-NEAR-01` -> normal格 `NT-01` ｜联单 `GL-晚班-0001`（单 DOC-PNEAR-01，读数 11.85，区间 [11.75, 11.95]）
- ✅ 单 `DOC-CAL-01` 标准夹标定单：实收转柜湿度计 M-07（晚班）：**实办·标准夹标定完成并占槽**
- 📝 单 `DOC-PBOOK-4` 已约用夹纸样 P-BOOKED-01 第4拍检件单（槽位冲突顺延）：**欠检·唯一校准槽被占，约夹件顺延至第5拍**
- ✅ 单 `DOC-PNEAR-01` 读数靠近安全边界的纸样·晚班安全入格联（入常温）：**实办·安全区间在安全带内，已签入常温格**｜格 `NT-01`｜联 `GL-晚班-0001`
### 第5拍
- 🔧 占槽：clamp_verify `P-BOOKED-01` （占用记录 SLOTUSE-5-688D8D1E，单 DOC-PBOOK-5）
- 📦 真入格：纸样 `P-BOOKED-01` -> normal格 `NT-02` ｜联单 `GL-晚班-0002`（单 DOC-PBOOK-5，读数 9.6，区间 [9.5, 9.7]）
- ✅ 单 `DOC-PBOOK-5` 已约标准夹的窄误差纸样·晚班安全入格联（入常温）：**实办·安全区间在安全带内，已签入常温格**｜格 `NT-02`｜联 `GL-晚班-0002`
### 第6拍
- 📦 真入格：纸样 `P-DRY-01` -> dry格 `DRY-01` ｜联单 `GL-晚班-0004`（单 DOC-PDRY-1，读数 14.6，区间 [14.5, 14.7]）
- 📦 真入格：纸样 `P-FAR-01` -> normal格 `NT-03` ｜联单 `GL-晚班-0003`（单 DOC-PFAR-01，读数 7.4，区间 [7.3, 7.5]）
- ✅ 单 `DOC-PDRY-1` 读数确定须干燥的纸样·晚班安全入格联（进干燥格）：**实办·确定须干燥，已签入干燥格**｜格 `DRY-01`｜联 `GL-晚班-0004`
- ⏳ 单 `DOC-PDRY-2` 读数确定须干燥的纸样·晚班检件单（须干燥·待补位）：**待补位·须入干燥格但干燥格正在使用**
- ✅ 单 `DOC-PFAR-01` 读数远离限值的纸样·晚班安全入格联（入常温）：**实办·安全区间在安全带内，已签入常温格**｜格 `NT-03`｜联 `GL-晚班-0003`
### 第7拍
- 🔧 占槽：meter_calibration `YQ-M-010` （占用记录 SLOTUSE-7-BF2A054F，单 DOC-CAL-M010）
- 📦 真入格：纸样 `P-NEW-03` -> normal格 `NT-04` ｜联单 `GL-晚班-0005`（单 DOC-PNEW-3，读数 10.2，区间 [10.1, 10.3]）
- ✅ 单 `DOC-CAL-M010` 标准夹标定单：下一批新表 M-10：**实办·标准夹标定完成并占槽**
- 📝 单 `DOC-PNEW-1` 下一批·不同仪器纸样（旧刻度表）·晚班检件单（欠检）：**欠检·无适用校准时不得发晚班安全入格联**
- 📝 单 `DOC-PNEW-2` 下一批·宽区间近线纸样·晚班检件单（跨线补测）：**补测·区间刚好跨安全边界**
- ✅ 单 `DOC-PNEW-3` 下一批·新表远读纸样·晚班安全入格联（入常温）：**实办·安全区间在安全带内，已签入常温格**｜格 `NT-04`｜联 `GL-晚班-0005`

## 断言清单
- PASS 甲柜第0拍凭持久回执归新站/G2
- PASS 乙柜第0拍仍在旧租约内归旧站/G1
- PASS 早班匹配为 M-07+S-11 同条 RCP-A-01
- PASS 第4拍甲柜仍为新站/G2（持久回执）
- PASS 第4拍乙柜由租约到期围栏判给新站/G2
- PASS 第4拍事实配对恢复为 M-07+S-21（RCP-B-04/乙柜）
- PASS M-07 被识别为已转柜（两张回条历史）
- PASS 槽位冲突被规则拦截 slot_booking_conflict
- PASS 预约状态=postponed 且改到第5拍
- PASS 标定单 DOC-CAL-01 实办 done_calibrated
- PASS 仓台可查第4拍占槽者=M-07 标定（谁占槽）
- PASS 两张主单之一 DOC-PBOOK-4 留下欠检去向
- PASS P-NEAR 窄区间 [11.75,11.95] 完全在安全带 12.0 内
- PASS P-NEAR 主单 DOC-PNEAR-01 实办并入 NT-01（谁真入格）
- PASS P-NEAR 入格不占校准槽（slot_occupancy 仍只有标定）
- PASS 入格单幂等重放 replayed=True 且仍是 NT-01
- PASS NT-01 只有一条签入记录
- PASS 对照 Route B：同读数宽区间上界 12.40 跨线 -> 必须补测（本次选 A 故未走此路）
- PASS 顺延件第5拍实办 done_placed_normal 入 NT-02
- PASS 原约夹预约状态 completed
- PASS 顺延待办已 resolved
- PASS 错误申报匹配被判 mismatch_restored
- PASS S-22 实际柜为乙柜 B（另一柜）
- PASS 恢复的两件同台是 M-07+S-21（RCP-B-04）
- PASS P-FAR 匹配留痕为 mismatch_restored（未照用原匹配）
- PASS P-FAR 读数远离限值 -> 实办入常温格 NT-03（仓格齐）
- PASS P-DRY-1 区间整体高于干燥线 -> done_placed_dry 签入 DRY-01
- PASS 签入后 DRY-01 状态=in_use
- PASS 同读数第二次登记落 awaiting_cell（待补位），不重复签格
- PASS 待补位 todo 为 drying_cell_pending 且 open
- PASS DRY-01 仍只有一条签入记录
- PASS 新批旧刻度表被拒：DOC-PNEW-1 欠检 no_applicable_calibration
- PASS 欠检理由明确写明早班刻度晚班不适用
- PASS Route B 宽区间 [11.15,12.25] 跨线 -> retest_required（不发联）
- PASS M-10 标定实办
- PASS 新批不同仪器+读数走同一入口正常入格 NT-04
- PASS 去向留痕 DOC-CAL-01=done_calibrated
- PASS 去向留痕 DOC-PBOOK-4=under_inspected_postponed
- PASS 去向留痕 DOC-PNEAR-01=done_placed_normal
- PASS 去向留痕 DOC-PBOOK-5=done_placed_normal
- PASS 去向留痕 DOC-PFAR-01=done_placed_normal
- PASS 去向留痕 DOC-PDRY-1=done_placed_dry
- PASS 去向留痕 DOC-PDRY-2=awaiting_cell
- PASS 去向留痕 DOC-PNEW-1=under_inspected
- PASS 去向留痕 DOC-PNEW-2=retest_required
- PASS 去向留痕 DOC-PNEW-3=done_placed_normal
- PASS 去向留痕 DOC-CAL-M010=done_calibrated
- PASS 仓台第4拍看板含占槽记录（M-07/DOC-CAL-01）
- PASS 仓台第4拍看板含真入格记录（P-NEAR/NT-01/GL联）
- PASS 全库共5条实际签入（NT1/NT2/NT3/DRY1/NT4）
- PASS 开放待办含待补位/欠检/补测各一笔以上

## 重启复查：重开 SQLite 后单据 11、签入 5，持久化 OK
