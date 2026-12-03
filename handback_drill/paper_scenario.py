"""The prescribed night-shift paper-drill scenario.

Runs the full brief in order against the same SQLite ledger as the old
hand-back drill:

* 第0–1拍  旧台查甲/乙柜有效代次；早班甲柜回条带来已转柜表 M-07；
* 第4拍    晚班开始：乙柜回条具名同一台 M-07 与已验标片 S-21，事实同台；
           选 Route A（台内标准夹）：M-07 标定占唯一槽一拍，
           原约夹件 P-BOOKED 顺延，其第4拍单留“欠检·顺延”去向；
           近边界纸样 P-NEAR 用窄区间判定完全在安全带内，实办入常温格；
* 第5拍    顺延件在空槽完成标准夹验证并入格；
* 第6拍    标片 S-22 的回执实际进了另一柜（乙柜），旧匹配不得照用；
           资源站恢复 M-07+S-21 两件同台，远读单 P-FAR 入常温格；
           确定须干燥的 P-DRY 空格时实签 DRY-01；同次读数仅把干燥格
           改为正在使用，第二次登记落“待补位”；
* 第7拍    相同检件入口登记一批不同仪器与读数：早班旧刻度表 -> 欠检；
           已验标片宽区间刚好跨线 -> 补测；新表当拍夹标后远读 -> 入格。

Every required fact is asserted in ``checks``; the returned ``board`` is the
仓台查询视图（谁占槽、谁真入格、每张单的实办/欠检去向）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .engine import Engine
from .errors import DrillError
from .paper import (
    DEFAULT_SAFE_UPPER,
    REFERENCE_INTERVAL_HALF_WIDTH,
    PaperFlow,
    classify_interval,
    make_interval,
)
from .store import Store


def _brief(out: Any) -> Any:
    if not isinstance(out, dict):
        return None
    if "order" in out and isinstance(out["order"], dict):
        o = out["order"]
        return {
            "order": o.get("id"),
            "disposition": o.get("disposition"),
            "slip_no": o.get("slip_no"),
            "cell_id": o.get("cell_id"),
            "decision": out.get("decision", o.get("decision")),
            "replayed": out.get("replayed", False),
        }
    if "calibration" in out:
        return {
            "calibration": out["calibration"]["id"],
            "error_bound": out["calibration"]["error_bound"],
            "slot": out.get("slot_occupancy", {}).get("id"),
            "order": out.get("order", {}).get("id"),
        }
    if "id" in out and "status" in out and "occupant_kind" in out:
        return {"occupancy": out["id"], "beat": out["beat"], "occupant": out["occupant_id"]}
    if "status" in out and "beat" in out and "cabinet" in out:
        return {"match": out["id"], "status": out["status"], "pair": f"{out.get('meter_id')}+{out.get('slice_id')}",
                "receipt": out.get("receipt_id")}
    if "id" in out and "status" in out and "items_obj" in out:
        return {"receipt": out["id"], "cabinet": out["cabinet"], "items": [i["instrument_no"] for i in out["items_obj"]]}
    if "id" in out and "status" in out and "kind" in out and "allowed_error" in out:
        return {"strip": out["id"], "allowed_error": out["allowed_error"]}
    if "id" in out and "kind" in out and "status" in out and "label" in out and "cell" not in out:
        return {"cell": out["id"], "kind": out["kind"], "status": out["status"]}
    if "id" in out and "status" in out and "strip_id" in out and "beat" in out and "postpone_reason" in out:
        return {"booking": out["id"], "status": out["status"], "beat": out["beat"]}
    return {k: out[k] for k in ("id", "ok", "status", "code", "message") if k in out}


def run_paper_on_flow(flow: PaperFlow) -> dict[str, Any]:
    engine = flow.engine
    checks: list[dict[str, Any]] = []
    frames: list[dict[str, Any]] = []

    def check(name: str, cond: bool, detail: Any = "") -> None:
        checks.append({"name": name, "ok": bool(cond), "detail": "" if cond else str(detail)})

    def frame(tick: int, label: str, notes: list[str] | None = None) -> dict[str, Any]:
        f = {"tick": tick, "label": label, "notes": notes or [], "actions": []}
        frames.append(f)
        return f

    def act(f: dict[str, Any], label: str, fn: Any, expect_error: str | None = None) -> Any:
        try:
            out = fn()
            f["actions"].append({"label": label, "ok": True, "brief": _brief(out)})
            return out
        except DrillError as exc:
            f["actions"].append(
                {"label": label, "ok": False, "code": exc.code, "message": exc.message}
            )
            if expect_error and exc.code == expect_error:
                return {"_expected_error": exc.code, "_details": exc.details}
            raise

    # ------------------------------------------------------------------ setup
    engine.reset("empty")
    flow.reset_paper()

    f0 = frame(0, "班底登记：旧演练台甲/乙柜 + 保护室检查台、格位、仪器与试纸台账", [
        "旧台重置为空柜剧本：甲柜 A、乙柜 B，旧租约到第3拍；第4拍起由可信班次围栏判给新代。",
        "检查台 BENCH-01 只有一个校准槽（容量1），台内标准夹 CLAMP-STD-01 可给窄误差 ±0.10。",
        "纸样室现有常温格 NT-01..NT-04 与干燥格 DRY-01（登记时均空闲、仓格齐）。",
    ])

    act(f0, "旧台：第0拍班初窗口对甲柜取得持久停用回执", lambda: engine.successful_switch("A"))
    auth_a0 = engine.authority_snapshot(0)["authority"]["A"]
    auth_b0 = engine.authority_snapshot(0)["authority"]["B"]
    check("甲柜第0拍凭持久回执归新站/G2",
          auth_a0["station"] == "new-station" and auth_a0["basis"] == "durable_deactivation_receipt",
          auth_a0)
    check("乙柜第0拍仍在旧租约内归旧站/G1",
          auth_b0["station"] == "old-station" and auth_b0["generation"] == 1, auth_b0)

    act(f0, "档案保护室登记主检查台（唯一校准槽+标准夹，甲/乙柜送达均归此台）", lambda: flow.register_bench({
        "id": "BENCH-01", "name": "档案保护室主检查台", "location": "档案保护室·检件大厅",
        "clamp_id": "CLAMP-STD-01", "clamp_name": "台内标准夹", "clamp_error_bound": 0.10,
        "slot_capacity": 1, "cabinets": ["A", "B"], "tick": 0,
    }))
    for cid, kind, label in [
        ("NT-01", "normal", "常温格 01"), ("NT-02", "normal", "常温格 02"),
        ("NT-03", "normal", "常温格 03"), ("NT-04", "normal", "常温格 04"),
        ("DRY-01", "dry", "干燥格 01"),
    ]:
        act(f0, f"纸样室登记现有{label}", lambda cid=cid, kind=kind, label=label: flow.register_cell(
            {"id": cid, "kind": kind, "label": label, "status": "free", "tick": 0}))

    # Instruments registered by 档案保护室 (prior calibration / allowed places / conditions).
    act(f0, "登记已转柜小型模拟湿度计 YQ-M-007（先前只有早班校准）", lambda: flow.register_instrument({
        "id": "YQ-M-007", "kind": "meter", "name": "小型模拟湿度计 M-07", "tick": 0,
        "prior_calibration": {
            "id": "CAL-M007-AM", "shift": "早班", "valid_from_tick": 0, "valid_through_tick": 3,
            "error_bound": 0.15, "method": "standard_clamp",
            "note": "早班随甲柜到台时用标准夹标定的早班刻度",
        },
        "allowed_locations": ["BENCH-01"],
        "placement_conditions": "常温20–25℃、演练湿度40–60刻度、平放防震、随柜转运后重新确认",
    }))
    for sid, name, vr, hw in [
        ("BP-S-011", "随件标片 S-11（早班同条）", "VR-S011-AM", 0.55),
        ("BP-S-021", "随件参考标片 S-21（已验）", "VR-S021", 0.55),
        ("BP-S-022", "随件标片 S-22（回执另有柜）", "VR-S022", 0.55),
        ("BP-S-031", "下一批随件参考标片 S-31（已验）", "VR-S031", 0.55),
    ]:
        act(f0, f"登记{name}", lambda sid=sid, name=name, vr=vr, hw=hw: flow.register_instrument({
            "id": sid, "kind": "slice", "name": name, "tick": 0,
            "verified": True,
            "reference": {"value": 50.0, "unit": "演练湿度刻度"},
            "verification": {"id": vr, "shift": "早班", "error_bound": 0.20,
                             "note": "已验参考标片，可用于同地同拍宽区间"},
            "interval_halfwidth": hw,
            "allowed_locations": ["BENCH-01"],
            "placement_conditions": "避光密封、与检查台同地、不得跨台借用",
        }))
    act(f0, "登记下一批旧刻度表 YQ-M-009（仅早班校准）", lambda: flow.register_instrument({
        "id": "YQ-M-009", "kind": "meter", "name": "小型模拟湿度计 M-09（下一批）", "tick": 0,
        "prior_calibration": {
            "id": "CAL-M009-AM", "shift": "早班", "valid_from_tick": 0, "valid_through_tick": 3,
            "error_bound": 0.18, "method": "standard_clamp", "note": "只有早班刻度",
        },
        "allowed_locations": ["BENCH-01"], "placement_conditions": "常温平放",
    }))
    act(f0, "登记下一批新表 YQ-M-010（到台时尚无晚班校准）", lambda: flow.register_instrument({
        "id": "YQ-M-010", "kind": "meter", "name": "小型模拟湿度计 M-10（下一批新到）", "tick": 7,
        "prior_calibration": None,
        "calibrations": [],
        "allowed_locations": ["BENCH-01"], "placement_conditions": "随乙柜第7拍送达",
    }))

    # Paper strips registered by 纸样室.
    for sid, title, err, tick in [
        ("P-BOOKED-01", "已约标准夹的窄误差纸样", 0.15, 3),
        ("P-NEAR-01", "读数靠近安全边界的纸样", 0.50, 3),
        ("P-FAR-01", "读数远离限值的纸样", 0.50, 6),
        ("P-DRY-01", "读数确定须干燥的纸样", 0.50, 6),
        ("P-NEW-01", "下一批·不同仪器纸样（旧刻度表）", 0.50, 7),
        ("P-NEW-02", "下一批·宽区间近线纸样", 0.80, 7),
        ("P-NEW-03", "下一批·新表远读纸样", 0.50, 7),
    ]:
        act(f0, f"纸样室登记试纸 {sid}（允许读数误差 ±{err}）", lambda sid=sid, title=title, err=err, tick=tick:
            flow.register_strip({"id": sid, "title": title, "allowed_error": err,
                                 "batch": "晚班纸样批", "tick": tick}))

    act(f0, "早班末预约：P-BOOKED-01 预约第4拍使用标准夹（唯一槽）", lambda: flow.create_booking({
        "id": "BK-CLAMP-PBOOK", "strip_id": "P-BOOKED-01", "bench_id": "BENCH-01",
        "beat": 4, "kind": "clamp_verify", "created_tick": 3,
        "payload": {"appointed_for": "晚班第1拍标准夹验证"},
    }))

    # ------------------------------------------------------------------ beat 1
    f1 = frame(1, "第1拍·早班甲柜随件回条：M-07 与 S-11 同条具名到台", [
        "具名实收回条是资源匹配的一手事实：柜号、送达时刻、仪器号三者齐备。",
    ])
    act(f1, "登记回条 RCP-A-01（甲柜，第1拍接受，M-07+S-11）", lambda: flow.register_receipt({
        "id": "RCP-A-01", "cabinet": "A", "delivered_tick": 1, "accepted": True, "bench_id": "BENCH-01",
        "items": [
            {"instrument_no": "YQ-M-007", "kind": "meter", "name": "小型模拟湿度计 M-07"},
            {"instrument_no": "BP-S-011", "kind": "slice", "name": "随件标片 S-11"},
        ],
        "note": "早班甲柜随件实收回条",
    }))
    m_am = act(f1, "资源站按事实匹配（早班）", lambda: flow.resolve_match("BENCH-01", 1))
    check("早班匹配为 M-07+S-11 同条 RCP-A-01",
          m_am and m_am["status"] == "valid" and m_am["meter_id"] == "YQ-M-007"
          and m_am["slice_id"] == "BP-S-011", m_am)

    # ------------------------------------------------------------------ beat 4
    engine.advance(to=4)
    f4 = frame(4, "第4拍·晚班开始：同一台 M-07 随乙柜转柜到达，选标准夹路线（Route A）", [
        "旧台第4拍：甲柜凭持久回执=G2新站；乙柜旧租约到期，代次围栏判 G2新站。",
        "RCP-B-04 同条再次具名仪器号 YQ-M-007 -> 这是“同一台已转柜的表”。",
        "决策：本次选 Route A——用台内标准夹为实收 M-07 重新标定，窄误差可验证纸样；",
        "唯一校准槽本拍被标定占一拍，原约用夹的 P-BOOKED-01 顺延到第5拍。",
    ])
    auth_a4 = engine.authority_snapshot(4)["authority"]["A"]
    auth_b4 = engine.authority_snapshot(4)["authority"]["B"]
    check("第4拍甲柜仍为新站/G2（持久回执）", auth_a4["station"] == "new-station", auth_a4)
    check("第4拍乙柜由租约到期围栏判给新站/G2",
          auth_b4["station"] == "new-station" and auth_b4["basis"] == "trusted_lease_expiry", auth_b4)

    act(f4, "登记晚班乙柜具名实收回条 RCP-B-04（M-07 转柜 + 已验 S-21）", lambda: flow.register_receipt({
        "id": "RCP-B-04", "cabinet": "B", "delivered_tick": 4, "accepted": True, "bench_id": "BENCH-01",
        "items": [
            {"instrument_no": "YQ-M-007", "kind": "meter", "name": "小型模拟湿度计 M-07（转柜）"},
            {"instrument_no": "BP-S-021", "kind": "slice", "name": "已验参考标片 S-21"},
        ],
        "note": "乙柜晚班送达；同一仪器号 YQ-M-007 在甲柜 RCP-A-01 与本回条两次具名",
    }))
    m4 = act(f4, "资源站确认本拍同台配对（取 M-07 最新实际回条）",
             lambda: flow.resolve_match("BENCH-01", 4, claimed_meter="YQ-M-007"))
    check("第4拍事实配对恢复为 M-07+S-21（RCP-B-04/乙柜）",
          m4 and m4["status"] == "valid" and m4["slice_id"] == "BP-S-021"
          and m4["cabinet"] == "B" and m4["receipt_id"] == "RCP-B-04", m4)
    check("M-07 被识别为已转柜（两张回条历史）",
          m4 and len(m4.get("meter_transfer_history", [])) == 2, m4 and m4.get("meter_transfer_history"))

    # Slot conflict: the existing clamp booking holds beat 4.
    conflict = act(f4, "尝试把唯一槽直接派给 M-07 标定 -> 与约夹件冲突",
                   lambda: flow.reserve_slot("BENCH-01", 4, "meter_calibration", "YQ-M-007",
                                             order_id="DOC-CAL-01"),
                   expect_error="slot_booking_conflict")
    check("槽位冲突被规则拦截 slot_booking_conflict",
          isinstance(conflict, dict) and conflict.get("_expected_error") == "slot_booking_conflict", conflict)

    postponed = act(f4, "把原约用夹的 P-BOOKED-01 顺延到第5拍并登记待办",
                    lambda: flow.postpone_booking(
                        "BK-CLAMP-PBOOK", 5,
                        "唯一校准槽第4拍由实收转柜表 YQ-M-007 的标准夹重新标定占用一拍"))
    check("预约状态=postponed 且改到第5拍",
          postponed and postponed["status"] == "postponed" and postponed["beat"] == 5, postponed)
    postpone_todo_id = postponed["todo"]["id"] if postponed else None

    cal = act(f4, "Route A 实办：标准夹为 M-07 重新标定（占槽一拍，窄误差 ±0.10）",
              lambda: flow.calibrate_meter({
                  "order_id": "DOC-CAL-01", "meter_id": "YQ-M-007", "beat": 4,
                  "bench_id": "BENCH-01", "calibration_id": "CAL-M007-PM-T4",
                  "error_bound": 0.10, "valid_through_tick": 10,
                  "title": "标准夹标定单：实收转柜湿度计 M-07（晚班）",
              }))
    check("标定单 DOC-CAL-01 实办 done_calibrated",
          cal and cal["order"]["disposition"] == "done_calibrated"
          and cal["calibration"]["error_bound"] == 0.10, cal)
    occ4 = flow.slot_occupants(4)
    check("仓台可查第4拍占槽者=M-07 标定（谁占槽）",
          any(o["occupant_id"] == "YQ-M-007" and o["order_id"] == "DOC-CAL-01" for o in occ4), occ4)

    # The displaced booked piece leaves a formal 欠检·顺延 destination for this beat.
    doc_pbook4 = act(f4, "为被顺延的约夹件 P-BOOKED-01 留第4拍单：欠检·顺延去向", lambda: flow.record_order({
        "id": "DOC-PBOOK-4", "kind": "clamp_booking",
        "title": "已约用夹纸样 P-BOOKED-01 第4拍检件单（槽位冲突顺延）",
        "beat": 4, "bench_id": "BENCH-01", "strip_id": "P-BOOKED-01",
        "meter_id": "YQ-M-007", "route": "standard_clamp",
        "decision": "slot_conflict_postponed",
        "disposition": "under_inspected_postponed",
        "disposition_label": "欠检·唯一校准槽被占，约夹件顺延至第5拍",
        "booking_id": "BK-CLAMP-PBOOK", "todo_id": postpone_todo_id,
        "payload": {"reason": "slot_occupied_by_meter_calibration",
                    "rescheduled_beat": 5,
                    "note": "本拍不发入格联；第5拍空槽后按原预约夹验"},
    }))
    check("两张主单之一 DOC-PBOOK-4 留下欠检去向",
          doc_pbook4 and doc_pbook4["disposition"] == "under_inspected_postponed", doc_pbook4)

    pnear = act(f4, "本地检件入口读 P-NEAR-01 当次观测 11.85（靠近边界），用晚班夹标表判定",
                lambda: flow.inspect_at_entry({
                    "request_id": "REQ-DOC-PNEAR-01", "order_id": "DOC-PNEAR-01",
                    "strip_id": "P-NEAR-01", "beat": 4, "observation": 11.85,
                    "bench_id": "BENCH-01", "meter_id": "YQ-M-007", "slice_id": "BP-S-021",
                    "route": "meter",
                }))
    check("P-NEAR 窄区间 [11.75,11.95] 完全在安全带 12.0 内",
          pnear and pnear["decision"] == "normal"
          and abs(pnear["interval"]["high"] - 11.95) < 1e-6, pnear and pnear["interval"])
    check("P-NEAR 主单 DOC-PNEAR-01 实办并入 NT-01（谁真入格）",
          pnear and pnear["order"]["disposition"] == "done_placed_normal"
          and pnear["order"]["cell_id"] == "NT-01" and bool(pnear["order"]["slip_no"]),
          pnear and pnear["order"])
    check("P-NEAR 入格不占校准槽（slot_occupancy 仍只有标定）",
          pnear and pnear["order"]["slot_occupancy_id"] is None, pnear and pnear["order"])

    replay = act(f4, "同一 request_id 重放 -> 幂等返回原入格联，不重复签格",
                 lambda: flow.inspect_at_entry({
                     "request_id": "REQ-DOC-PNEAR-01", "order_id": "DOC-PNEAR-01",
                     "strip_id": "P-NEAR-01", "beat": 4, "observation": 11.85,
                     "meter_id": "YQ-M-007", "slice_id": "BP-S-021", "route": "meter"}))
    check("入格单幂等重放 replayed=True 且仍是 NT-01",
          replay and replay.get("replayed") is True and replay["order"]["cell_id"] == "NT-01", replay)
    check("NT-01 只有一条签入记录",
          len([p for p in flow.list_placements() if p["cell_id"] == "NT-01"]) == 1)

    # Route B rule kept live: same near-boundary reading under the WIDE interval crosses.
    wide = make_interval(11.85, REFERENCE_INTERVAL_HALF_WIDTH)
    wide_decision = classify_interval(wide, DEFAULT_SAFE_UPPER)
    check("对照 Route B：同读数宽区间上界 12.40 跨线 -> 必须补测（本次选 A 故未走此路）",
          wide["explicit_upper_bound"] == 12.4 and wide_decision == "crosses_boundary",
          {"interval": wide, "decision": wide_decision})

    # ------------------------------------------------------------------ beat 5
    engine.advance(to=5)
    f5 = frame(5, "第5拍·顺延件续办：空槽夹验 P-BOOKED-01 并入常温格", [
        "唯一槽只占一拍；第5拍槽空，原预约按顺延结果执行标准夹直验。",
    ])
    act(f5, "登记第5拍乙柜回条 RCP-B-05：标片 S-22 实际进了另一柜（乙柜）", lambda: flow.register_receipt({
        "id": "RCP-B-05", "cabinet": "B", "delivered_tick": 5, "accepted": True, "bench_id": "BENCH-01",
        "items": [
            {"instrument_no": "BP-S-022", "kind": "slice", "name": "随件标片 S-22"},
            {"instrument_no": "YQ-M-008", "kind": "meter", "name": "小型模拟湿度计 M-08"},
        ],
        "note": "题面突变事实：回执里标片 S-22 实际上进了另一柜（乙柜），不是原申报同台的那份",
    }))
    occ5 = act(f5, "第5拍槽位派给顺延约夹件 P-BOOKED-01（持原预约 BK-CLAMP-PBOOK）",
               lambda: flow.reserve_slot("BENCH-01", 5, "clamp_verify", "P-BOOKED-01",
                                         order_id="DOC-PBOOK-5", booking_id="BK-CLAMP-PBOOK"))
    pbook5 = act(f5, "标准夹直验 P-BOOKED-01（观测 9.60，窄区间）并入 NT-02",
                 lambda: flow.inspect_at_entry({
                     "request_id": "REQ-DOC-PBOOK-5", "order_id": "DOC-PBOOK-5",
                     "strip_id": "P-BOOKED-01", "beat": 5, "observation": 9.60,
                     "bench_id": "BENCH-01", "meter_id": "YQ-M-007", "slice_id": "BP-S-021",
                     "route": "standard_clamp_direct", "slot_occupancy_id": occ5["id"],
                     "booking_id": "BK-CLAMP-PBOOK",
                 }))
    check("顺延件第5拍实办 done_placed_normal 入 NT-02",
          pbook5 and pbook5["order"]["disposition"] == "done_placed_normal"
          and pbook5["order"]["cell_id"] == "NT-02", pbook5 and pbook5["order"])
    done_booking = act(f5, "预约办结并关闭顺延待办",
                       lambda: flow.complete_booking("BK-CLAMP-PBOOK", 5))
    check("原约夹预约状态 completed", done_booking and done_booking["status"] == "completed", done_booking)
    check("顺延待办已 resolved",
          all(t["status"] == "resolved" for t in flow.list_todos() if t["ref_id"] == "BK-CLAMP-PBOOK"))

    # ------------------------------------------------------------------ beat 6
    engine.advance(to=6)
    f6 = frame(6, "第6拍·另一柜标片突变：拒用原匹配，恢复两件同台；远读单与干燥单", [
        "新单申报用标片 S-22，但 RCP-B-05 证明 S-22 实际在乙柜、与 M-08 同条；",
        "资源站不能照用旧匹配，按事实把 M-07 与 S-21（RCP-B-04）恢复到 BENCH-01 同台。",
    ])
    mm = act(f6, "资源站复核 S-22 申报匹配 -> 不成立，定位标片实际柜并恢复同台",
             lambda: flow.resolve_match("BENCH-01", 6, claimed_meter="YQ-M-007",
                                        claimed_slice="BP-S-022"))
    check("错误申报匹配被判 mismatch_restored",
          mm and mm["status"] == "mismatch_restored", mm)
    check("S-22 实际柜为乙柜 B（另一柜）",
          mm and mm.get("mismatch_detail", {}).get("slice_actual_cabinets") == ["B"],
          mm and mm.get("mismatch_detail"))
    check("恢复的两件同台是 M-07+S-21（RCP-B-04）",
          mm and mm["meter_id"] == "YQ-M-007" and mm["slice_id"] == "BP-S-021"
          and mm["receipt_id"] == "RCP-B-04", mm)

    pfar = act(f6, "办远读单 P-FAR-01（申报仍带 S-22）：入口内自动按事实恢复匹配",
               lambda: flow.inspect_at_entry({
                   "request_id": "REQ-DOC-PFAR-01", "order_id": "DOC-PFAR-01",
                   "strip_id": "P-FAR-01", "beat": 6, "observation": 7.40,
                   "bench_id": "BENCH-01", "meter_id": "YQ-M-007", "slice_id": "BP-S-022",
                   "route": "meter", "on_mismatch": "restore_facts",
               }))
    check("P-FAR 匹配留痕为 mismatch_restored（未照用原匹配）",
          pfar and pfar["match"]["status"] == "mismatch_restored", pfar and pfar["match"])
    check("P-FAR 读数远离限值 -> 实办入常温格 NT-03（仓格齐）",
          pfar and pfar["decision"] == "normal" and pfar["order"]["disposition"] == "done_placed_normal"
          and pfar["order"]["cell_id"] == "NT-03", pfar and pfar["order"])

    pdry1 = act(f6, "送确定须干燥纸样 P-DRY-01（读数 14.60），干燥格 DRY-01 空闲 -> 实际签入",
                lambda: flow.inspect_at_entry({
                    "request_id": "REQ-DOC-PDRY-1", "order_id": "DOC-PDRY-1",
                    "strip_id": "P-DRY-01", "beat": 6, "observation": 14.60,
                    "meter_id": "YQ-M-007", "slice_id": "BP-S-021", "route": "meter",
                }))
    check("P-DRY-1 区间整体高于干燥线 -> done_placed_dry 签入 DRY-01",
          pdry1 and pdry1["decision"] == "dry_required"
          and pdry1["order"]["disposition"] == "done_placed_dry"
          and pdry1["order"]["cell_id"] == "DRY-01", pdry1 and pdry1["order"])
    check("签入后 DRY-01 状态=in_use", flow.get_cell("DRY-01")["status"] == "in_use")

    act(f6, "按题面只把干燥格 DRY-01 改为正在使用（其余事实不动）",
        lambda: flow.set_cell_status("DRY-01", "in_use", "同次读数重复登记前，干燥格置为正在使用"))
    pdry2 = act(f6, "用 P-DRY-01 同次读数 14.60 再登记一单 -> 无空干燥格，登记待补位",
                lambda: flow.inspect_at_entry({
                    "request_id": "REQ-DOC-PDRY-2", "order_id": "DOC-PDRY-2",
                    "strip_id": "P-DRY-01", "beat": 6, "observation": 14.60,
                    "meter_id": "YQ-M-007", "slice_id": "BP-S-021", "route": "meter",
                }))
    check("同读数第二次登记落 awaiting_cell（待补位），不重复签格",
          pdry2 and pdry2["decision"] == "dry_required"
          and pdry2["order"]["disposition"] == "awaiting_cell"
          and pdry2["order"]["cell_id"] is None and pdry2["order"]["todo_id"], pdry2 and pdry2["order"])
    check("待补位 todo 为 drying_cell_pending 且 open",
          any(t["kind"] == "drying_cell_pending" and t["status"] == "open"
              and t["ref_id"] == "DOC-PDRY-2" for t in flow.list_todos()), flow.list_todos())
    check("DRY-01 仍只有一条签入记录",
          len([p for p in flow.list_placements() if p["cell_id"] == "DRY-01"]) == 1)

    # ------------------------------------------------------------------ beat 7
    engine.advance(to=7)
    f7 = frame(7, "第7拍·下一批：相同检件入口登记不同仪器和读数", [
        "入口不变：POST /api/paper/inspect 或 ./drill paper inspect；",
        "新仪器 YQ-M-009 只有早班刻度 -> 欠检；新标片 S-31 宽区间近线 -> 补测；",
        "新表 YQ-M-010 当拍先夹标再远读 -> 正常入格。",
    ])
    act(f7, "登记第7拍新回条 RCP-A-07（甲柜：M-09 + 已验 S-31）", lambda: flow.register_receipt({
        "id": "RCP-A-07", "cabinet": "A", "delivered_tick": 7, "accepted": True, "bench_id": "BENCH-01",
        "items": [
            {"instrument_no": "YQ-M-009", "kind": "meter", "name": "小型模拟湿度计 M-09"},
            {"instrument_no": "BP-S-031", "kind": "slice", "name": "已验参考标片 S-31"},
        ],
        "note": "下一批不同仪器",
    }))
    act(f7, "登记第7拍新回条 RCP-B-07（乙柜：新表 M-10 + 标片 S-41）", lambda: flow.register_receipt({
        "id": "RCP-B-07", "cabinet": "B", "delivered_tick": 7, "accepted": True, "bench_id": "BENCH-01",
        "items": [
            {"instrument_no": "YQ-M-010", "kind": "meter", "name": "小型模拟湿度计 M-10"},
            {"instrument_no": "BP-S-041", "kind": "slice", "name": "随件标片 S-41"},
        ],
        "note": "下一批新到表",
    }))

    n1 = act(f7, "新批 P-NEW-01 用只有早班校准的 M-09 读 9.10 -> 欠检",
             lambda: flow.inspect_at_entry({
                 "request_id": "REQ-DOC-PNEW-1", "order_id": "DOC-PNEW-1",
                 "strip_id": "P-NEW-01", "beat": 7, "observation": 9.10,
                 "meter_id": "YQ-M-009", "slice_id": "BP-S-031", "route": "meter",
             }))
    check("新批旧刻度表被拒：DOC-PNEW-1 欠检 no_applicable_calibration",
          n1 and n1["decision"] == "no_calibration"
          and n1["order"]["disposition"] == "under_inspected", n1 and n1["order"])
    check("欠检理由明确写明早班刻度晚班不适用",
          n1 and "早班" in (n1["order"]["payload_obj"].get("reason") or ""),
          n1 and n1["order"]["payload_obj"])

    n2 = act(f7, "新批 P-NEW-02 用已验 S-31 宽区间读 11.70 -> 区间跨线补测",
             lambda: flow.inspect_at_entry({
                 "request_id": "REQ-DOC-PNEW-2", "order_id": "DOC-PNEW-2",
                 "strip_id": "P-NEW-02", "beat": 7, "observation": 11.70,
                 "meter_id": "YQ-M-009", "slice_id": "BP-S-031", "route": "reference",
             }))
    check("Route B 宽区间 [11.15,12.25] 跨线 -> retest_required（不发联）",
          n2 and n2["decision"] == "crosses_boundary"
          and n2["order"]["disposition"] == "retest_required"
          and n2["order"]["slip_no"] is None, n2 and n2.get("interval"))

    cal10 = act(f7, "新表 M-10 第7拍用标准夹标定（占第7拍槽）",
                lambda: flow.calibrate_meter({
                    "order_id": "DOC-CAL-M010", "meter_id": "YQ-M-010", "beat": 7,
                    "bench_id": "BENCH-01", "calibration_id": "CAL-M010-PM-T7",
                    "error_bound": 0.10, "valid_through_tick": 10,
                    "title": "标准夹标定单：下一批新表 M-10",
                }))
    check("M-10 标定实办", cal10 and cal10["order"]["disposition"] == "done_calibrated", cal10)
    n3 = act(f7, "新批 P-NEW-03 用 M-10 当拍校准读 10.20（远离限值）-> 入 NT-04",
             lambda: flow.inspect_at_entry({
                 "request_id": "REQ-DOC-PNEW-3", "order_id": "DOC-PNEW-3",
                 "strip_id": "P-NEW-03", "beat": 7, "observation": 10.20,
                 "meter_id": "YQ-M-010", "route": "meter",
             }))
    check("新批不同仪器+读数走同一入口正常入格 NT-04",
          n3 and n3["decision"] == "normal"
          and n3["order"]["disposition"] == "done_placed_normal"
          and n3["order"]["cell_id"] == "NT-04", n3 and n3["order"])

    # ------------------------------------------------------------------ board
    board = flow.warehouse_board()
    orders_by_id = {o["id"]: o for o in board["orders"]}
    required_destinations = {
        "DOC-CAL-01": "done_calibrated",
        "DOC-PBOOK-4": "under_inspected_postponed",
        "DOC-PNEAR-01": "done_placed_normal",
        "DOC-PBOOK-5": "done_placed_normal",
        "DOC-PFAR-01": "done_placed_normal",
        "DOC-PDRY-1": "done_placed_dry",
        "DOC-PDRY-2": "awaiting_cell",
        "DOC-PNEW-1": "under_inspected",
        "DOC-PNEW-2": "retest_required",
        "DOC-PNEW-3": "done_placed_normal",
        "DOC-CAL-M010": "done_calibrated",
    }
    for oid, disp in required_destinations.items():
        check(f"去向留痕 {oid}={disp}",
              oid in orders_by_id and orders_by_id[oid]["disposition"] == disp,
              orders_by_id.get(oid))

    beat4 = board["by_beat"].get("4", {})
    check("仓台第4拍看板含占槽记录（M-07/DOC-CAL-01）",
          any(s["occupant_id"] == "YQ-M-007" for s in beat4.get("slot_occupants", [])), beat4)
    check("仓台第4拍看板含真入格记录（P-NEAR/NT-01/GL联）",
          any(p["order_id"] == "DOC-PNEAR-01" and p["cell_id"] == "NT-01"
              and p["slip_no"] for p in beat4.get("placements", [])), beat4)
    check("全库共5条实际签入（NT1/NT2/NT3/DRY1/NT4）",
          len(board["placements"]) == 5,
          [p["id"] for p in board["placements"]])
    check("开放待办含待补位/欠检/补测各一笔以上",
          {t["kind"] for t in board["todos"] if t["status"] == "open"}
          >= {"drying_cell_pending", "missing_applicable_calibration", "retest_cross_boundary"},
          board["todos"])

    passed = sum(1 for c in checks if c["ok"])
    summary = {
        "checks_total": len(checks),
        "checks_passed": passed,
        "orders": len(board["orders"]),
        "placements": len(board["placements"]),
        "slot_occupancies": len(board["slot_occupancy"]),
        "matches": len(board["matches"]),
        "open_todos": len([t for t in board["todos"] if t["status"] == "open"]),
        "cells": len(board["cells"]),
        "instruments": len(board["instruments"]),
        "receipts": len(board["receipts"]),
    }
    return {
        "ok": passed == len(checks),
        "checks": checks,
        "frames": frames,
        "board": board,
        "summary": summary,
        "route_chosen": "standard_clamp",
        "answer_to_question": "不能沿用早班刻度：晚班无当拍适用校准则记欠检，不得凭早班读数发晚班安全入格联；"
                              "本次选标准夹路线为重收表 M-07 当拍重标，近边界纸样凭窄区间入格。",
    }


def run_paper_scenario(db_path: str | Path = "handback-drill.db") -> dict[str, Any]:
    """Open (or create) the durable drill DB, run the scenario, reopen to prove persistence."""
    path = str(db_path)
    store = Store(path)
    engine = Engine(store)
    flow = PaperFlow(store, engine)
    result = run_paper_on_flow(flow)
    result["db_path"] = str(Path(path).resolve())
    store.close()

    # Reopen like a real restart and re-query the warehouse board.
    store2 = Store(path)
    try:
        board2 = PaperFlow(store2, Engine(store2)).warehouse_board()
        result["reopen_check"] = {
            "orders": len(board2["orders"]),
            "placements": len(board2["placements"]),
            "slot_occupancy": len(board2["slot_occupancy"]),
            "ok": len(board2["orders"]) == result["summary"]["orders"]
            and len(board2["placements"]) == result["summary"]["placements"],
        }
    finally:
        store2.close()
    return result


def render_paper_report(result: dict[str, Any]) -> str:
    """Human-readable Chinese audit report (also written to paper-drill-report.md)."""
    lines: list[str] = []
    lines.append("# 晚班纸样检测演练记录（仪器随柜 / 校准槽 / 入格联）")
    lines.append("")
    lines.append(f"- 演练数据库：`{result.get('db_path', '（内存/共享库）')}`")
    lines.append(f"- 选定路线：**{ 'Route A 台内标准夹标定' if result.get('route_chosen') == 'standard_clamp' else 'Route B 参考标片宽区间'}**")
    lines.append(f"- 结论：{result['answer_to_question']}")
    s = result["summary"]
    lines.append(f"- 断言：{s['checks_passed']}/{s['checks_total']} 通过；"
                 f"单据 {s['orders']}、实际签入 {s['placements']}、占槽记录 {s['slot_occupancies']}、"
                 f"匹配留痕 {s['matches']}、开放待办 {s['open_todos']}")
    lines.append("")
    for frame in result["frames"]:
        lines.append(f"## 第{frame['tick']}拍｜{frame['label']}")
        for note in frame.get("notes", []):
            lines.append(f"- {note}")
        for a in frame["actions"]:
            if a["ok"]:
                brief = a.get("brief")
                lines.append(f"  - ✅ {a['label']}" + (f" -> `{json.dumps(brief, ensure_ascii=False)}`" if brief else ""))
            else:
                lines.append(f"  - ⛔ {a['label']} -> `{a.get('code')}`: {a.get('message')}")
        lines.append("")
    lines.append("## 仓台看板：本拍谁占槽、谁真入格、每张单去向")
    for beat, bucket in sorted(result["board"]["by_beat"].items(), key=lambda kv: int(kv[0])):
        lines.append(f"### 第{beat}拍")
        for occ in bucket["slot_occupants"]:
            lines.append(f"- 🔧 占槽：{occ['occupant_kind']} `{occ['occupant_id']}` "
                         f"（占用记录 {occ['occupancy_id']}，单 {occ['order_id']}）")
        for pl in bucket["placements"]:
            lines.append(f"- 📦 真入格：纸样 `{pl['strip_id']}` -> {pl['cell_kind']}格 `{pl['cell_id']}` "
                         f"｜联单 `{pl['slip_no']}`（单 {pl['order_id']}，读数 {pl['observation']}，"
                         f"区间 [{pl['interval'][0]}, {pl['interval'][1]}]）")
        for o in bucket["orders"]:
            mark = "✅" if o["disposition"].startswith("done") else ("⏳" if o["disposition"] == "awaiting_cell" else "📝")
            lines.append(f"- {mark} 单 `{o['id']}` {o['title']}：**{o['disposition_label']}**"
                         + (f"｜格 `{o['cell_id']}`｜联 `{o['slip_no']}`" if o.get("cell_id") else ""))
    lines.append("")
    lines.append("## 断言清单")
    for c in result["checks"]:
        lines.append(f"- {'PASS' if c['ok'] else 'FAIL'} {c['name']}" + (f" — {c['detail']}" if not c["ok"] else ""))
    rc = result.get("reopen_check")
    if rc:
        lines.append("")
        lines.append(f"## 重启复查：重开 SQLite 后单据 {rc['orders']}、签入 {rc['placements']}，"
                     f"持久化 {'OK' if rc['ok'] else 'FAIL'}")
    lines.append("")
    return "\n".join(lines)
