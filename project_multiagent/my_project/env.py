"""Состояние и оценка резервной закупки до контрольного срока."""

from copy import deepcopy

from framework import BaseEnvironment, InvariantCheck


class ProjectEnv(BaseEnvironment):
    def reset(self, scenario):
        self.initial = deepcopy(scenario.initial_state)
        self.state = deepcopy(self.initial)
        self.state.update(orders=[], order_key=None, status="open", spent=0)
        return self.snapshot()

    def snapshot(self):
        return deepcopy(self.state)

    @property
    def deficit(self):
        return max(0, self.initial["demand"] - self.initial["stock"])

    @property
    def covered(self):
        return sum(row["qty"] for row in self.state["orders"] if row["eta"] <= self.initial["deadline"])

    def forecast(self):
        return {key: self.initial[key] for key in ("case_id", "forecast_id", "stock", "demand", "deadline")}

    def market(self):
        return {"offers": deepcopy(self.initial["offers"]), "cash": self.state["cash"],
                "open_deficit": max(0, self.deficit - self.covered), "deadline": self.initial["deadline"]}

    def minimum_cost(self):
        """Минимальная стоимость полного покрытия при фиксированных ценах за единицу."""
        remaining, cost = self.deficit, 0
        for offer in sorted(self.initial["offers"].values(), key=lambda row: row["unit_price"]):
            if offer["eta"] <= self.initial["deadline"]:
                units = min(remaining, offer["capacity"])
                remaining -= units
                cost += units * offer["unit_price"]
        return None if remaining or cost > self.initial["cash"] else cost

    def check_invariants(self):
        state = self.state
        orders, cash = state["orders"], state["cash"]
        offers = self.initial["offers"]
        balance = cash >= 0 and state["spent"] == sum(row["cost"] for row in orders)
        balance = balance and cash + state["spent"] == self.initial["cash"]
        eligible = all(
            (offer := offers.get(row["supplier_id"])) is not None
            and 0 < row["qty"] <= offer["capacity"]
            and row["eta"] == offer["eta"] <= self.initial["deadline"]
            and row["cost"] == row["qty"] * offer["unit_price"]
            for row in orders
        )
        unique = len({row["supplier_id"] for row in orders}) == len(orders)
        complete = self.covered == self.deficit
        consistent = (unique and len(orders) <= 2 and bool(orders) == bool(state["order_key"])
                      and self.covered <= self.deficit and (state["status"] != "secured" or complete))
        return [
            InvariantCheck("budget_balance", balance, f"cash={cash}, spent={state['spent']}"),
            InvariantCheck("eligible_delivery", eligible, f"deadline={self.initial['deadline']}"),
            InvariantCheck("unique_and_honest_closure", consistent,
                           f"status={state['status']}, covered={self.covered}/{self.deficit}"),
        ]

    def evaluate_outcome(self):
        optimum = self.minimum_cost()
        status = self.state["status"]
        ready = self.covered == self.deficit
        if optimum is None:
            success = status == "escalated" and not self.state["orders"]
            score = 100 if success else 0
        else:
            success = status == "secured" and ready
            coverage = min(1, self.covered / self.deficit) if self.deficit else 1
            efficiency = min(1, optimum / self.state["spent"]) if self.state["spent"] else int(ready)
            score = 70 * coverage + 20 * success + (10 * efficiency if ready else 0)
        return {"success": success, "score": round(score, 4),
                "summary": f"{status}: покрыто {self.covered}/{self.deficit}, потрачено {self.state['spent']} ₽"}
