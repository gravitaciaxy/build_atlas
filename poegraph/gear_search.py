"""Batch the full product of submitted equipment and optional passive changes."""
from decimal import Decimal
from itertools import chain, islice, product
import math
import secrets
import threading

from . import optimizer as opt


_LIMIT = 10  # bound retained PoB snapshots, never the number of compared sets
_BATCH = 32  # scenario evaluations between cancellation and engine handoff points
_ACTIVE = ("running", "verifying", "stopping")
_BAD = "Проверь поля запроса оптимизации."
_guard = threading.Lock()
_jobs = {}


def _space(items, budget, allow_empty=False):
    """Partition the exact Cartesian product by the text PoB actually receives.

    The engine only sees slot and item, never row number or price. Reuse an
    evaluation only within this run, for identical ordered swaps in the same
    build and both identical encounters. Keep each row's own exact price.
    """
    choices, groups, prices = opt._gear_options(items, allow_empty=allow_empty)
    slots = {choices[g[1]-1]["slot"]: g for g in groups}
    aliases, canonical = {}, {}
    for i, choice in enumerate(choices, 1):
        canonical[i] = aliases.setdefault((choice["slot"], choice["item"]), i)
    total = math.prod(map(len, groups))
    over = 0
    unique = {}
    for selection in product(*groups):
        ids = tuple(i for i in selection if i)
        cost = sum((prices[i] for i in ids), Decimal(0))
        if cost > budget:
            over += 1
            continue
        signature = tuple(canonical[i] for i in ids)
        unique.setdefault(signature, []).append((ids, cost))
    return choices, unique, dict(space=slots, total=total, overBudget=over,
                                 planned=total-over, unique=len(unique))


def _review(rows, originals, objective, minima, strict, move=None, limit=None):
    """Separate known constraint violations from missing or unreliable evidence."""
    reasons, warnings = [], []
    uncertain = False
    for index, (row, base) in enumerate(zip(rows, originals, strict=True)):
        label = ("Второй бой · " if index else "Экспорт · ") if len(rows) > 1 else ""
        issues = opt._problems(row, base, objective, minima, strict)
        if row.get("error"):
            # Even a slot error can depend on the order in which PoB applies
            # replacements. Do not claim that all such sets are impossible.
            # A node that cannot be taken after the requested refund is
            # a known impossible move, as opposed to a failed gear import.
            uncertain |= not (move and move.get("refund") and row["error"] == "passive")
        else:
            fixed = opt.optimizer_tree.verify({"tree": move} if move else {}, base, row,
                                              base["passives"]["spent"] if limit is None else limit)
            if any(row.get(k) != base.get(k) for k in ("mainGroup", "groupSkill", "className", "ascendancy")):
                fixed.append("Изменилась группа умения или класс.")
            issues.extend(fixed)
            if (fixed or row["crosscheck"]["failed"] or objective in row["crosscheck"]["skipped"]
                    or any(k not in row["stats"] for k in (objective, *minima))
                    or any(row.get(k) != base.get(k) for k in ("level", "enemyLevel", "enemy", "weaponSet"))):
                uncertain = True
        reasons.extend(label + issue for issue in issues)
        warnings.extend(label + warning for warning in row.get("warnings", []))
    return list(dict.fromkeys(reasons)), list(dict.fromkeys(warnings)), uncertain


