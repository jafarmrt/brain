"""Add fine-grained targets up to the level a page asks for.

Targets are often entered only at the finest level (month × unit × product
group × agent). A page that shows the company, or a whole year, then needs
their sum, without counting anything twice when targets also exist at coarser
or overlapping levels:

* A coarser target is the total for its scope; finer ones inside it are parts
  of it and are not added on top.
* Of two sets that overlap (all units, all product groups) only one is used,
  in the order of Target.DIMENSIONS.
"""

from collections import defaultdict

from .models import Target

DIMENSIONS = Target.DIMENSIONS


def scope_of(target):
    """{dimension: value} for the dimensions this target is set on."""
    values = {"target_unit": target.target_unit_id, "product_group": target.product_group_id,
              "org": target.org, "agent": target.agent_id}
    return {d: v for d, v in values.items() if v}


class Cover:
    """Targets that do not overlap each other."""

    def __init__(self):
        self._by_dims = defaultdict(set)
        self._projections = {}  # {(dims, common dims): chosen scopes reduced to the common dims}
        self.targets = []

    def overlaps(self, scope):
        """Whether some sale could belong both to `scope` and to a chosen target."""
        for dims, chosen in self._by_dims.items():
            common = tuple(d for d in dims if d in scope)
            if (dims, common) not in self._projections:
                self._projections[dims, common] = {
                    tuple(value for d, value in zip(dims, key) if d in common) for key in chosen
                }
            if tuple(scope[d] for d in common) in self._projections[dims, common]:
                return True
        return False

    def add(self, target, scope):
        dims = tuple(d for d in DIMENSIONS if d in scope)
        self._by_dims[dims].add(tuple(scope[d] for d in dims))
        self._projections.clear()
        self.targets.append(target)


def cover(items, base=None):
    """The largest-first selection of non-overlapping (target, scope) pairs.

    base: a Cover whose scopes are already taken; its targets are not returned.
    """
    chosen = Cover()
    # Targets of one level never overlap (their scopes are unique), so only
    # check across levels.
    by_dims = defaultdict(list)
    for target, scope in items:
        by_dims[tuple(d for d in DIMENSIONS if d in scope)].append((target, scope))
    for dims in sorted(by_dims, key=lambda d: (len(d), [DIMENSIONS.index(x) for x in d])):
        free = [
            (target, scope) for target, scope in by_dims[dims]
            if not chosen.overlaps(scope) and not (base and base.overlaps(scope))
        ]
        for target, scope in free:
            chosen.add(target, scope)
    return chosen


class Rollup:
    """Targets of one year, added up on demand."""

    def __init__(self, targets):
        self.items = [(t, scope_of(t)) for t in targets]
        self.months = {t.month for t, _ in self.items if t.month}

    def scopes(self, dims, month=None):
        """Every combination of `dims` that has a target of its own or finer ones."""
        found = {}
        for target, scope in self.items:
            if all(d in scope for d in dims) and (month is None or target.month == month):
                found.setdefault(tuple(scope[d] for d in dims), target)
        return found

    def _inside(self, wanted, field, month):
        return [
            (t, s) for t, s in self.items
            if t.month == month and getattr(t, field) is not None and all(s.get(d) == v for d, v in wanted.items())
        ]

    def value(self, wanted, field, month=None, usable=lambda target: True):
        """(sum, number of targets, {month: sum} or None) for a scope, or None.

        month=None asks for the whole year: annual targets first, then the
        monthly ones for whatever the annual ones leave open. Monthly targets
        make a year only when all twelve months have been entered.
        """
        def inside(m):
            return [(t, s) for t, s in self._inside(wanted, field, m) if usable(t)]

        chosen = cover(inside(month))
        targets, by_month = list(chosen.targets), None
        if month is None and len(self.months) == 12:
            monthly = {m: cover(inside(m), base=chosen).targets for m in range(1, 13)}
            if not targets and any(monthly.values()):
                by_month = {m: sum(getattr(t, field) for t in part) for m, part in monthly.items()}
            for part in monthly.values():
                targets += part
        if not targets:
            return None
        return sum(getattr(t, field) for t in targets), len(targets), by_month
