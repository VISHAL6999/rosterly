"""Maximum coverage, then minimum preference cost using residual network matching."""

from .time_windows import window, available_window, off_during
from datetime import date, timedelta

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# Tech Runner work is done by L1 staff: employee files never list Tech Runner,
# so the scheduler picks which L1s fill Tech Runner positions (company rule, 3.3).
# Vehicle Operators who are not needed for VO positions can work FDS and L1
# Site Coordinator positions too (3.6, 3.7), and Tech Runner as a last resort.
# With no Vehicle Cleaner free, an L1 works as VC and an L2 (a spare VO first)
# takes the L1 position (3.8).
# VO positions still go to VOs first: substitutes cost more than real skills.
ROLE_FILLED_BY = {
    "L1": ("L2 VO", "L2 FDS"),
    "Tech Runner": ("L1", "L2 VO"),
    "Vehicle Cleaner": ("L1",),
    "L2 FDS": ("L2 VO",),
}
# Extra cost for each substitution, in steps larger than any preference gap. A VO as Tech
# Runner costs more than an L1 moving to Tech Runner plus a VO taking the
# L1 position, so the scheduler only uses VO Tech Runners when short of people.
SUBSTITUTE_COST = {
    ("L1", "Tech Runner"): 0.5,
    ("L2 VO", "L2 FDS"): 0.5,
    ("L2 VO", "L1"): 0.75,
    ("L1", "Vehicle Cleaner"): 0.5,
    ("L2 FDS", "L1"): 1.5,
    ("L2 VO", "Tech Runner"): 2.0,
}


def substitute(employee, role):
    """True when the employee fills this role only through ROLE_FILLED_BY."""
    return role not in employee["skills"]


def substitute_cost(employee, role):
    """Substitution steps added when a substitute fills this role."""
    skills = employee["skills"]
    if role in skills:
        return 0
    return min(
        (SUBSTITUTE_COST.get((s, role), 1.0) for s in ROLE_FILLED_BY.get(role, ()) if s in skills),
        default=0,
    )


ROTATION_LIMIT = 4
ROTATION_DAYS = 14


