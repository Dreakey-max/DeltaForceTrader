"""风控：仓位上限、单日亏损、冷却。"""
import json
import os
import time


class RiskManager:
    def __init__(self, state_path="risk_state.json"):
        self.state_path = state_path
        self.state = {"positions": {}, "cooldown_until": 0, "daily_pnl": 0.0, "date": ""}
        self._load()

    def _load(self):
        if os.path.exists(self.state_path):
            try:
                self.state = json.load(open(self.state_path, encoding="utf-8"))
            except Exception:
                pass

    def save(self):
        json.dump(self.state, open(self.state_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def can_buy(self, item, qty, price, capital_limit):
        today = time.strftime("%Y-%m-%d")
        if self.state.get("date") != today:
            self.state["date"] = today
            self.state["daily_pnl"] = 0.0
        if time.time() < self.state.get("cooldown_until", 0):
            return False, "冷却中"
        pos = self.state["positions"].get(item, {})
        if pos.get("qty", 0) + qty > pos.get("max_pos", 10**9):
            return False, "超过数量上限"
        if pos.get("cost", 0) + qty * price > capital_limit:
            return False, "超过资金上限"
        if self.state.get("daily_pnl", 0) < -50_000:
            return False, "触发日亏损上限"
        return True, "ok"

    def open_position(self, item, qty, price):
        pos = self.state["positions"].setdefault(item, {"qty": 0, "cost": 0, "max_pos": 0})
        pos["qty"] += qty
        pos["cost"] += qty * price
        self.save()

    def close_position(self, item, qty, sell_price):
        pos = self.state["positions"].get(item)
        if not pos or pos["qty"] < qty:
            return None
        avg_cost = pos["cost"] / pos["qty"]
        pnl = qty * sell_price * (1 - 0.13) - qty * avg_cost
        pos["qty"] -= qty
        pos["cost"] -= qty * avg_cost
        self.state["daily_pnl"] = self.state.get("daily_pnl", 0) + pnl
        self.save()
        return pnl
