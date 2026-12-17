"""Plan a purchase against the active character, with one shared budget."""
from collections import Counter
from contextlib import nullcontext
from decimal import Decimal
from functools import lru_cache, partial
from itertools import combinations
import math

from . import gear_offers, gear_slots, optimizer as opt, pob_trader
from .adaptive import adaptive_plan
from .build_upgrades import _next_rank, _rank_goal
from .calculator import BUY_SLOTS, _attribute_warnings, _mod_warnings, _prepare
from .engine import upgrade_session
from .gear_combinations import GOALS, RESISTS, Priority, gaps, losses, protected_values, shortlist
from .market import DEFAULT_LEAGUE
from .role_check import stable_warnings
from .store import latest
from .trade_search import _generate, _validate_trade
from .upgrade_targets import ATTRIBUTES, targets


_INVALID = "Проверь поля запроса оптимизации."
_CHANGED = "Не удалось воспроизвести условия боя в PoB."
_RETRY = "PoB не завершил проверку комплектов. Проверь экспорт и локальный движок."


def _validate(payload):
    if (not isinstance(payload, dict) or set(payload)-{
            "build", "budget", "currency", "league", "goal", "locked", "items", "source", "maxChanges"}):
        raise ValueError(_INVALID)
    source, goal = payload.get("source", "auto"), payload.get("goal", "auto")
    currency, budget = payload.get("currency", "exalted"), payload.get("budget")
    locked, size = payload.get("locked", []), payload.get("maxChanges", gear_slots.MAX_CHANGES)
    if (source not in ("auto", "targets", "manual", "links") or goal not in GOALS
            or not isinstance(locked, list) or len(locked) > 80 or not all(gear_slots.known(k) for k in locked)
            or type(size) is not int or not 1 <= size <= gear_slots.MAX_CHANGES
            or (source == "manual") != ("items" in payload)):
        raise ValueError(_INVALID)
    league = _validate_trade(payload.get("league", DEFAULT_LEAGUE), budget, currency)
    manual = gear_offers.manual(payload["items"], currency) if source == "manual" else []
    return source, goal, currency, opt._cost(budget), league, set(locked), size, manual


def _scan(xml, live, goal, budget, currency, batch):
    if not live:
        scan = _generate(xml, dict(inspect=BUY_SLOTS, combined=True, allEquipment=True), batch=batch)
        return scan["before"], scan["slots"], [], scan["warnings"]
    objective = "TotalDPS" if goal == "damage" else "TotalEHP"
    scan = _generate(xml, dict(slots=BUY_SLOTS, objective=objective, combined=True, budget=float(budget),
                               currency=currency, automatic=goal == "auto", allEquipment=True), batch=batch)
    slots = {r["slot"]: dict(r, kind=r.get("category")) for r in scan["slots"] if not r.get("empty")}
    return scan["before"], slots, scan["slots"], scan["warnings"]


def _preview(xml, pool, before, batch):
    # A pasted offer can have many legal positions. Send its text only
    # once, independently of the number of sockets on this character.
    texts = dict.fromkeys(i["item"] for i in pool)
    refs = {text: i for i, text in enumerate(texts, 1)}
    choices = [dict(slot=i["slot"], text=refs[i["item"]]) for i in pool]
    response = _generate(xml, dict(preview=choices, texts=list(texts), profile=True, strict=True,
                                   combined=True, describe=True),
                         batch=batch)
    if len(response["preview"]) != len(pool):
        raise RuntimeError(_RETRY)
    accepted = []
    for item, row in zip(pool, response["preview"], strict=True):
        if not row:
            continue
        slot = item["slot"]
        if item.get("listing") and row["gear"]["base"] != item["base"]:
            continue
        if slot in gear_slots.SUPPLIES:
            points = gear_slots.supply_points(before, {slot: row["gear"]}, [slot])
            if not points:
                continue
            row["stats"]["supplyPoints"] = points
        accepted.append(dict(item, preview=row["stats"], base=row["gear"]["base"], gear=row["gear"]))
    return accepted


