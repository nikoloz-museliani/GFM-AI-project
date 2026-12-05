"""Read-only financial recovery for demo data; never moves money or changes policy."""
from decimal import Decimal
from typing import Any

from .common import D, money, jsonable


def recovery_options(cost: Decimal, cash: Decimal, budget: dict[str, Any]) -> dict[str, Any]:
    cost, cash = money(cost), money(cash)
    policy_available = max(D(0), min(D(budget["week_remaining"]), D(budget["month_remaining"])))
    available = min(cash, policy_available)
    cash_gap = max(D(0), cost - cash)
    policy_gap = max(D(0), cost - policy_available)
    options = []
    if cost > available:
        if available > 0:
            options.append({"id": "optimize", "title_ka": "კალათის ოპტიმიზაცია", "amount": available,
                        "detail_ka": "მოძებნეთ აუცილებელი პროდუქტების იაფი ალტერნატივები ამ ზღვარში. ახალი კალათა კვლავ მოწმდება."})
        if cash_gap > 0 and policy_gap == 0:
            options.append({"id": "family", "title_ka": "ოჯახის წევრის დახმარება", "amount": cash_gap,
                            "detail_ka": "თანხის მოთხოვნა არ ნიშნავს თანხის მიღებას. გადარიცხვა ცალკე უნდა დადასტურდეს."})
        options.append({"id": "defer", "title_ka": "შესყიდვის გადადება", "amount": None,
                        "detail_ka": "დაელოდეთ დადასტურებულ შემოსავალს ან ბიუჯეტის განახლებას. შემოსავლის თარიღი უცნობია."})
    # No simulated credit offer for a policy breach or insufficient cash for
    # the illustrative first instalment. No inference of credit eligibility.
    schedule = []
    if cash_gap > 0 and policy_gap == 0 and cost >= D(50):
        part = money(cost / 4)
        schedule = [part, part, part, cost - part * 3]
        if cash < schedule[0]:
            schedule = []
    return jsonable({"cost": cost, "demo_cash": cash, "policy_available": policy_available,
                     "available": available, "cash_gap": cash_gap, "policy_gap": policy_gap,
                     "shortfall": max(D(0), cost - available), "options": options,
                     "illustrative_schedule": schedule, "sandbox": True,
                     "real_bank_connection": False, "financing_activated": False})
