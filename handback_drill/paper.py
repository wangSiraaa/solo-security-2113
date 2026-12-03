"""晚班纸样检测 / 湿度计标定 / 标片同台匹配 / 干燥格入格演练。

这是在旧演练台（``handback_drill.engine`` 的甲、乙柜有效代次与持久回条）
之上加的一层“档案保护室 + 资源站 + 纸样室”作业台：

* 档案保护室登记小型模拟湿度计（meter）与随件标片（slice）及其先前校准、
  允用地点、放置条件；
* 资源站只按“实际柜接受 + 送达时刻 + 回条上的仪器号”把表与标片配对到
  同一个检查台，缓存的旧匹配不能照用；
* 纸样室登记已收试纸、待办检查、允许读数误差与现有常温/干燥格，在本地
  检件入口读取当次模拟观测，产出 实办入格 / 欠检 / 补测 / 待补位 去向。

两条标定路线都实现，但本次剧本按题面选 ``standard_clamp``（台内标准夹占用
唯一校准槽一拍，原约夹件顺延）；``reference_interval`` 作为同入口的另一条
规则保留并被测试覆盖。

零三方依赖，只使用标准库；所有事实写入与旧台同一个 SQLite 库的 ``pd_*`` 表。
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from .errors import DrillError
from .store import Store

# 与旧台 domain 的班次边界保持一致：tick <= 3 为早班（第1班），
# tick >= 4 为下一班即晚班（第2班）。
NIGHT_START_TICK = 4

# 纸样含水率/读数演练刻度上的默认安全线：
#   hi <= SAFE_UPPER           区间完全在安全带内 -> 常温格入格
#   lo >= DRY_LINE             区间整体越过干燥线 -> 确定须干燥 -> 干燥格
#   其余（区间跨线）            -> 留待补测
DEFAULT_SAFE_UPPER = 12.0
DEFAULT_DRY_LINE = 13.0

# 标准夹重新标定能给出的窄误差（演练刻度）。
CLAMP_ERROR_BOUND = 0.10
# 已验参考标片 + 同拍观测给出的较宽区间半宽（必须明写上界）。
REFERENCE_INTERVAL_HALF_WIDTH = 0.55

DISPOSITION_LABELS = {
    "done_calibrated": "实办·标准夹标定完成并占槽",
    "done_verified": "实办·标准夹夹验完成",
    "done_placed_normal": "实办·安全区间在安全带内，已签入常温格",
    "done_placed_dry": "实办·确定须干燥，已签入干燥格",
    "under_inspected": "欠检·无适用校准时不得发晚班安全入格联",
    "under_inspected_postponed": "欠检·唯一校准槽被占，约夹件顺延",
    "retest_required": "补测·区间刚好跨安全边界",
    "precision_insufficient": "补测·基准误差超出该纸样允许读数误差",
    "awaiting_cell": "待补位·须入干燥格但干燥格正在使用",
    "awaiting_normal_cell": "待补位·常温格已满",
    "mismatch_blocked": "欠检·资源匹配不成立且未恢复同台",
}

PAPER_SCHEMA = """
CREATE TABLE IF NOT EXISTS pd_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pd_benches (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    clamp_id TEXT NOT NULL DEFAULT 'CLAMP-STD-01',
    clamp_name TEXT NOT NULL DEFAULT '台内标准夹',
    clamp_error_bound REAL NOT NULL DEFAULT 0.10,
    slot_capacity INTEGER NOT NULL DEFAULT 1,
    payload TEXT NOT NULL DEFAULT '{}',
    created_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_cabinet_bench (
    cabinet TEXT PRIMARY KEY,
    bench_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pd_instruments (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    current_calibration_id TEXT,
    payload TEXT NOT NULL DEFAULT '{}',
    registered_tick INTEGER NOT NULL DEFAULT 0,
    updated_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_receipts (
    id TEXT PRIMARY KEY,
    cabinet TEXT NOT NULL,
    delivered_tick INTEGER NOT NULL,
    accepted INTEGER NOT NULL DEFAULT 1,
    bench_id TEXT,
    items TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    created_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_strips (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    allowed_error REAL NOT NULL,
    batch TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}',
    registered_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_cells (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'free',
    order_id TEXT,
    updated_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_bookings (
    id TEXT PRIMARY KEY,
    strip_id TEXT NOT NULL,
    bench_id TEXT NOT NULL,
    beat INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'clamp_verify',
    status TEXT NOT NULL DEFAULT 'booked',
    original_beat INTEGER,
    postpone_reason TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}',
    created_tick INTEGER NOT NULL DEFAULT 0,
    updated_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_slot_occupancy (
    id TEXT PRIMARY KEY,
    bench_id TEXT NOT NULL,
    beat INTEGER NOT NULL,
    occupant_kind TEXT NOT NULL,
    occupant_id TEXT NOT NULL,
    order_id TEXT,
    booking_id TEXT,
    status TEXT NOT NULL DEFAULT 'occupied',
    detail TEXT NOT NULL DEFAULT '{}',
    created_tick INTEGER NOT NULL DEFAULT 0,
    UNIQUE(bench_id, beat, occupant_kind, occupant_id)
);

CREATE TABLE IF NOT EXISTS pd_matches (
    id TEXT PRIMARY KEY,
    bench_id TEXT NOT NULL,
    beat INTEGER NOT NULL,
    meter_id TEXT,
    slice_id TEXT,
    cabinet TEXT,
    receipt_id TEXT,
    status TEXT NOT NULL,
    claimed TEXT NOT NULL DEFAULT '{}',
    authority TEXT NOT NULL DEFAULT '{}',
    note TEXT NOT NULL DEFAULT '',
    created_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_orders (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    idempotency_key TEXT UNIQUE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    beat INTEGER NOT NULL,
    shift TEXT NOT NULL,
    bench_id TEXT,
    strip_id TEXT,
    meter_id TEXT,
    slice_id TEXT,
    route TEXT,
    decision TEXT,
    disposition TEXT NOT NULL,
    disposition_label TEXT NOT NULL,
    slip_no TEXT,
    cell_id TEXT,
    booking_id TEXT,
    slot_occupancy_id TEXT,
    todo_id INTEGER,
    match_id TEXT,
    payload TEXT NOT NULL DEFAULT '{}',
    created_tick INTEGER NOT NULL DEFAULT 0,
    updated_tick INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pd_placements (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE,
    slip_no TEXT,
    strip_id TEXT NOT NULL,
    cell_id TEXT NOT NULL,
    cell_kind TEXT NOT NULL,
    beat INTEGER NOT NULL,
    observation REAL,
    interval_low REAL,
    interval_high REAL,
    signed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pd_todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL,
    ref_id TEXT,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_beat INTEGER NOT NULL,
    resolved_beat INTEGER
);
"""

PAPER_TABLES = [
    "pd_placements",
    "pd_orders",
    "pd_matches",
    "pd_slot_occupancy",
    "pd_bookings",
    "pd_cells",
    "pd_strips",
    "pd_receipts",
    "pd_instruments",
    "pd_cabinet_bench",
    "pd_benches",
    "pd_todos",
    "pd_meta",
]


def shift_label(tick: int) -> str:
    """晚班从旧台的第 4 拍（下一班开始）算起。"""
    return "晚班" if int(tick) >= NIGHT_START_TICK else "早班"


def make_interval(value: float, half_width: float) -> dict[str, Any]:
    """Attach an explicit, rounded interval; the upper bound is always written out."""
    low = round(float(value) - float(half_width), 4)
    high = round(float(value) + float(half_width), 4)
    return {
        "value": round(float(value), 4),
        "half_width": round(float(half_width), 4),
        "low": low,
        "high": high,
        "explicit_upper_bound": high,
        "interval_text": f"[{low:.2f}, {high:.2f}]（明写上界 U={high:.2f}）",
    }


def classify_interval(
    interval: dict[str, Any],
    safe_upper: float = DEFAULT_SAFE_UPPER,
    dry_line: float = DEFAULT_DRY_LINE,
) -> str:
    """Classify a measurement interval against the safety belt.

    ``normal``            整个区间（含明写上界）不越过安全上界；
    ``dry_required``      整个区间（含下界）都在干燥线之上；
    ``crosses_boundary``  区间刚好跨线，必须留待补测。
    """
    low = float(interval["low"])
    high = float(interval["high"])
    if high <= float(safe_upper) + 1e-9:
        return "normal"
    if low >= float(dry_line) - 1e-9:
        return "dry_required"
    return "crosses_boundary"


DECISION_LABELS = {
    "normal": "区间完全处于安全带",
    "dry_required": "区间整体越过干燥线，确定须干燥",
    "crosses_boundary": "区间刚好跨安全边界",
    "no_calibration": "没有当拍适用的校准",
    "precision_insufficient": "基准窄度不满足纸样允许读数误差",
    "resource_mismatch": "表与标片未能凭回执事实同台",
}


class PaperFlow:
    """Resource matching + paper inspection workflow backed by ``pd_*`` tables."""

    def __init__(self, store: Store, engine: Any | None = None):
        self.store = store
        if engine is None:
            from .engine import Engine

            engine = Engine(store)
        self.engine = engine
        with self.store.lock:
            self.store.conn.executescript(PAPER_SCHEMA)

    # ---------- small helpers ----------

    def _json(self, value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    def _row(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        row = self.store.query_one(sql, params)
        return dict(row) if row is not None else None

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.store.query_all(sql, params)]

    def _payload(self, row: dict[str, Any], key: str = "payload") -> dict[str, Any]:
        try:
            return json.loads(row.get(key) or "{}")
        except json.JSONDecodeError:
            return {}

    def reset_paper(self) -> dict[str, Any]:
        """Clear only the paper-room tables; the old bench ledger stays intact."""
        with self.store.transaction():
            for table in PAPER_TABLES:
                self.store.execute(f"DELETE FROM {table}")
            self.store.execute(
                "DELETE FROM sqlite_sequence WHERE name IN ('pd_todos')"
            )
        self.store.event("paper_reset", {"tables": PAPER_TABLES}, tick=self.engine.tick)
        return {"ok": True, "cleared": PAPER_TABLES}

    def meta_get(self, key: str, default: Any = None) -> Any:
        return self.store.meta_get(f"paper:{key}", default)

    def meta_set(self, key: str, value: Any) -> None:
        self.store.meta_set(f"paper:{key}", value)

    # ---------- registration: benches / cabinets / cells ----------

    def register_bench(self, data: dict[str, Any]) -> dict[str, Any]:
        bench_id = data["id"]
        self.store.execute(
            """
            INSERT INTO pd_benches(id, name, location, clamp_id, clamp_name,
                                   clamp_error_bound, slot_capacity, payload, created_tick)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              name=excluded.name, location=excluded.location,
              clamp_id=excluded.clamp_id, clamp_name=excluded.clamp_name,
              clamp_error_bound=excluded.clamp_error_bound,
              slot_capacity=excluded.slot_capacity, payload=excluded.payload
            """,
            (
                bench_id,
                data.get("name", "档案保护室检查台"),
                data.get("location", "档案保护室·主检查台"),
                data.get("clamp_id", "CLAMP-STD-01"),
                data.get("clamp_name", "台内标准夹"),
                float(data.get("clamp_error_bound", CLAMP_ERROR_BOUND)),
                int(data.get("slot_capacity", 1)),
                self._json(data.get("payload", {})),
                int(data.get("tick", self.engine.tick)),
            ),
        )
        for cabinet in data.get("cabinets", ["A", "B"]):
            self.store.execute(
                """
                INSERT INTO pd_cabinet_bench(cabinet, bench_id) VALUES(?, ?)
                ON CONFLICT(cabinet) DO UPDATE SET bench_id=excluded.bench_id
                """,
                (str(cabinet).upper(), bench_id),
            )
        self.store.event(
            "paper_bench_registered", {"bench": bench_id}, tick=int(data.get("tick", self.engine.tick))
        )
        return self.get_bench(bench_id)

    def get_bench(self, bench_id: str) -> dict[str, Any]:
        bench = self._row("SELECT * FROM pd_benches WHERE id=?", (bench_id,))
        if bench is None:
            raise DrillError("unknown_bench", f"未知检查台: {bench_id}", 404)
        bench["payload_obj"] = self._payload(bench)
        bench["cabinets"] = [
            r["cabinet"]
            for r in self._rows(
                "SELECT cabinet FROM pd_cabinet_bench WHERE bench_id=? ORDER BY cabinet",
                (bench_id,),
            )
        ]
        return bench

    def register_cell(self, data: dict[str, Any]) -> dict[str, Any]:
        cell_id = data["id"]
        kind = data.get("kind", "normal")
        if kind not in ("normal", "dry"):
            raise DrillError("bad_cell_kind", "格位 kind 必须是 normal（常温格）或 dry（干燥格）", 400)
        self.store.execute(
            """
            INSERT INTO pd_cells(id, kind, label, status, order_id, updated_tick)
            VALUES(?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, label=excluded.label,
              status=excluded.status, order_id=excluded.order_id, updated_tick=excluded.updated_tick
            """,
            (
                cell_id,
                kind,
                data.get("label", cell_id),
                data.get("status", "free"),
                data.get("order_id"),
                int(data.get("tick", self.engine.tick)),
            ),
        )
        self.store.event("paper_cell_registered", {"cell": cell_id, "kind": kind})
        return self.get_cell(cell_id)

    def get_cell(self, cell_id: str) -> dict[str, Any]:
        row = self._row("SELECT * FROM pd_cells WHERE id=?", (cell_id,))
        if row is None:
            raise DrillError("unknown_cell", f"未知仓格: {cell_id}", 404)
        return row

    def set_cell_status(self, cell_id: str, status: str, note: str = "") -> dict[str, Any]:
        cell = self.get_cell(cell_id)
        if status not in ("free", "in_use", "disabled"):
            raise DrillError("bad_cell_status", f"非法格位状态: {status}", 400)
        self.store.execute(
            "UPDATE pd_cells SET status=?, updated_tick=? WHERE id=?",
            (status, self.engine.tick, cell_id),
        )
        self.store.event(
            "paper_cell_status_changed",
            {"cell": cell_id, "from": cell["status"], "to": status, "note": note},
            tick=self.engine.tick,
        )
        return self.get_cell(cell_id)

    def free_cells(self, kind: str) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT * FROM pd_cells WHERE kind=? AND status='free' "
            "AND (order_id IS NULL OR order_id='') ORDER BY id",
            (kind,),
        )

    # ---------- registration: instruments / receipts / strips ----------

    def register_instrument(self, data: dict[str, Any]) -> dict[str, Any]:
        instrument_id = str(data["id"])
        kind = data.get("kind", "meter")
        if kind not in ("meter", "slice"):
            raise DrillError("bad_instrument_kind", "仪器 kind 必须是 meter（湿度计）或 slice（标片）", 400)
        payload = {
            "prior_calibration": data.get("prior_calibration"),
            "calibrations": data.get("calibrations")
            or ([data["prior_calibration"]] if data.get("prior_calibration") else []),
            "allowed_locations": data.get("allowed_locations", []),
            "placement_conditions": data.get("placement_conditions", ""),
            "verified": bool(data.get("verified", False)),
            "reference": data.get("reference"),
            "verification": data.get("verification"),
            "interval_halfwidth": data.get("interval_halfwidth"),
            "instrument_no": data.get("instrument_no", instrument_id),
        }
        current_cal = data.get("current_calibration_id")
        if current_cal is None:
            cals = payload["calibrations"]
            applicable = [c for c in cals if c.get("valid_through_tick", 10**9) >= self.engine.tick]
            if applicable:
                current_cal = applicable[-1].get("id")
        self.store.execute(
            """
            INSERT INTO pd_instruments(id, kind, name, current_calibration_id,
                                       payload, registered_tick, updated_tick)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, name=excluded.name,
              current_calibration_id=excluded.current_calibration_id,
              payload=excluded.payload, updated_tick=excluded.updated_tick
            """,
            (
                instrument_id,
                kind,
                data.get("name", instrument_id),
                current_cal,
                self._json(payload),
                int(data.get("tick", self.engine.tick)),
                int(data.get("tick", self.engine.tick)),
            ),
        )
        self.store.event(
            "paper_instrument_registered",
            {"instrument": instrument_id, "kind": kind},
            tick=int(data.get("tick", self.engine.tick)),
        )
        return self.get_instrument(instrument_id)

    def get_instrument(self, instrument_id: str) -> dict[str, Any]:
        row = self._row("SELECT * FROM pd_instruments WHERE id=?", (instrument_id,))
        if row is None:
            raise DrillError("unknown_instrument", f"未登记仪器号: {instrument_id}", 404)
        row["info"] = self._payload(row)
        return row

    def list_instruments(self, kind: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM pd_instruments"
        params: tuple[Any, ...] = ()
        if kind:
            sql += " WHERE kind=?"
            params = (kind,)
        sql += " ORDER BY id"
        result = self._rows(sql, params)
        for row in result:
            row["info"] = self._payload(row)
        return result

    def register_receipt(self, data: dict[str, Any]) -> dict[str, Any]:
        receipt_id = data["id"]
        cabinet = str(data["cabinet"]).upper()
        if cabinet not in ("A", "B"):
            raise DrillError("unknown_cabinet", f"回条柜号只能是甲(A)/乙(B): {cabinet}", 400)
        items = data.get("items", [])
        normalized = []
        for item in items:
            no = str(item.get("instrument_no") or item.get("id") or "")
            if not no:
                raise DrillError("bad_receipt_item", "回条条目必须带仪器号 instrument_no", 400)
            normalized.append(
                {
                    "instrument_no": no,
                    "kind": item.get("kind", "meter"),
                    "name": item.get("name", no),
                }
            )
        bench_id = data.get("bench_id")
        if not bench_id:
            mapping = self._row(
                "SELECT bench_id FROM pd_cabinet_bench WHERE cabinet=?", (cabinet,)
            )
            bench_id = mapping["bench_id"] if mapping else None
        self.store.execute(
            """
            INSERT INTO pd_receipts(id, cabinet, delivered_tick, accepted, bench_id,
                                    items, note, created_tick)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET cabinet=excluded.cabinet,
              delivered_tick=excluded.delivered_tick, accepted=excluded.accepted,
              bench_id=excluded.bench_id, items=excluded.items, note=excluded.note
            """,
            (
                receipt_id,
                cabinet,
                int(data["delivered_tick"]),
                1 if data.get("accepted", True) else 0,
                bench_id,
                self._json(normalized),
                data.get("note", ""),
                int(data.get("tick", data["delivered_tick"])),
            ),
        )
        self.store.event(
            "paper_named_receipt",
            {"receipt": receipt_id, "cabinet": cabinet, "items": [i["instrument_no"] for i in normalized]},
            tick=int(data["delivered_tick"]),
        )
        return self.get_receipt(receipt_id)

    def get_receipt(self, receipt_id: str) -> dict[str, Any]:
        row = self._row("SELECT * FROM pd_receipts WHERE id=?", (receipt_id,))
        if row is None:
            raise DrillError("unknown_receipt", f"没有这张具名实收回条: {receipt_id}", 404)
        row["items_obj"] = json.loads(row["items"] or "[]")
        return row

    def list_receipts(self) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM pd_receipts ORDER BY delivered_tick, id")
        for row in rows:
            row["items_obj"] = json.loads(row["items"] or "[]")
        return rows

    def register_strip(self, data: dict[str, Any]) -> dict[str, Any]:
        strip_id = data["id"]
        allowed_error = float(data["allowed_error"])
        self.store.execute(
            """
            INSERT INTO pd_strips(id, title, allowed_error, batch, payload, registered_tick)
            VALUES(?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET title=excluded.title,
              allowed_error=excluded.allowed_error, batch=excluded.batch, payload=excluded.payload
            """,
            (
                strip_id,
                data.get("title", strip_id),
                allowed_error,
                data.get("batch", ""),
                self._json(data.get("payload", {})),
                int(data.get("tick", self.engine.tick)),
            ),
        )
        self.store.event("paper_strip_registered", {"strip": strip_id, "allowed_error": allowed_error})
        return self.get_strip(strip_id)

    def get_strip(self, strip_id: str) -> dict[str, Any]:
        row = self._row("SELECT * FROM pd_strips WHERE id=?", (strip_id,))
        if row is None:
            raise DrillError("unknown_strip", f"纸样室未登记该试纸: {strip_id}", 404)
        row["info"] = self._payload(row)
        return row

    # ---------- resource matching (the heart of the resource station) ----------

    def _cabinet_authority(self, cabinet: str, at: int) -> dict[str, Any]:
        snap = self.engine.authority_snapshot(at=int(at))
        auth = snap["authority"].get(cabinet)
        if auth is None:
            raise DrillError("unknown_cabinet", f"旧台查不到柜 {cabinet} 的有效代次", 404)
        return auth

    def _receipt_pairs(self, receipt: dict[str, Any]) -> list[dict[str, str]]:
        """All (meter, slice) pairs co-named on one actual receipt."""
        items = receipt["items_obj"]
        meters = [i["instrument_no"] for i in items if i.get("kind") == "meter"]
        slices = [i["instrument_no"] for i in items if i.get("kind") == "slice"]
        pairs = []
        for m in meters:
            for s in slices:
                pairs.append(
                    {
                        "meter_id": m,
                        "slice_id": s,
                        "cabinet": receipt["cabinet"],
                        "receipt_id": receipt["id"],
                        "delivered_tick": receipt["delivered_tick"],
                        "bench_id": receipt.get("bench_id"),
                    }
                )
        return pairs

    def resolve_match(
        self,
        bench_id: str,
        beat: int,
        claimed_meter: str | None = None,
        claimed_slice: str | None = None,
        on_mismatch: str = "restore_facts",
        persist: bool = True,
    ) -> dict[str, Any]:
        """Confirm which meter and slice truly reached the same bench.

        Evidence order: actual accepted cabinet (cross-checked against the old
        bench's effective generation at delivery/current beat), delivery tick,
        and the instrument numbers named on the receipt.  A meter appearing on
        several receipts (transferred cabinet) follows its latest actual receipt.
        """
        beat = int(beat)
        self.get_bench(bench_id)
        receipts = [
            r
            for r in self.list_receipts()
            if int(r["delivered_tick"]) <= beat and int(r["accepted"]) == 1
            and (not r.get("bench_id") or r["bench_id"] == bench_id)
        ]
        receipts.sort(key=lambda r: (int(r["delivered_tick"]), r["id"]))

        all_pairs: list[dict[str, Any]] = []
        for r in receipts:
            auth_delivery = self._cabinet_authority(r["cabinet"], r["delivered_tick"])
            auth_now = self._cabinet_authority(r["cabinet"], beat)
            for pair in self._receipt_pairs(r):
                pair["authority_at_delivery"] = {
                    "station": auth_delivery["station"],
                    "generation": auth_delivery["generation"],
                    "basis": auth_delivery["basis"],
                    "basis_label": auth_delivery["basis_label"],
                }
                pair["authority_at_beat"] = {
                    "station": auth_now["station"],
                    "generation": auth_now["generation"],
                    "basis": auth_now["basis"],
                    "basis_label": auth_now["basis_label"],
                }
                all_pairs.append(pair)

        # Transfer history for any claimed/known meter: every receipt naming it.
        meter_history: dict[str, list[dict[str, Any]]] = {}
        for r in receipts:
            for item in r["items_obj"]:
                if item.get("kind") == "meter":
                    meter_history.setdefault(item["instrument_no"], []).append(
                        {
                            "receipt_id": r["id"],
                            "cabinet": r["cabinet"],
                            "delivered_tick": r["delivered_tick"],
                            "note": r.get("note", ""),
                        }
                    )

        match_id = f"MATCH-{beat}-{uuid.uuid4().hex[:8].upper()}"
        claimed = {"meter_id": claimed_meter, "slice_id": claimed_slice}

        def record(status: str, pair: dict[str, Any] | None, note: str) -> dict[str, Any]:
            authority = (pair or {}).get("authority_at_beat") or {}
            row = {
                "id": match_id,
                "bench_id": bench_id,
                "beat": beat,
                "meter_id": (pair or {}).get("meter_id") or claimed_meter,
                "slice_id": (pair or {}).get("slice_id") or claimed_slice,
                "cabinet": (pair or {}).get("cabinet"),
                "receipt_id": (pair or {}).get("receipt_id"),
                "status": status,
                "claimed": claimed,
                "authority": authority,
                "note": note,
                "meter_transfer_history": meter_history.get(
                    (pair or {}).get("meter_id") or claimed_meter or "", []
                ),
            }
            if persist:
                self.store.execute(
                    """
                    INSERT INTO pd_matches(id, bench_id, beat, meter_id, slice_id, cabinet,
                                           receipt_id, status, claimed, authority, note, created_tick)
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        match_id,
                        bench_id,
                        beat,
                        row["meter_id"],
                        row["slice_id"],
                        row["cabinet"],
                        row["receipt_id"],
                        status,
                        self._json(claimed),
                        self._json(authority),
                        note,
                        beat,
                    ),
                )
                self.store.event(
                    "paper_match_resolved",
                    {"match": match_id, "status": status, "pair": f"{row['meter_id']}+{row['slice_id']}"},
                    tick=beat,
                )
            row["pair"] = pair
            return row

        # 1) Explicit claimed pairing must be backed by one co-named receipt.
        if claimed_meter and claimed_slice:
            exact = [
                p
                for p in all_pairs
                if p["meter_id"] == claimed_meter and p["slice_id"] == claimed_slice
            ]
            if exact:
                pair = exact[-1]
                transferred = len(meter_history.get(claimed_meter, [])) > 1
                note = (
                    f"回条 {pair['receipt_id']}（{pair['cabinet']}柜，第{pair['delivered_tick']}拍送达）"
                    f"同条具名 {claimed_meter} 与 {claimed_slice}，确到同一检查台"
                    + ("；该表在多张回条出现，属已转柜表，取最新实际回条" if transferred else "")
                )
                return record("valid", pair, note)

            # Claimed pair is not co-named on any accepted receipt: locate the
            # claimed slice's actual cabinet to make the mismatch explicit.
            slice_where = [
                p
                for p in all_pairs
                if p["slice_id"] == claimed_slice
            ]
            slice_receipts = [
                r
                for r in receipts
                if any(i["instrument_no"] == claimed_slice for i in r["items_obj"])
            ]
            actual_cabinets = sorted({r["cabinet"] for r in slice_receipts})
            detail = {
                "claimed_pair": claimed,
                "slice_actual_cabinets": actual_cabinets,
                "slice_receipts": [
                    {"receipt_id": r["id"], "cabinet": r["cabinet"], "delivered_tick": r["delivered_tick"]}
                    for r in slice_receipts
                ],
                "meter_history": meter_history.get(claimed_meter, []),
            }
            mismatch_note = (
                f"申报匹配 {claimed_meter}+{claimed_slice} 无同条回条支撑；"
                f"标片 {claimed_slice} 实际出现在 {('、'.join(actual_cabinets) or '无')} 柜回条，"
                "不能照用原匹配"
            )
            if on_mismatch == "reject":
                record("mismatch", None, mismatch_note)
                raise DrillError(
                    "resource_match_mismatch",
                    mismatch_note,
                    409,
                    details=detail,
                )

            # restore_facts: rebuild the bench's true same-bench pair from the
            # meter's latest actual receipt (or the latest co-named receipt).
            restored = None
            if claimed_meter and meter_history.get(claimed_meter):
                latest_meter_receipt = meter_history[claimed_meter][-1]["receipt_id"]
                restored = next(
                    (p for p in all_pairs if p["receipt_id"] == latest_meter_receipt
                     and p["meter_id"] == claimed_meter),
                    None,
                )
            if restored is None:
                co = [p for p in all_pairs if p["meter_id"] or p["slice_id"]]
                restored = co[-1] if co else None
            if restored is None:
                record("mismatch_blocked", None, mismatch_note + "；台内无可用事实配对")
                raise DrillError(
                    "resource_match_unresolved",
                    mismatch_note + "；恢复不了两件同台",
                    409,
                    details=detail,
                )
            restored_row = record(
                "mismatch_restored",
                restored,
                mismatch_note
                + f"；已按事实恢复两件同台：{restored['meter_id']} 与 {restored['slice_id']} "
                f"同具名于回条 {restored['receipt_id']}（{restored['cabinet']}柜）",
            )
            restored_row["mismatch_detail"] = detail
            return restored_row

        # 2) No claim: take the latest co-named pair arriving at this bench.
        if not all_pairs:
            record("mismatch", None, f"第{beat}拍前检查台 {bench_id} 没有任何表+标片同条回条")
            raise DrillError(
                "resource_match_unresolved",
                "没有可确认的表/标片同台事实，纸样检件入口不得出单",
                409,
            )
        pair = all_pairs[-1]
        return record(
            "valid",
            pair,
            f"按最新同条回条 {pair['receipt_id']}（{pair['cabinet']}柜，第{pair['delivered_tick']}拍）"
            f"确认 {pair['meter_id']} 与 {pair['slice_id']} 同到 {bench_id}",
        )

    def list_matches(self) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM pd_matches ORDER BY id")
        for row in rows:
            row["claimed_obj"] = json.loads(row["claimed"] or "{}")
            row["authority_obj"] = json.loads(row["authority"] or "{}")
        return rows

    # ---------- bookings + unique calibration slot ----------

    def create_booking(self, data: dict[str, Any]) -> dict[str, Any]:
        booking_id = data["id"]
        beat = int(data["beat"])
        self.store.execute(
            """
            INSERT INTO pd_bookings(id, strip_id, bench_id, beat, kind, status,
                                     original_beat, postpone_reason, payload,
                                     created_tick, updated_tick)
            VALUES(?, ?, ?, ?, ?, 'booked', ?, '', ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET strip_id=excluded.strip_id, bench_id=excluded.bench_id,
              beat=excluded.beat, kind=excluded.kind, payload=excluded.payload, updated_tick=excluded.updated_tick
            """,
            (
                booking_id,
                data["strip_id"],
                data.get("bench_id", "BENCH-01"),
                beat,
                data.get("kind", "clamp_verify"),
                beat,
                self._json(data.get("payload", {})),
                int(data.get("created_tick", beat - 1)),
                beat,
            ),
        )
        self.store.event(
            "paper_booking_created",
            {"booking": booking_id, "strip": data["strip_id"], "beat": beat},
            tick=beat,
        )
        return self.get_booking(booking_id)

    def get_booking(self, booking_id: str) -> dict[str, Any]:
        row = self._row("SELECT * FROM pd_bookings WHERE id=?", (booking_id,))
        if row is None:
            raise DrillError("unknown_booking", f"没有这笔预约: {booking_id}", 404)
        row["info"] = self._payload(row)
        return row

    def booking_at(self, bench_id: str, beat: int) -> dict[str, Any] | None:
        return self._row(
            "SELECT * FROM pd_bookings WHERE bench_id=? AND beat=? AND status='booked' ORDER BY id LIMIT 1",
            (bench_id, int(beat)),
        )

    def postpone_booking(self, booking_id: str, to_beat: int, reason: str) -> dict[str, Any]:
        booking = self.get_booking(booking_id)
        history = booking["info"].get("postponements", [])
        history.append(
            {"from_beat": booking["beat"], "to_beat": int(to_beat), "reason": reason}
        )
        self.store.execute(
            """
            UPDATE pd_bookings SET status='postponed', original_beat=?, beat=?,
              postpone_reason=?, payload=?, updated_tick=? WHERE id=?
            """,
            (
                booking["beat"],
                int(to_beat),
                reason,
                self._json({**booking["info"], "postponements": history}),
                int(to_beat),
                booking_id,
            ),
        )
        todo = self.add_todo(
            scope="booking",
            ref_id=booking_id,
            kind="clamp_booking_postponed",
            detail=f"约用标准夹的纸样 {booking['strip_id']} 因第{booking['beat']}拍唯一校准槽被实收湿度计标定占用，"
            f"顺延至第{to_beat}拍：{reason}",
            created_beat=int(booking["beat"]),
        )
        self.store.event(
            "paper_booking_postponed",
            {"booking": booking_id, "from": booking["beat"], "to": to_beat, "todo": todo["id"]},
            tick=int(to_beat),
        )
        return {**self.get_booking(booking_id), "todo": todo}

    def complete_booking(self, booking_id: str, beat: int) -> dict[str, Any]:
        booking = self.get_booking(booking_id)
        self.store.execute(
            "UPDATE pd_bookings SET status='completed', updated_tick=? WHERE id=?",
            (int(beat), booking_id),
        )
        self.resolve_todos("booking", booking_id, int(beat))
        return self.get_booking(booking_id)

    def reserve_slot(
        self,
        bench_id: str,
        beat: int,
        occupant_kind: str,
        occupant_id: str,
        order_id: str | None = None,
        booking_id: str | None = None,
        occupancy_id: str | None = None,
        respect_bookings: bool = True,
    ) -> dict[str, Any]:
        """Occupy the bench's single calibration slot for one beat.

        Raises ``slot_occupied`` when the slot already has an occupant and
        ``slot_booking_conflict`` when a different clamp booking still holds
        that beat (caller decides the postponement).
        """
        beat = int(beat)
        self.get_bench(bench_id)
        occupied = self._row(
            "SELECT * FROM pd_slot_occupancy WHERE bench_id=? AND beat=? AND status='occupied' "
            "ORDER BY created_tick, id LIMIT 1",
            (bench_id, beat),
        )
        if occupied is not None:
            raise DrillError(
                "slot_occupied",
                f"检查台唯一校准槽第{beat}拍已被 {occupied['occupant_id']}（{occupied['occupant_kind']}）占用一拍",
                409,
                details={"occupancy": occupied},
            )
        if respect_bookings and booking_id is None:
            booking = self.booking_at(bench_id, beat)
            if booking is not None and booking["strip_id"] != occupant_id:
                raise DrillError(
                    "slot_booking_conflict",
                    f"第{beat}拍校准槽已有约夹件 {booking['strip_id']}（预约 {booking['id']}）；"
                    "新占用方须先把原预约顺延",
                    409,
                    details={"booking": booking},
                )
        occ_id = occupancy_id or f"SLOTUSE-{beat}-{uuid.uuid4().hex[:8].upper()}"
        self.store.execute(
            """
            INSERT INTO pd_slot_occupancy(id, bench_id, beat, occupant_kind, occupant_id,
                                          order_id, booking_id, status, detail, created_tick)
            VALUES(?, ?, ?, ?, ?, ?, ?, 'occupied', ?, ?)
            """,
            (
                occ_id,
                bench_id,
                beat,
                occupant_kind,
                occupant_id,
                order_id,
                booking_id,
                self._json({"note": "唯一校准槽按拍占用"}),
                beat,
            ),
        )
        self.store.event(
            "paper_slot_occupied",
            {"occupancy": occ_id, "beat": beat, "occupant": occupant_id, "kind": occupant_kind},
            tick=beat,
        )
        return self.get_slot_occupancy(occ_id)

    def get_slot_occupancy(self, occ_id: str) -> dict[str, Any]:
        row = self._row("SELECT * FROM pd_slot_occupancy WHERE id=?", (occ_id,))
        if row is None:
            raise DrillError("unknown_slot_occupancy", f"没有槽位占用记录: {occ_id}", 404)
        row["detail_obj"] = self._payload(row)
        return row

    def slot_occupants(self, beat: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM pd_slot_occupancy WHERE status='occupied'"
        params: tuple[Any, ...] = ()
        if beat is not None:
            sql += " AND beat=?"
            params = (int(beat),)
        sql += " ORDER BY beat, id"
        rows = self._rows(sql, params)
        for row in rows:
            row["detail_obj"] = self._payload(row)
        return rows

    # ---------- calibration (Route A: standard clamp) ----------

    def applicable_calibration(self, meter: dict[str, Any], beat: int) -> dict[str, Any] | None:
        cals = meter["info"].get("calibrations", [])
        applicable = [
            c
            for c in cals
            if int(c.get("valid_from_tick", 0)) <= int(beat)
            <= int(c.get("valid_through_tick", 10**9))
        ]
        if not applicable:
            return None
        return sorted(applicable, key=lambda c: (c.get("valid_from_tick", 0), c.get("id", "")))[-1]

    def calibrate_meter(self, data: dict[str, Any]) -> dict[str, Any]:
        """Re-calibrate the actually received meter with the bench standard clamp."""
        beat = int(data["beat"])
        meter_id = str(data["meter_id"])
        meter = self.get_instrument(meter_id)
        if meter["kind"] != "meter":
            raise DrillError("not_a_meter", f"{meter_id} 不是湿度计", 400)
        bench_id = data.get("bench_id", "BENCH-01")
        bench = self.get_bench(bench_id)

        occupancy = None
        occ_id = data.get("slot_occupancy_id")
        if occ_id:
            occupancy = self.get_slot_occupancy(occ_id)
            if occupancy["beat"] != beat or occupancy["bench_id"] != bench_id:
                raise DrillError("slot_mismatch", "槽位占用记录与标定拍/检查台不一致", 409)
        else:
            occupancy = self.reserve_slot(
                bench_id,
                beat,
                occupant_kind="meter_calibration",
                occupant_id=meter_id,
                order_id=data.get("order_id"),
                respect_bookings=bool(data.get("respect_bookings", True)),
            )
            occ_id = occupancy["id"]

        cal_id = data.get("calibration_id") or f"CAL-{meter_id}-PM-T{beat}"
        calibration = {
            "id": cal_id,
            "shift": shift_label(beat),
            "valid_from_tick": beat,
            "valid_through_tick": int(data.get("valid_through_tick", 10)),
            "error_bound": float(data.get("error_bound", bench["clamp_error_bound"])),
            "method": "standard_clamp",
            "clamp_id": bench["clamp_id"],
            "slot_occupancy_id": occ_id,
            "note": data.get("note", "晚班当拍用台内标准夹重新标定实收湿度计；早班刻度不沿用"),
        }
        info = meter["info"]
        cals = [c for c in info.get("calibrations", []) if c.get("id") != cal_id]
        cals.append(calibration)
        info["calibrations"] = cals
        self.store.execute(
            "UPDATE pd_instruments SET payload=?, current_calibration_id=?, updated_tick=? WHERE id=?",
            (self._json(info), cal_id, beat, meter_id),
        )

        order_id = data.get("order_id") or f"DOC-CAL-{meter_id}-T{beat}"
        order = self.record_order(
            {
                "id": order_id,
                "kind": "calibration_job",
                "title": data.get("title", f"标准夹重新标定 {meter['name']}"),
                "beat": beat,
                "bench_id": bench_id,
                "meter_id": meter_id,
                "route": "standard_clamp",
                "decision": "calibrated",
                "disposition": "done_calibrated",
                "disposition_label": DISPOSITION_LABELS["done_calibrated"],
                "slot_occupancy_id": occ_id,
                "payload": {
                    "calibration": calibration,
                    "slot": {k: occupancy[k] for k in ("id", "beat", "occupant_kind", "occupant_id")},
                },
            }
        )
        self.store.event(
            "paper_meter_calibrated",
            {"meter": meter_id, "calibration": cal_id, "slot": occ_id, "order": order_id},
            tick=beat,
        )
        return {"ok": True, "calibration": calibration, "slot_occupancy": occupancy, "order": order}

    # ---------- orders / todos / placements ----------

    def add_todo(
        self, scope: str, ref_id: str | None, kind: str, detail: str, created_beat: int
    ) -> dict[str, Any]:
        cur = self.store.execute(
            "INSERT INTO pd_todos(scope, ref_id, kind, detail, status, created_beat) "
            "VALUES(?, ?, ?, ?, 'open', ?)",
            (scope, ref_id, kind, detail, int(created_beat)),
        )
        return {"id": cur.lastrowid, "scope": scope, "ref_id": ref_id, "kind": kind,
                "detail": detail, "status": "open", "created_beat": int(created_beat)}

    def resolve_todos(self, scope: str, ref_id: str, beat: int) -> int:
        cur = self.store.execute(
            "UPDATE pd_todos SET status='resolved', resolved_beat=? "
            "WHERE scope=? AND ref_id=? AND status='open'",
            (int(beat), scope, ref_id),
        )
        return cur.rowcount

    def list_todos(self, open_only: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM pd_todos"
        if open_only:
            sql += " WHERE status='open'"
        sql += " ORDER BY id"
        return [dict(r) for r in self.store.query_all(sql)]

    def record_order(self, data: dict[str, Any]) -> dict[str, Any]:
        order_id = data["id"]
        existing = self._row("SELECT id FROM pd_orders WHERE id=?", (order_id,))
        fields = {
            "request_id": data.get("request_id"),
            "idempotency_key": data.get("idempotency_key"),
            "kind": data.get("kind", "inspection"),
            "title": data.get("title", order_id),
            "beat": int(data["beat"]),
            "shift": data.get("shift") or shift_label(int(data["beat"])),
            "bench_id": data.get("bench_id"),
            "strip_id": data.get("strip_id"),
            "meter_id": data.get("meter_id"),
            "slice_id": data.get("slice_id"),
            "route": data.get("route"),
            "decision": data.get("decision"),
            "disposition": data["disposition"],
            "disposition_label": data.get("disposition_label") or DISPOSITION_LABELS.get(
                data["disposition"], data["disposition"]
            ),
            "slip_no": data.get("slip_no"),
            "cell_id": data.get("cell_id"),
            "booking_id": data.get("booking_id"),
            "slot_occupancy_id": data.get("slot_occupancy_id"),
            "todo_id": data.get("todo_id"),
            "match_id": data.get("match_id"),
            "payload": self._json(data.get("payload", {})),
            "updated_tick": int(data.get("beat", self.engine.tick)),
        }
        if existing is None:
            self.store.execute_named(
                """
                INSERT INTO pd_orders(id, request_id, idempotency_key, kind, title, beat, shift,
                                      bench_id, strip_id, meter_id, slice_id, route, decision,
                                      disposition, disposition_label, slip_no, cell_id, booking_id,
                                      slot_occupancy_id, todo_id, match_id, payload,
                                      created_tick, updated_tick)
                VALUES(:id, :request_id, :idempotency_key, :kind, :title, :beat, :shift,
                       :bench_id, :strip_id, :meter_id, :slice_id, :route, :decision,
                       :disposition, :disposition_label, :slip_no, :cell_id, :booking_id,
                       :slot_occupancy_id, :todo_id, :match_id, :payload,
                       :created_tick, :updated_tick)
                """,
                {**fields, "id": order_id, "created_tick": int(data.get("beat", self.engine.tick))},
            )
        else:
            sets = ", ".join(f"{k}=:{k}" for k in fields)
            self.store.execute_named(
                f"UPDATE pd_orders SET {sets} WHERE id=:id", {**fields, "id": order_id}
            )
        return self.get_order(order_id)

    def get_order(self, order_id: str) -> dict[str, Any]:
        row = self._row("SELECT * FROM pd_orders WHERE id=?", (order_id,))
        if row is None:
            raise DrillError("unknown_order", f"没有这张单: {order_id}", 404)
        row["payload_obj"] = json.loads(row["payload"] or "{}")
        placement = self._row("SELECT * FROM pd_placements WHERE order_id=?", (order_id,))
        row["placement"] = dict(placement) if placement else None
        return row

    def list_orders(self, beat: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM pd_orders"
        params: tuple[Any, ...] = ()
        if beat is not None:
            sql += " WHERE beat=?"
            params = (int(beat),)
        sql += " ORDER BY beat, id"
        rows = self._rows(sql, params)
        for row in rows:
            row["payload_obj"] = json.loads(row["payload"] or "{}")
            row["placement"] = self._row(
                "SELECT * FROM pd_placements WHERE order_id=?", (row["id"],)
            )
        return rows

    def list_placements(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.store.query_all("SELECT * FROM pd_placements ORDER BY id")]

    def _next_slip_no(self, beat: int) -> str:
        count = self._row("SELECT COUNT(*) AS n FROM pd_placements")["n"]
        return f"GL-{shift_label(beat)}-{count + 1:04d}"

    def _sign_in(self, order: dict[str, Any], cell: dict[str, Any], interval: dict[str, Any],
                 observation: float) -> dict[str, Any]:
        slip_no = order["slip_no"] or self._next_slip_no(order["beat"])
        placement_id = f"PLACE-{order['id']}"
        self.store.execute(
            """
            INSERT INTO pd_placements(id, order_id, slip_no, strip_id, cell_id, cell_kind,
                                      beat, observation, interval_low, interval_high)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                placement_id,
                order["id"],
                slip_no,
                order["strip_id"],
                cell["id"],
                cell["kind"],
                order["beat"],
                observation,
                interval["low"],
                interval["high"],
            ),
        )
        self.store.execute(
            "UPDATE pd_cells SET status='in_use', order_id=?, updated_tick=? WHERE id=?",
            (order["id"], order["beat"], cell["id"]),
        )
        self.store.execute(
            "UPDATE pd_orders SET slip_no=?, cell_id=? WHERE id=?",
            (slip_no, cell["id"], order["id"]),
        )
        self.store.event(
            "paper_cell_signed_in",
            {"order": order["id"], "slip": slip_no, "strip": order["strip_id"],
             "cell": cell["id"], "kind": cell["kind"]},
            tick=order["beat"],
        )
        return self._row("SELECT * FROM pd_placements WHERE id=?", (placement_id,))  # type: ignore[return-value]

    # ---------- the local inspection entry (generic, reusable) ----------

    def inspect_at_entry(self, data: dict[str, Any]) -> dict[str, Any]:
        """Read the current simulated observation and route one paper strip.

        This is the single local inspection entry used by the scripted batches
        and by the next, different-instrument batch (HTTP/CLI call the same
        method).  Every call leaves a durable order with a 实办/欠检/补测/待补位
        destination.
        """
        strip = self.get_strip(data["strip_id"])
        beat = int(data.get("beat", self.engine.tick))
        bench_id = data.get("bench_id", "BENCH-01")
        observation = float(data["observation"])
        route = data.get("route", "auto")
        on_mismatch = data.get("on_mismatch", "restore_facts")
        allowed_error = float(data.get("allowed_error", strip["allowed_error"]))
        safe_upper = float(data.get("safe_upper", DEFAULT_SAFE_UPPER))
        dry_line = float(data.get("dry_line", DEFAULT_DRY_LINE))

        request_id = data.get("request_id")
        idem_key = data.get("idempotency_key") or (
            request_id
            or f"INS:{strip['id']}:T{beat}:{observation}:{route}:"
            f"{data.get('meter_id') or ''}:{data.get('slice_id') or ''}"
        )
        prior = self._row("SELECT id FROM pd_orders WHERE idempotency_key=?", (idem_key,))
        if prior is not None:
            order = self.get_order(prior["id"])
            return {"ok": True, "replayed": True, "idempotency_key": idem_key, "order": order}

        order_id = data.get("order_id") or (request_id or f"DOC-INS-{uuid.uuid4().hex[:10].upper()}")

        # Resource facts first: the entry never trusts a cached pairing.
        match = self.resolve_match(
            bench_id,
            beat,
            claimed_meter=data.get("meter_id"),
            claimed_slice=data.get("slice_id"),
            on_mismatch=on_mismatch,
        )
        match_id = match["id"]

        basis: dict[str, Any] | None = None
        meter = None
        slice_row = None

        if route == "standard_clamp_direct":
            occ_id = data.get("slot_occupancy_id")
            if not occ_id:
                raise DrillError(
                    "slot_required",
                    "标准夹直验必须先取得该拍校准槽占用记录 slot_occupancy_id",
                    400,
                )
            occ = self.get_slot_occupancy(occ_id)
            bench = self.get_bench(bench_id)
            basis = {
                "kind": "standard_clamp_direct",
                "basis_id": occ["id"],
                "half_width": float(data.get("clamp_error_bound", bench["clamp_error_bound"])),
                "error_bound": float(data.get("clamp_error_bound", bench["clamp_error_bound"])),
                "method": "standard_clamp",
                "slot_occupancy_id": occ["id"],
                "note": "约夹件在唯一校准槽内由台内标准夹直接验证（窄误差）",
            }
        else:
            meter_id = data.get("meter_id") or match.get("meter_id")
            if meter_id:
                try:
                    meter = self.get_instrument(meter_id)
                except DrillError:
                    meter = None
            if route in ("auto", "meter") and meter is not None and meter["kind"] == "meter":
                cal = self.applicable_calibration(meter, beat)
                if cal is not None:
                    basis = {
                        "kind": "clamp_calibrated_meter",
                        "basis_id": cal["id"],
                        "half_width": float(cal["error_bound"]),
                        "error_bound": float(cal["error_bound"]),
                        "method": cal.get("method", "standard_clamp"),
                        "calibration": cal,
                        "meter_id": meter["id"],
                        "note": f"使用 {shift_label(beat)}当拍适用校准 {cal['id']}（窄误差）",
                    }
            if basis is None and route in ("auto", "reference"):
                slice_id = data.get("slice_id") or match.get("slice_id")
                if slice_id:
                    try:
                        slice_row = self.get_instrument(slice_id)
                    except DrillError:
                        slice_row = None
                if slice_row is not None and slice_row["kind"] == "slice":
                    info = slice_row["info"]
                    if info.get("verified"):
                        hw = float(info.get("interval_halfwidth") or REFERENCE_INTERVAL_HALF_WIDTH)
                        basis = {
                            "kind": "reference_slice_interval",
                            "basis_id": (info.get("verification") or {}).get("id", slice_row["id"]),
                            "half_width": hw,
                            "error_bound": hw,
                            "method": "reference_slice_interval",
                            "slice_id": slice_row["id"],
                            "verification": info.get("verification"),
                            "note": "同地用已验参考标片与当前同拍观测给出较宽区间，上界明写；不占校准槽",
                        }

        common = {
            "id": order_id,
            "request_id": request_id,
            "idempotency_key": idem_key,
            "beat": beat,
            "bench_id": bench_id,
            "strip_id": strip["id"],
            "meter_id": (meter or {}).get("id") or match.get("meter_id"),
            "slice_id": (slice_row or {}).get("id") or match.get("slice_id"),
            "match_id": match_id,
            "booking_id": data.get("booking_id"),
            "slot_occupancy_id": (basis or {}).get("slot_occupancy_id") if basis else data.get("slot_occupancy_id"),
            "payload": {
                "strip_title": strip["title"],
                "allowed_error": allowed_error,
                "thresholds": {"safe_upper": safe_upper, "dry_line": dry_line},
                "observation": {"value": observation, "unit": "演练刻度", "source": "本地检件入口·当次模拟观测"},
                "match_summary": {
                    "status": match["status"],
                    "pair": match.get("pair"),
                    "note": match.get("note"),
                    "mismatch_detail": match.get("mismatch_detail"),
                },
                "basis": basis,
                "requested_route": route,
            },
        }

        # ---- Gate 1: applicable calibration basis ----
        if basis is None:
            reason = self._no_basis_reason(data, meter, slice_row, beat, route)
            todo = self.add_todo(
                scope="order", ref_id=order_id, kind="missing_applicable_calibration",
                detail=f"纸样 {strip['id']} 第{beat}拍（{shift_label(beat)}）无适用校准：{reason}；"
                "早班读数/刻度不得直接发晚班安全入格联，须标定或用已验标片重建区间",
                created_beat=beat,
            )
            order = self.record_order(
                {
                    **common,
                    "kind": "placement_slip",
                    "title": f"{strip['title']}·晚班检件单（欠检）",
                    "route": route,
                    "decision": "no_calibration",
                    "disposition": "under_inspected",
                    "disposition_label": DISPOSITION_LABELS["under_inspected"],
                    "todo_id": todo["id"],
                    "payload": {**common["payload"], "reason": reason},
                }
            )
            self.store.event(
                "paper_under_inspected", {"order": order_id, "strip": strip["id"], "reason": reason}, tick=beat
            )
            return {"ok": True, "replayed": False, "order": order, "match": match,
                    "decision": "no_calibration", "todo": todo}

        # ---- Gate 2: precision allowance of the paper ----
        interval = make_interval(observation, basis["half_width"])
        if basis["half_width"] > allowed_error + 1e-9:
            todo = self.add_todo(
                scope="order", ref_id=order_id, kind="precision_insufficient",
                detail=f"纸样 {strip['id']} 允许读数误差 ±{allowed_error}，当前基准窄度 ±{basis['half_width']} 不足，须用标准夹补测",
                created_beat=beat,
            )
            order = self.record_order(
                {
                    **common,
                    "kind": "placement_slip",
                    "title": f"{strip['title']}·晚班检件单（精度不足补测）",
                    "route": basis["kind"],
                    "decision": "precision_insufficient",
                    "disposition": "precision_insufficient",
                    "disposition_label": DISPOSITION_LABELS["precision_insufficient"],
                    "todo_id": todo["id"],
                    "payload": {**common["payload"], "interval": interval},
                }
            )
            return {"ok": True, "replayed": False, "order": order, "match": match,
                    "interval": interval, "decision": "precision_insufficient", "todo": todo}

        # ---- Gate 3: safety belt classification ----
        decision = classify_interval(interval, safe_upper, dry_line)
        common["payload"]["interval"] = interval
        common["payload"]["decision_label"] = DECISION_LABELS[decision]

        if decision == "crosses_boundary":
            todo = self.add_todo(
                scope="order", ref_id=order_id, kind="retest_cross_boundary",
                detail=f"纸样 {strip['id']} 观测 {observation} 的区间 {interval['interval_text']} "
                f"刚好跨安全上界 {safe_upper}，按规则留待补测，不发入格联",
                created_beat=beat,
            )
            order = self.record_order(
                {
                    **common,
                    "kind": "placement_slip",
                    "title": f"{strip['title']}·晚班检件单（跨线补测）",
                    "route": basis["kind"],
                    "decision": decision,
                    "disposition": "retest_required",
                    "disposition_label": DISPOSITION_LABELS["retest_required"],
                    "todo_id": todo["id"],
                }
            )
            self.store.event(
                "paper_retest_cross", {"order": order_id, "strip": strip["id"], "interval": interval}, tick=beat
            )
            return {"ok": True, "replayed": False, "order": order, "match": match,
                    "interval": interval, "decision": decision, "todo": todo}

        if decision == "normal":
            cells = self.free_cells("normal")
            if not cells:
                todo = self.add_todo(
                    scope="order", ref_id=order_id, kind="awaiting_normal_cell",
                    detail=f"纸样 {strip['id']} 区间在安全带内，但常温格已满，登记待补位",
                    created_beat=beat,
                )
                order = self.record_order(
                    {
                        **common,
                        "kind": "placement_slip",
                        "title": f"{strip['title']}·晚班入格联（待常温格）",
                        "route": basis["kind"],
                        "decision": decision,
                        "disposition": "awaiting_normal_cell",
                        "disposition_label": DISPOSITION_LABELS["awaiting_normal_cell"],
                        "todo_id": todo["id"],
                    }
                )
                return {"ok": True, "replayed": False, "order": order, "match": match,
                        "interval": interval, "decision": decision, "todo": todo}
            cell = cells[0]
            order = self.record_order(
                {
                    **common,
                    "kind": "placement_slip",
                    "title": f"{strip['title']}·晚班安全入格联（入常温）",
                    "route": basis["kind"],
                    "decision": decision,
                    "disposition": "done_placed_normal",
                    "disposition_label": DISPOSITION_LABELS["done_placed_normal"],
                }
            )
            placement = self._sign_in(order, cell, interval, observation)
            order = self.get_order(order_id)
            return {"ok": True, "replayed": False, "order": order, "match": match,
                    "interval": interval, "decision": decision, "placement": placement, "cell": cell}

        # decision == dry_required
        cells = self.free_cells("dry")
        if not cells:
            todo = self.add_todo(
                scope="order", ref_id=order_id, kind="drying_cell_pending",
                detail=f"纸样 {strip['id']} 同次读数 {observation} 的区间 {interval['interval_text']} "
                f"整体高于干燥线 {dry_line}，确定须干燥；但干燥格正在使用，登记待补位",
                created_beat=beat,
            )
            order = self.record_order(
                {
                    **common,
                    "kind": "placement_slip",
                    "title": f"{strip['title']}·晚班检件单（须干燥·待补位）",
                    "route": basis["kind"],
                    "decision": decision,
                    "disposition": "awaiting_cell",
                    "disposition_label": DISPOSITION_LABELS["awaiting_cell"],
                    "todo_id": todo["id"],
                }
            )
            self.store.event(
                "paper_awaiting_dry_cell", {"order": order_id, "strip": strip["id"], "todo": todo["id"]}, tick=beat
            )
            return {"ok": True, "replayed": False, "order": order, "match": match,
                    "interval": interval, "decision": decision, "todo": todo}

        cell = cells[0]
        order = self.record_order(
            {
                **common,
                "kind": "placement_slip",
                "title": f"{strip['title']}·晚班安全入格联（进干燥格）",
                "route": basis["kind"],
                "decision": decision,
                "disposition": "done_placed_dry",
                "disposition_label": DISPOSITION_LABELS["done_placed_dry"],
            }
        )
        placement = self._sign_in(order, cell, interval, observation)
        order = self.get_order(order_id)
        return {"ok": True, "replayed": False, "order": order, "match": match,
                "interval": interval, "decision": decision, "placement": placement, "cell": cell}

    def _no_basis_reason(
        self,
        data: dict[str, Any],
        meter: dict[str, Any] | None,
        slice_row: dict[str, Any] | None,
        beat: int,
        route: str,
    ) -> str:
        if route == "standard_clamp_direct":
            return "标准夹直验缺少有效槽位占用"
        if route == "reference":
            if slice_row is None:
                return "同台匹配中没有可使用的已验参考标片"
            if not slice_row["info"].get("verified"):
                return f"标片 {slice_row['id']} 没有已验记录"
            return "参考标片区间基准不可用"
        if meter is not None and meter["kind"] == "meter":
            cals = meter["info"].get("calibrations", [])
            if cals:
                latest = sorted(cals, key=lambda c: c.get("valid_through_tick", 0))[-1]
                return (
                    f"表 {meter['id']} 最近校准 {latest.get('id')} 属于{latest.get('shift', '早班')}"
                    f"（有效期到第{latest.get('valid_through_tick')}拍），第{beat}拍已是{shift_label(beat)}，"
                    "早班刻度对晚班不适用"
                )
            return f"表 {meter['id']} 没有任何校准记录"
        if slice_row is not None and not slice_row["info"].get("verified"):
            return f"标片 {slice_row['id']} 未经验证，不能作为区间基准"
        return "资源事实中没有同台且适用的校准/标片基准"

    # ---------- warehouse board (仓台查询) ----------

    def warehouse_board(self, beat: int | None = None) -> dict[str, Any]:
        orders = self.list_orders(beat)
        occupants = self.slot_occupants(beat)
        placements = self.list_placements()
        if beat is not None:
            placements = [p for p in placements if int(p["beat"]) == int(beat)]
        bookings = self._rows("SELECT * FROM pd_bookings ORDER BY created_tick, id")
        todos = self.list_todos(open_only=False)
        matches = self.list_matches()
        cells = self._rows("SELECT * FROM pd_cells ORDER BY kind, id")
        instruments = self.list_instruments()
        receipts = self.list_receipts()

        by_beat: dict[str, dict[str, Any]] = {}
        for order in orders:
            b = str(order["beat"])
            bucket = by_beat.setdefault(
                b, {"beat": order["beat"], "slot_occupants": [], "placements": [], "orders": []}
            )
            bucket["orders"].append(
                {
                    "id": order["id"],
                    "kind": order["kind"],
                    "title": order["title"],
                    "strip_id": order["strip_id"],
                    "meter_id": order["meter_id"],
                    "slice_id": order["slice_id"],
                    "route": order["route"],
                    "decision": order["decision"],
                    "disposition": order["disposition"],
                    "disposition_label": order["disposition_label"],
                    "slip_no": order["slip_no"],
                    "cell_id": order["cell_id"],
                    "todo_id": order["todo_id"],
                }
            )
        for occ in occupants:
            b = str(occ["beat"])
            bucket = by_beat.setdefault(
                b, {"beat": occ["beat"], "slot_occupants": [], "placements": [], "orders": []}
            )
            bucket["slot_occupants"].append(
                {
                    "occupancy_id": occ["id"],
                    "bench_id": occ["bench_id"],
                    "occupant_kind": occ["occupant_kind"],
                    "occupant_id": occ["occupant_id"],
                    "order_id": occ["order_id"],
                    "booking_id": occ["booking_id"],
                    "status": occ["status"],
                }
            )
        for pl in placements:
            b = str(pl["beat"])
            bucket = by_beat.setdefault(
                b, {"beat": pl["beat"], "slot_occupants": [], "placements": [], "orders": []}
            )
            bucket["placements"].append(
                {
                    "order_id": pl["order_id"],
                    "slip_no": pl["slip_no"],
                    "strip_id": pl["strip_id"],
                    "cell_id": pl["cell_id"],
                    "cell_kind": pl["cell_kind"],
                    "observation": pl["observation"],
                    "interval": [pl["interval_low"], pl["interval_high"]],
                    "signed_at": pl["signed_at"],
                }
            )

        return {
            "ok": True,
            "current_tick": self.engine.tick,
            "night_start_tick": NIGHT_START_TICK,
            "by_beat": dict(sorted(by_beat.items(), key=lambda kv: int(kv[0]))),
            "slot_occupancy": occupants,
            "placements": placements,
            "orders": orders,
            "bookings": bookings,
            "todos": todos,
            "matches": matches,
            "cells": cells,
            "instruments": instruments,
            "receipts": receipts,
        }