def _unchanged(before, original):
    return not original.get("error") and all(before.get(k) == original.get(k) for k in (
        "level", "className", "ascendancy", "items", "weaponSet", "skillId", "mainGroup", "enemyLevel", "enemy",
        "gear", "charmLimit", "extraRing", "sockets", "coins"
    )) and all(math.isclose(v, original["stats"].get(k, math.nan), rel_tol=1e-8, abs_tol=1e-6)
               for k, v in before["stats"].items())


def _reference(original):
    # A numerical requirement failure is precisely what a pair can fix.
    # Do not suppress any other warning. It is still shown on the original.
    missing = []
    _attribute_warnings(original["stats"], "Комплект", missing)
    return dict(original, warnings=[w for w in original["warnings"] if w not in missing])


def _check_import(report, original, metric):
    base = _reference(original)
    issues = opt._problems(base, base, metric, {}, True)
    issues.extend(opt._fixed_issues({}, base, base, None))
    report.update(warnings=original["warnings"], provisional=bool(original["warnings"]))
    report["reasons"] = [s for s in issues if not s.startswith("Не хватает ")]
    if report["reasons"]:
        report["status"] = "import"
    return base


def _pair_floor(items, budget):
    """Price bound only. A pair that exceeds it is never offered or simulated."""
    # Keep one price per physical item/position, then compare distinct
    # items. No assumption that the pair satisfies the build requirements.
    by_slot = {}
    for item in items:
        group = by_slot.setdefault(item["slot"], {})
        key, price = item["key"], item["price"]
        group[key] = min(price, group.get(key, price))
    # At most one key from another slot can conflict, so the two cheapest
    # distinct keys per slot suffice to compute the minimum.
    offers = [(slot, key, price) for slot, group in by_slot.items()
              for key, price in sorted(group.items(), key=lambda pair: pair[1])[:2]]
    price = min((a[2]+b[2] for a, b in combinations(offers, 2) if a[0] != b[0] and a[1] != b[1]), default=None)
    if price is not None and price > budget:
        return {"minimum": float(price), "missing": float(price-budget)}


def _safe(result, base, slot_names, required, metric, *, rejected=None):
    """Contract for both a complete purchase and every proposed intermediate step."""
    stats = base["stats"]
    changed = losses(stats, result["stats"]) if not result.get("error") else []
    if result.get("charmLimit", 0) < base.get("charmLimit", 0):
        changed.append("charmLimit")
    if changed:
        if rejected is not None:
            rejected.update(changed)
        return False
    floors = {k: stats[k] for k in (*RESISTS, "TotalDPS", "TotalEHP") if k in stats}
    if opt._problems(result, base, metric, floors, True):
        return False
    if opt._fixed_issues({}, base, result, None) or any(s not in result["items"] for s in slot_names):
        return False
    if any(result.get("weaponTypes", {}).get(k) != kind for k, kind in base.get("weaponTypes", {}).items()):
        return False
    if "Ring 3" in slot_names and not result.get("extraRing"):
        return False
    if not gear_slots.preserve_capacity(base, result, slot_names):
        return False
    if set(result.get("sockets", [])) != set(base.get("sockets", [])):
        return False
    out = result["stats"]
    if any("Missing"+k not in out for k in RESISTS[:3]):
        return False
    if any(out.get(k, 0) < 0 for k in ("SpiritUnreserved", "LifeUnreserved", "ManaUnreserved")):
        return False
    if out.get("ManaCost", 0) > out.get("ManaUnreserved", math.inf):
        return False
    for attr in ATTRIBUTES:
        need = (required or {}).get(attr.lower(), 0)
        if out.get(attr, 0) < min(need, stats.get(attr, 0)):
            return False
    return True