def rotation_cost(duty_counts, employee, role, scale):
    """Fair rotation: stand-in duties (an L1 as Tech Runner or Vehicle Cleaner,
    a VO as SC or FDS...) go first to people who did that duty least in the
    last two weeks. Each earlier time costs half a preference rank, capped,
    and never outweighs who holds the skill."""
    if not duty_counts or not substitute(employee, role):
        return 0
    return min(duty_counts.get((employee["id"], role), 0), ROTATION_LIMIT) * (scale // 2)


def recent_duties(plans, work_date, days=ROTATION_DAYS):
    """(employee, role) -> times worked as a stand-in in the days before work_date."""
    start = (date.fromisoformat(work_date) - timedelta(days=days)).isoformat()
    counts = {}
    for day, plan in plans.items():
        if not isinstance(plan, dict) or not (start <= day < work_date):
            continue
        rows = {s["key"]: s for s in slots_for(plan.get("shifts", []))}
        people = {e["id"]: e for e in plan.get("employees", [])}
        for slot, person in plan.get("assignments", {}).items():
            row, who = rows.get(slot), people.get(person)
            if row and who and substitute(who, row["role"]):
                counts[(person, row["role"])] = counts.get((person, row["role"]), 0) + 1
    return counts


def qualified(employee, role):
    skills = employee["skills"]
    return role in skills or any(s in skills for s in ROLE_FILLED_BY.get(role, ()))


def eligibility_reasons(employee, shift, work_date):
    """Shared hard constraints for the optimizer, manager review and replacements."""
    reasons = []
    if not employee.get("active", True):
        reasons.append("Inactive employee")
    if DAYS[date.fromisoformat(work_date).weekday()] not in employee["days"]:
        reasons.append("Not available on this weekday")
    a, b = window(shift)
    if off_during(employee, work_date, a, b):
        reasons.append("Unavailable on this date")
    if not available_window(employee, a, b):
        reasons.append("Unavailable for the full shift")
    if shift["location"] in employee.get("blocked", []):
        reasons.append("Restricted location")
    if not qualified(employee, shift["role"]):
        reasons.append("Missing required skill")
    return reasons


def eligible(employee, shift, work_date):
    return not eligibility_reasons(employee, shift, work_date)


def slots_for(shifts):
    return [
        dict(shift, key=f"{shift['id']}:{index}")
        for shift in shifts
        for index in range(shift["need"])
    ]


def generate(
    employees,
    shifts,
    work_date,
    history=(),
    *,
    assignment_cost=None,
    position_cost=None,
    assignment_allowed=None,
    duty_counts=None,
):
    """One shift per person per day; maximize filled slots before preferences.

    Past approved assignments act as a secondary workload tie-breaker.
    Location preferences use stable location IDs, not display names.

    Solved as a min-cost max-flow with the primal-dual method: Dijkstra with
    potentials finds the current shortest augmenting distance, then a blocking
    flow pushes every augmenting path of that cost at once. Costs take only a
    handful of distinct values, so a company-wide day with thousands of
    positions needs few phases instead of one Bellman-Ford pass per position.
    """
    import heapq

    slots = slots_for(shifts)
    size = len(slots) + len(employees) + 2
    source, sink = size - 2, size - 1
    graph = [[] for _ in range(size)]

    def edge(a, b, cost):
        graph[a].append([b, 1, cost, len(graph[b])])
        graph[b].append([a, 0, -cost, len(graph[a]) - 1])

    counts = {}
    for h in history:
        if h["date"] < work_date:
            for identity in h["assignments"].values():
                counts[identity] = counts.get(identity, 0) + 1
    workload = {e["id"]: counts.get(e["id"], 0) for e in employees}
    # A preference rank always outweighs all possible workload tie-breakers.
    scale = (sum(workload.values()) + 1) * (len(slots) + 1)
    # A substitution step outweighs any preference difference, so people who
    # hold the skill are always used before substitutes.
    step = 2 * scale * (max((len(e.get("prefs", [])) for e in employees), default=0) + 2)

    # Hard constraints depend only on a few fields of the employee and the
    # shift, so evaluate each distinct combination once.
    def person_signature(e):
        return (
            e.get("active", True),
            tuple(e["days"]),
            e["start"],
            e["end"],
            e.get("start_day", 0),
            e.get("end_day", 0),
            tuple(e.get("off", [])),
            tuple(e.get("blocked", [])),
            tuple(e["skills"]),
        )

    def shift_signature(s):
        return (
            s["location"],
            s["role"],
            s["start"],
            s["end"],
            s.get("start_day", 0),
            s.get("end_day", 0),
        )

    people_signatures = [person_signature(e) for e in employees]
    hard = {}
    by_signature = {}
    for j, signature in enumerate(people_signatures):
        by_signature.setdefault(signature, []).append(j)
    pair_cache = {}
    for i, slot in enumerate(slots):
        edge(source, i, position_cost(slot) if position_cost else 0)
        shift_key = shift_signature(slot)
        for signature, members in by_signature.items():
            ok = hard.get((signature, shift_key))
            if ok is None:
                ok = hard[(signature, shift_key)] = eligible(
                    employees[members[0]], slot, work_date
                )
            if not ok:
                continue
            for j in members:
                employee = employees[j]
                cached = pair_cache.get((j, slot["id"]))
                if cached is None:
                    if assignment_allowed and not assignment_allowed(employee, slot):
                        cached = False
                    elif assignment_cost:
                        cached = (assignment_cost(employee, slot),)
                    else:
                        prefs = employee.get("prefs", [])
                        rank = (
                            prefs.index(slot["location"])
                            if slot["location"] in prefs
                            else len(prefs) + 1
                        )
                        cached = (
                            rank * scale
                            + workload[employee["id"]]
                            + int(step * substitute_cost(employee, slot["role"]))
                            + rotation_cost(duty_counts, employee, slot["role"], scale),
                        )
                    pair_cache[(j, slot["id"])] = cached
                if cached is not False:
                    edge(i, len(slots) + j, cached[0])
    for j in range(len(employees)):
        edge(len(slots) + j, sink, 0)

    # Initial potentials: the network is layered (source, slots, people, sink),
    # so exact shortest distances follow in one pass despite negative costs.
    inf = float("inf")
    potential = [inf] * size
    potential[source] = 0
    for b, capacity, cost, _ in graph[source]:
        if capacity:
            potential[b] = min(potential[b], cost)
    for i in range(len(slots)):
        if potential[i] == inf:
            continue
        for b, capacity, cost, _ in graph[i]:
            if capacity and b != source:
                potential[b] = min(potential[b], potential[i] + cost)
    for j in range(len(slots), len(slots) + len(employees)):
        if potential[j] < inf:
            potential[sink] = min(potential[sink], potential[j])
    if potential[sink] == inf:
        return {}
    for node in range(size):
        if potential[node] == inf:
            potential[node] = potential[sink]

    while True:
        distance = [inf] * size
        distance[source] = 0
        heap = [(0, source)]
        while heap:
            d, a = heapq.heappop(heap)
            if d > distance[a]:
                continue
            pa = potential[a]
            for b, capacity, cost, _ in graph[a]:
                if capacity:
                    nd = d + cost + pa - potential[b]
                    if nd < distance[b]:
                        distance[b] = nd
                        heapq.heappush(heap, (nd, b))
        limit = distance[sink]
        if limit == inf:
            break
        for node in range(size):
            potential[node] += min(distance[node], limit)
        # Blocking flow over zero reduced-cost residual edges (all shortest).
        while True:
            level = [-1] * size
            level[source] = 0
            queue = [source]
            for a in queue:
                pa = potential[a]
                for b, capacity, cost, _ in graph[a]:
                    if capacity and level[b] < 0 and cost + pa - potential[b] == 0:
                        level[b] = level[a] + 1
                        queue.append(b)
            if level[sink] < 0:
                break
            pointer = [0] * size
            pushed = False
            while True:
                path = []
                node = source
                while node != sink:
                    edges = graph[node]
                    advanced = False
                    while pointer[node] < len(edges):
                        b, capacity, cost, _ = edges[pointer[node]]
                        if (
                            capacity
                            and level[b] == level[node] + 1
                            and cost + potential[node] - potential[b] == 0
                        ):
                            path.append((node, pointer[node]))
                            node = b
                            advanced = True
                            break
                        pointer[node] += 1
                    if not advanced:
                        if node == source:
                            break
                        level[node] = -1
                        node, _ = path.pop()
                        pointer[node] += 1
                if node != sink:
                    break
                for a, index in path:
                    item = graph[a][index]
                    item[1] -= 1
                    graph[item[0]][item[3]][1] += 1
                pushed = True
            if not pushed:
                break
    assignments = {}
    for i, slot in enumerate(slots):
        for target, capacity, _, _ in graph[i]:
            if len(slots) <= target < len(slots) + len(employees) and not capacity:
                assignments[slot["key"]] = employees[target - len(slots)]["id"]
    return assignments


def validate_assignments(employees, shifts, work_date, assignments):
    slots = {s["key"]: s for s in slots_for(shifts)}
    people = {e["id"]: e for e in employees}
    seen = set()
    for key, employee_id in assignments.items():
        if key not in slots or employee_id not in people:
            raise ValueError("An assignment references a missing position or employee.")
        if employee_id in seen:
            raise ValueError("An employee can have only one shift per day.")
        if not eligible(people[employee_id], slots[key], work_date):
            raise ValueError(
                "Assignment conflicts with availability, skills, or restrictions."
            )
        seen.add(employee_id)


def schedule_review(state, work_date):
    """Explain current fit, without inventing a causal explanation for manual assignments."""
    from collections import Counter

    work_date = date.fromisoformat(work_date).isoformat()
    plan = state["plans"].get(work_date)
    if not plan or not plan.get("generated"):
        raise ValueError("Generate a schedule before reviewing assignments.")
    approved = plan["status"] == "approved"
    people = plan["employees"] if approved else state["employees"]
    places = plan["locations"] if approved else state["locations"]
    labels = {place["id"]: place["name"] for place in places}
    by_id = {employee["id"]: employee for employee in people}
    used = set(plan["assignments"].values())
    workload = {
        e["id"]: sum(
            list(p["assignments"].values()).count(e["id"])
            for day, p in state["plans"].items()
            if day < work_date and p["status"] == "approved"
        )
        for e in people
    }

    def fit(employee, shift):
        preferences = employee.get("prefs", [])
        rank = (
            preferences.index(shift["location"]) + 1
            if shift["location"] in preferences
            else None
        )
        return dict(
            id=employee["id"],
            name=employee["name"],
            title=employee.get("title", ""),
            stands_in=substitute(employee, shift["role"]),
            preference_rank=rank,
            previous_approved_assignments=workload[employee["id"]],
            checks=[
                "Required skill present",
                "Available for full shift",
                "Weekday and date available",
                "Location permitted",
            ],
        )

    away = {  # approved vacation / time off is never offered as a replacement
        t["employee"] for t in state.get("time_off", []) if t["start"] <= work_date <= t["end"]
    }
    report = []
    for shift in plan["shifts"]:
        qualified = [e for e in people if eligible(e, shift, work_date)]
        available = [e for e in qualified if e["id"] not in used and e["id"] not in away]
        # Live replacements: real skill holders first, then substitutes, then
        # location preference and fewer earlier assignments.
        available.sort(
            key=lambda e: (
                substitute_cost(e, shift["role"]),
                (
                    e.get("prefs", []).index(shift["location"])
                    if shift["location"] in e.get("prefs", [])
                    else len(e.get("prefs", [])) + 1
                ),
                workload[e["id"]],
                e["name"].casefold(),
                e["id"],
            )
        )
        assignments = []
        for slot in slots_for([shift]):
            person = by_id.get(plan["assignments"].get(slot["key"]))
            if person:
                assignments.append(dict(slot=slot["key"], **fit(person, shift)))
        counts = Counter(
            reason
            for e in people
            for reason in eligibility_reasons(e, shift, work_date)
        )
        report.append(
            dict(
                id=shift["id"],
                zone=shift.get("zone", ""),
                task=shift.get("task", ""),
                location=labels.get(shift["location"], "Removed location"),
                name=shift["name"],
                role=shift["role"],
                start=shift["start"],
                end=shift["end"],
                need=shift["need"],
                filled=len(assignments),
                open=shift["need"] - len(assignments),
                eligible=len(qualified),
                available=len(available),
                exclusion_counts=dict(counts),
                assignments=assignments,
                candidates=[fit(e, shift) for e in available[:10]],
                gap_explanation=(
                    "Eligible unassigned employees are available. Fill the position or regenerate."
                    if available
                    else (
                        "Qualified employees are already assigned elsewhere. Filling this gap may require moving other assignments."
                        if qualified
                        else "No employee currently meets all requirements for this shift."
                    )
                ),
            )
        )
    return dict(
        date=work_date,
        version=state["version"],
        status=plan["status"],
        shifts=report,
        coverage=plan.get("coverage"),
    )
