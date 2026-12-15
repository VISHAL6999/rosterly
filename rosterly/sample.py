from datetime import date


def workspace():
    locations = [
        dict(id="loc-central", name="Central Studio", area="Downtown", color="#6475d7"),
        dict(id="loc-river", name="Riverside", area="East district", color="#279c89"),
        dict(
            id="loc-north", name="North Quarter", area="North district", color="#c4914e"
        ),
        dict(id="loc-west", name="West End", area="West district", color="#ad76ba"),
    ]
    names = [
        "Alex Morgan",
        "Priya Shah",
        "Jordan Lee",
        "Sam Rivera",
        "Maya Patel",
        "Noah Williams",
        "Emma Chen",
        "Oliver Brooks",
        "Ava Thompson",
        "Liam Davis",
        "Sofia Garcia",
        "Ethan Wilson",
        "Isabella Brown",
        "Lucas Martin",
        "Amelia Scott",
        "Benjamin Clark",
        "Charlotte Evans",
        "Daniel Kim",
    ]
    employees = [
        dict(
            id=f"emp-{i}",
            name=n,
            title="Team lead" if i % 5 == 0 else "Team member",
            skills=["Team member", "Team lead"] if i % 5 == 0 else ["Team member"],
            days=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            start="07:00",
            end="21:00",
            prefs=[locations[i % 4]["id"], locations[(i + 1) % 4]["id"]],
            blocked=[],
            off=[],
            active=True,
        )
        for i, n in enumerate(names)
    ]
    shifts = [
        dict(
            id=f"shift-{i}",
            location=l["id"],
            name="Day shift",
            start="09:00",
            end="17:00",
            role="Team member",
            need=[4, 4, 3, 3][i],
        )
        for i, l in enumerate(locations)
    ]
    return dict(
        company="Acme Operations",
        sample=True,
        locations=locations,
        employees=employees,
        shifts=shifts,
        plans={},
        activity=[],
        version=0,
    )