class Trials:
    """Full PoB rebuilds, indexed by the exact item IDs equipped together."""

    def __init__(self, xml, items, before, priority, required, report, progress, *,
                 max_changes=gear_slots.MAX_CHANGES, initial=None):
        self.xml, self.items, self.before, self.priority = xml, items, before, priority
        self.required, self.report, self.progress = required, report, progress
        self.max_changes = max_changes
        self.initial = initial or {}
        self.choices = [dict(slot=i["slot"], item=i["item"]) for i in items]
        self.metric = "TotalDPS" if priority.base.get("TotalDPS", 0) > 0 else "TotalEHP"
        self.rows, self.valid, self.ranked = {}, set(), {}
        self.rejected = Counter()
        self.base = None

    def goods(self, ids):
        return [self.items[i-1] for i in ids]

    def run(self, proposals, batch=None, *, stage=None):
        keys = list(dict.fromkeys(tuple(key) for key in proposals if key and tuple(key) not in self.rows))
        if not keys:
            return
        plans = [{"ids": []}] + [{"ids": list(key)} for key in keys]
        self.progress(stage or ("simulate" if not self.rows else "subsets"), len(keys))
        rows = opt._run(self.xml, b"", self.choices, plans, benchmarks=True, repair_attributes=True,
                        shopping=True, batch=batch)
        original = rows[0][0]
        if not _unchanged(self.before, original) or (self.base and not opt._same(self.rows[()], original)):
            raise ValueError(_CHANGED)
        if self.base is None:
            self.base = _check_import(self.report, original, self.metric)
            self.rows[()] = original
            if self.report["reasons"]:
                return
        for key, (row,) in zip(keys, rows[1:], strict=True):
            self.rows[key] = row
            goods = self.goods(key)
            if not _safe(row, self.base, [i["slot"] for i in goods], self.required, self.metric,
                         rejected=self.rejected):
                continue
            self.valid.add(key)
            amount = sum((i["price"] for i in goods), Decimal(0))
            utility = gear_slots.supply_points(self.before, row["gear"], [i["slot"] for i in goods])
            scored = dict(row["stats"], supplyPoints=utility)
            if self.priority.worth_buying(scored, amount, len(key)):
                self.ranked[key] = self.priority.exact(scored, amount, len(key))
        self.report.update(evaluated=len(self.rows)-1, safe=len(self.valid),
                           rejectedLosses=dict(self.rejected.most_common()))

    def best(self, excluded):
        while True:
            eligible = (k for k in self.ranked if all(i["key"] not in excluded for i in self.goods(k)))
            winner = max(eligible, key=self.ranked.get, default=None)
            if not winner or len(winner) == 1:
                return winner
            # Reconsider cheaper subsets while learning why each purchase
            # matters. For a large set avoid an exponential replay.
            if len(winner) <= 4:
                subsets = [s for size in range(1, len(winner)) for s in combinations(winner, size)]
            else:
                subsets = [winner[:i]+winner[i+1:] for i in range(len(winner))]
                subsets.extend(winner[:i] for i in range(1, len(winner)))
            if all(key in self.rows for key in subsets):
                return winner
            self.run(subsets)

    def order(self, winner):
        # Prefer the best safe first purchase that still permits a safe
        # path to the whole set. Every prefix must be a full PoB trial.
        @lru_cache(maxsize=None)
        def visit(done):
            if done == winner:
                return ()
            choices = []
            for index in winner:
                if index in done:
                    continue
                key = tuple(k for k in winner if k in done or k == index)
                if key not in self.valid:
                    continue
                # A benefit already gained on this route is now part of the
                # player's gear. If a later slot would give it back, present
                # the purchase as one joint change instead of a safe sequence.
                if done and (losses(self.rows[done]["stats"], self.rows[key]["stats"])
                             or self.rows[key].get("charmLimit", 0) < self.rows[done].get("charmLimit", 0)):
                    continue
                choices.append((self.ranked.get(key, ()), index, key))
            for _, index, key in sorted(choices, key=lambda x: x[0], reverse=True):
                tail = visit(key)
                if tail is not None:
                    return (index, *tail)
            return None
        return visit(())

    def finish(self, db, sid, trader, exact, league, budget, currency):
        report, priority = self.report, self.priority
        source = report["source"]
        excluded, found = set(), {}
        winner = self.best(excluded)
        if not winner:
            report["status"] = "unchanged" if self.valid else "unsafe"
            return
        # A failed confirmation rejects the entire set. A different offer
        # must win a complete calculation in its own right.
        for attempt in range(2):
            selected = self.goods(winner)
            self.progress("confirm", len(selected))
            proof = opt._confirm(self.xml, b"", self.choices,
                                 {"ids": list(winner), "scenarios": [self.rows[winner]]}, "",
                                 run=partial(opt._run, shopping=True))
            if not proof.get("verified"):
                raise RuntimeError(_CHANGED)
            if source != "live":
                break
            self.progress("verify", len(selected))
            try:
                found = gear_offers.verify(trader, league, selected, exact, report=report)
            except (pob_trader.TraderUnavailable, OSError) as exc:
                state = str(exc) if isinstance(exc, pob_trader.TraderUnavailable) else "failed"
                report.update(status="trader", traderState=state, verificationInterrupted=True,
                              plan=None, verified=False)
                return
            missing = {i["key"] for i in selected}-found.keys()
            if not missing:
                break
            excluded.update(missing)
            report["unconfirmed"] = len(excluded)
            report["status"] = "unconfirmed"
            if attempt:
                return
            if report.get("narrowed"):
                # The missing item can occur in virtually all of the first
                # finalists. Reconsider the complete preview pool once so
                # unrelated replacements can compete, using the same limits.
                alternatives, _ = shortlist(self.items, budget, priority, self.max_changes, excluded=excluded)
                self.run([p["ids"] for p in alternatives], stage="reselect")
            winner = self.best(excluded)
            if not winner:
                return
        order = self.order(winner)
        copies = [dict(i) for i in self.goods(order or winner)]
        if source == "targets":
            # Generate the alternative Sum searches on the verified new build.
            # PoB thus sees the OTHER new items when weighting each slot.
            weighted = []
            wanted = [i["slot"] for i in copies if i["slot"] not in gear_slots.SPECIAL]
            if proof.get("code") and wanted:
                self.progress("weights", len(wanted))
                objective = "TotalEHP" if priority.resists or priority.goal == "defence" else self.metric
                try:
                    request = dict(slots=wanted, objective=objective, currency=currency, budget=float(budget), combined=True)
                    if order and len(copies) > 1:
                        request.update(original=self.xml.decode("utf8"), order=[self.choices[i-1] for i in order])
                    final = _generate(_prepare(proof["code"]), request)
                    weighted = final["slots"]
                except (ValueError, RuntimeError):
                    pass  # The exact property links remain available offline.
            gear_offers.links(db, sid, copies, priority, weighted, self.before["level"], budget, currency, league,
                              initial=self.initial, final=self.rows[winner]["stats"])
        purchases = []
        purchased = set()
        for key, item in zip(order or winner, copies, strict=True):
            purchased.add(key)
            without = tuple(i for i in winner if i != key)
            row = self.rows[without]
            public = {k: item[k] for k in ("slot", "name", "base", "item", "cost", "index", "seller",
                                         "tradeSum", "url", "sumUrl", "limit", "requirements") if k in item}
            public.update(found.get(item["key"], {}))
            if order and len(copies) > 1:
                prefix = tuple(i for i in winner if i in purchased)
                step = self.rows[prefix]["stats"]
                public["step"] = {k: step[k] for k in (*RESISTS[:3], "TotalDPS", "TotalEHP") if k in step}
            if item["slot"] in gear_slots.SUPPLIES:
                public["supply"] = self.rows[winner]["gear"][item["slot"]]
                public["previousSupply"] = self.before["gear"].get(item["slot"])
            public.update(current=self.before["items"].get(item["slot"]), without=row.get("stats"))
            purchases.append(public)
        price = sum((i["price"] for i in selected), Decimal(0)) if source != "targets" else None
        final = self.rows[winner]["stats"]
        initial = protected_values(self.before["stats"])
        checked = protected_values(final)
        comparison = {k: [v, checked[k]] for k, v in initial.items()}
        comparison["charmLimit"] = [self.before.get("charmLimit", 0), self.rows[winner].get("charmLimit", 0)]
        report.update(status="ready", verified=True, plan=dict(
            items=purchases, together=order is None, after=final, comparison=comparison,
            cost=float(price) if price is not None else None,
            remaining=float(budget-price) if price is not None else None, code=proof.get("code")))