class _Ranking:
    def __init__(self):
        self.best = []
        self.rejected = []
        self.counts = dict(evaluated=0, accepted=0, rejectedCount=0, unresolved=0,
                           engineRuns=0, cacheHits=0, warningCount=0)

    def add(self, variants, rows, originals, objective, minima, strict, move=None, limit=None):
        reasons, warnings, uncertain = _review(rows, originals, objective, minima, strict, move, limit)
        details = {"tree": move} if move else {}
        n = len(variants)
        counts = self.counts
        counts["evaluated"] += n
        counts["engineRuns"] += 1
        counts["cacheHits"] += n - 1
        if warnings:
            counts["warningCount"] += n
        if reasons:
            counts["rejectedCount"] += n
            unresolved = uncertain or bool(warnings)
            if unresolved:
                counts["unresolved"] += n
            # Show unscored sets first, then a sample of constraint failures.
            for ids, cost in variants[:_LIMIT]:
                self.rejected.append(dict(ids=list(ids), cost=float(cost), warnings=warnings,
                                          reasons=reasons, unresolved=unresolved, **details))
            self.rejected.sort(key=lambda r: not r["unresolved"])
            del self.rejected[_LIMIT:]
            return
        counts["accepted"] += n
        values = [row["stats"][objective] for row in rows]
        score = min(values)
        for ids, cost in variants:
            path = move.get("path", [move["target"]]) if move else []
            key = (-score, cost, bool(move and "refund" in move), len(path), len(ids), ids,
                   tuple(node["id"] for node in path), move.get("refund", {}).get("id", 0) if move else 0)
            if len(self.best) == _LIMIT and key >= self.best[-1][0]:
                continue
            entry = dict(ids=list(ids), cost=float(cost), warnings=warnings,
                         values=values, score=score, scenarios=rows, **details)
            self.best.append((key, entry))
            self.best.sort(key=lambda pair: pair[0])
            del self.best[_LIMIT:]

    def ranked(self):
        # A lower-ranked candidate cannot dominate any earlier candidate.
        cheapest = Decimal("Infinity")
        for (_, cost, *_), row in self.best:
            row["frontier"] = cost < cheapest
            cheapest = min(cheapest, cost)
            yield row


class _Cancelled(Exception):
    pass