def gear_plan(db, payload, *, trader=None, progress=None):
    source, goal, currency, budget, league, locked, size, manual = _validate(payload)
    progress = progress or (lambda stage, count=0: None)
    xml, disabled = gear_slots.without_temporary_effects(_prepare(payload.get("build")))
    sid = latest(db, "1.0")["sid"]
    report = dict(source=source, goal=goal, currency=currency, budget=float(budget), league=league,
                  warnings=[], reasons=[], screened=0, evaluated=0, safe=0, verified=False, plan=None,
                  temporaryOff=disabled)
    if source == "auto":
        try:
            status = pob_trader.trader_action(trader, {"action": "status"})
            state = status["state"]
            report["supportsSupplies"] = status.get("supplies") is True
        except OSError:
            state = "failed"
        # A request for listings must never spend a budget on synthetic
        # examples. Property searches remain a separate explicit action.
        report.update(source="live", traderState=state, searched=[], listings=0)
        if state != "ready":
            report["status"] = "trader"
            return report
    # Keep one local VM for inspection, previews and full trials. A search
    # through desktop Trader must never keep that worker waiting for I/O.
    live = report["source"] == "live"
    with nullcontext(None) if live else upgrade_session() as local:
        trials = _select(db, sid, xml, report, budget, locked, size, manual, trader, progress, local)
    if trials and not report["reasons"]:
        search, exact = trials
        try:
            search.finish(db, sid, trader, exact, league, budget, currency)
        except opt._ConfirmationMismatch as exc:
            report.update(status="import", reasons=[str(exc)], verified=False, plan=None)
    if report["status"] == "ready":
        report.pop("searches", None)
    elif (source == "targets" and "searches" not in report
          and report["status"] in ("import", "unsafe", "unchanged", "unconfirmed", "empty")):
        # A failed comparison must not make the user fix Trader or their
        # import just to open a search. These links carry no purchase claim.
        progress("links")
        try:
            before, _, rows, _ = _scan(xml, True, goal, budget, currency, None)
        except (ValueError, RuntimeError):
            return report  # Preserve the specific import failure.
        if _public_snapshot(before) == report["before"]:
            _searches(db, sid, report, before, rows, locked)
    return report


def _public_snapshot(before):
    return {k: before[k] for k in ("level", "className", "weaponSet", "skill", "stats", "items", "skillGroups")
            if k in before}


def _searches(db, sid, report, before, rows, locked):
    # Missing cap data precludes recommending a purchase. It should not
    # prevent building an ordinary filter without a boost for that stat.
    stats = dict(before["stats"])
    for key in RESISTS[:3]:
        stats.setdefault("Missing"+key, 0)
    priority = Priority(stats, report["goal"], report.get("rankGoal"), equipment=before)
    report["searches"] = gear_offers.searches(db, sid, rows, priority, report["league"],
                                              report["budget"], report["currency"], locked)


def _select(db, sid, xml, report, budget, locked, size, manual, trader, progress, local):
    source, goal, league, currency = (report[k] for k in ("source", "goal", "league", "currency"))
    live = source == "live"
    progress("links" if source == "links" else "scan")
    before, slots, rows, warnings = _scan(xml, live or source == "links", goal, budget, currency, local)
    stats = before["stats"]
    active = gear_slots.slots_for(before)
    protected = {s for s, r in before["gear"].items() if s in active and
                 (r.get("rarity") in ("UNIQUE", "RELIC") or r.get("base") == "Unset Ring")}
    available = [s for s in active if s not in locked | protected]
    report["locked"] = sorted(locked-protected)
    locked.update(protected)
    report.update(before=_public_snapshot(before),
                  protected=sorted(protected), coverage=dict.fromkeys(active, 0), charmLimit=before["charmLimit"])
    report["warnings"] = sorted(set(warnings + _mod_warnings(dict(before), "Комплект")))
    _attribute_warnings(stats, "Комплект", report["warnings"])
    if source == "links":
        _searches(db, sid, report, before, rows, locked)
        report["status"] = "links" if report["searches"] else "locked" if not available else "empty"
        return
    if source != "manual":
        report["inactive"] = [s for s in available if s.startswith("Weapon") and s not in slots
                              and not (s == "Weapon 2" and before.get("openOffhand"))]
    if (before.get("disabled") or any(k not in stats or "Missing"+k not in stats for k in RESISTS)
            or any(k not in stats for k in ("TotalEHP", "TotalDPS"))):
        report["status"] = "import"
        if before.get("disabled"):
            report["reasons"] = ["Основное умение сменилось или недоступно."]
        return
    # Use the same raw comparison as full trials. Keep the three worker
    # batches for inspection, previews and trials, even for an attribute
    # deficit which can be repaired by the finished set.
    raw = opt._benchmark_notices(dict(before, warnings=warnings), repair_attributes=True)
    if not stable_warnings(raw, raw, replaced=set()):
        report.update(status="import", provisional=True)
        return
    adaptive = adaptive_plan(db, sid, xml, before)
    required = _next_rank(adaptive, before["level"])
    rank = _rank_goal(adaptive, before["level"], required)
    priority = Priority(stats, goal, rank, budget, equipment=before)
    report.update(rankGoal=rank, repair=priority.repair)
    if goal == "resists" and not any(gaps(stats)) and not priority.repair:
        report["status"] = "capped"
        return
    if goal == "attributes" and not any(priority.attr):
        report["status"] = "enough"
        return
    if not available:
        report["status"] = "locked"
        return
    exact, pool = {}, []
    if live:
        try:
            pool, exact = gear_offers.fetch(db, sid, trader, rows, priority, report, league,
                                           before["level"], float(budget), currency, locked, progress)
            if not pool:
                report.update(status="empty")
                return
        except (pob_trader.TraderUnavailable, OSError) as exc:
            state = str(exc) if isinstance(exc, pob_trader.TraderUnavailable) else "failed"
            report.update(status="trader", traderState=state)
            return
    if report["source"] == "targets":
        priority.filters_only = True
        size = min(size, int(budget/gear_offers.quantum(budget, currency)))
        pool = [dict(item, key=i) for i, item in enumerate(targets(
            db, sid, before, slots, adaptive.get("focus"), required, rank, complementary=True, locked=locked))]
    elif source == "manual":
        pool = gear_offers.placements(manual, available)
    if source == "manual":
        report["overBudget"] = [i["index"] for i in manual if opt._cost(i["cost"]) > budget]
        report["skipped"] = sorted({i["index"] for i in manual}-set(report["overBudget"]))
    pool = [dict(i, price=opt._cost(i.get("cost", 0))) for i in pool
            if i["slot"] not in locked and opt._cost(i.get("cost", 0)) <= budget]
    report["screened"] = len({i["key"] for i in pool})
    if not pool:
        report["status"] = "empty"
        return
    progress("preview", report["screened"])
    with nullcontext(local) if local else upgrade_session() as batch:
        items = _preview(xml, pool, before, batch)
        report["coverage"].update(Counter(i["slot"] for i in items))
        if source == "manual":
            report["skipped"] = sorted(set(report["skipped"])-{i["index"] for i in items})
            if size > 1:
                report["pairFloor"] = _pair_floor(items, budget)
        if not items:
            report["status"] = "unsafe"
            return
        progress("combine", len(items))
        plans, counts = shortlist(items, budget, priority, size)
        report.update(counts)
        trials = Trials(xml, items, before, priority, required, report, progress, max_changes=size, initial=slots)
        trials.run([p["ids"] for p in plans], batch)
    return trials, exact