class _Job:
    def __init__(self, engine, space, scenarios):
        self.engine = engine
        self.stop = threading.Event()
        self.started = False
        self.status = dict(space, **_Ranking().counts, id=secrets.token_urlsafe(18), state="running",
                           scenarios=scenarios, retries=0, complete=False, optimal=False, result=None, error="")

    def _check(self):
        if self.stop.is_set():
            raise _Cancelled

    def run(self, *args, **kwargs):
        # Reserve the shared engine for one worker only, including each of
        # the two independent checks of the winner. Yield to interactive jobs.
        if self.started and self.stop.wait(0.35):
            raise _Cancelled
        self.started = True
        while not self.engine.acquire(timeout=0.1):
            self._check()
        try:
            self._check()
            return opt._run(*args, **kwargs, cancel=self.stop)
        finally:
            self.engine.release()

    def search(self, xml, other, choices, unique, objective, minima, strict, enemy, tree=None):
        ranking = _Ranking()
        moves = [None]
        if tree:
            snapshot = self.run(xml, b"", [], [{"ids": []}], scan=tree.get("depth", 1))[0][0]
            moves = opt.optimizer_tree.search_moves(tree, snapshot)
            with _guard:
                self._check()
                self.status["trees"] = len(moves)
                for key in ("total", "overBudget", "planned", "unique"):
                    self.status[key] *= len(moves)
        # Do not materialise the potentially large Cartesian product.
        batches = ((move, variants) for move in moves for variants in unique.values())
        size = min(_BATCH, opt.MAX_EVALUATIONS) // self.status["scenarios"]
        originals = None
        while batch := list(islice(batches, size)):
            # product() yields all zeroes first. Prepend the saved original
            # logically when scoring subsequent batches, never their first row.
            plans = [{"ids": list(variants[0][0]), **({"tree": move} if move else {})}
                     for move, variants in batch]
            try:
                rows = self.run(xml, other, choices, plans)
            except opt._BatchTimeout:
                if len(batch) == 1:
                    raise
                size = max(1, len(batch) // 2)
                batches = chain(batch, batches)
                with _guard:
                    self._check()
                    self.status["retries"] += 1
                continue
            if originals is None:
                originals = rows[0]
                if (plans[0]["ids"] or any(s.get("error") for s in originals)
                        or other and originals[1].get("enemy") != enemy):
                    raise ValueError("Не удалось воспроизвести условия боя в PoB.")
            for (move, variants), scenarios in zip(batch, rows, strict=True):
                ranking.add(variants, scenarios, originals, objective, minima, strict, move,
                            tree["limit"] if tree else None)
            with _guard:
                self.status.update(ranking.counts)
                self._check()
        s = self.status
        if not (s["total"] == s["overBudget"] + s["evaluated"] and
                s["planned"] == s["evaluated"] == s["accepted"] + s["rejectedCount"] and
                s["evaluated"] == s["engineRuns"] + s["cacheHits"] and s["unique"] == s["engineRuns"]):
            raise RuntimeError("PoB вернул неполные данные. Результат отклонён.")
        with _guard:
            self._check()
            s.update(complete=True, state="verifying")
        ranked = list(ranking.ranked())
        report = {key: value for key, value in s.items() if key not in ("id", "state", "error", "result")}
        report.update(objective=objective, original=originals, rejected=ranking.rejected, ranked=ranked,
                      verified=False, strict=strict)
        if ranked:
            report.update(opt._confirm(xml, other, choices, ranked[0], enemy, run=self.run))
            report["optimal"] = report["verified"] and not s["unresolved"] and not s["warningCount"]
        return report

    def worker(self, *args):
        report, error = None, ""
        try:
            report = self.search(*args)
        except _Cancelled:
            pass
        except (ValueError, RuntimeError) as exc:
            error = str(exc)
        except Exception:
            # Never include the request, a traceback or local filenames in status.
            error = "PoB не завершил проверку комплектов. Проверь экспорт и локальный движок."
        with _guard:
            if self.stop.is_set():
                self.status.update(state="cancelled")
            elif report is None:
                self.status.update(state="failed", error=error)
            else:
                self.status.update(state="done", result=report, optimal=report["optimal"])


def _start(request, engine):
    if not isinstance(request, dict) or set(request) - {
            "build", "items", "budget", "minima", "objective", "enemy", "strict", "tree"}:
        raise ValueError(_BAD)
    xml, objective, minima, strict, enemy = opt._settings(request)
    other = opt._alternative(xml, enemy)
    tree = request.get("tree")
    if tree is not None:
        if (not isinstance(tree, dict) or set(tree) - {"mode", "limit", "target", "refund", "depth"}
                or tree.get("mode") not in ("add", "swap") or type(tree.get("limit")) is not int
                or any(type(tree[k]) is not int for k in ("target", "refund", "depth") if k in tree)
                or not 1 <= tree.get("depth", 1) <= (6 if tree["mode"] == "add" else 1)
                or "refund" in tree and tree["mode"] != "swap"):
            raise ValueError(_BAD)
    choices, unique, space = _space(request.get("items"), opt._cost(request.get("budget")), bool(tree))
    if tree:
        space["trees"] = 0
    job = _Job(engine, space, 1 + bool(other))
    thread = threading.Thread(target=job.worker, daemon=True, name="gear-search",
                              args=(xml, other, choices, unique, objective, minima, strict, enemy, tree))
    thread.start()
    return job


def gear_search(payload, engine):
    """One running search per local server. Poll or stop with its opaque ID."""
    if not isinstance(payload, dict):
        raise ValueError(_BAD)
    action = payload.get("action")
    with _guard:
        if action == "start" and set(payload) == {"action", "request"}:
            if any(job.status["state"] in _ACTIVE for job in _jobs.values()):
                raise RuntimeError("PoB занят другим расчётом. Повтори через несколько секунд.")
            job = _start(payload["request"], engine)
            # Retain a small number of final results for another tab's last poll.
            while len(_jobs) >= 3:
                del _jobs[next(iter(_jobs))]
            _jobs[job.status["id"]] = job
        elif action in ("status", "cancel") and set(payload) == {"action", "id"}:
            token = payload["id"]
            if not isinstance(token, str) or token not in _jobs:
                raise ValueError("Расчёт не найден. Запусти подбор заново.")
            job = _jobs[token]
            if action == "cancel" and job.status["state"] in _ACTIVE:
                job.stop.set()
                job.status["state"] = "stopping"
        else:
            raise ValueError(_BAD)
        return dict(job.status)
