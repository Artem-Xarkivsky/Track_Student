SEMESTER_WEEKS = 21

DAYS = [
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота"
]
DEFAULT_RULES = {
    "lab": (4, 19),
    "practice": (3, 19),
    "lecture": (1, 17)
}

def create_schedule(total, start_week, end_week, weekday):
    """Распределение учётных единиц по неделям."""
    if total is None or total <= 0:
        return []
    if not 1 <= start_week <= end_week <= SEMESTER_WEEKS:
        raise ValueError("Неверный диапазон недель")
    if not 0 <= weekday <= 5:
        raise ValueError("Неверный день недели")
    duration = end_week - start_week + 1
    schedule = []
    for index in range(total):
        week = start_week + index * duration // total
        schedule.append({
            "number": index + 1,
            "week": week,
            "weekday": weekday,
            "day": DAYS[weekday]
        })
    return schedule

def analyze_progress(schedule, statuses, current_week):
    """Анализ состояния активностей."""
    due = [
        item for item in schedule
        if item["week"] <= current_week
    ]
    completed = sum(
        statuses.get(item["number"]) == "completed"
        for item in schedule
    )
    missed = sum(
        statuses.get(item["number"]) == "missed"
        for item in due
    )
    pending_due = sum(
        statuses.get(item["number"], "pending") == "pending"
        for item in due
    )
    return {
        "total": len(schedule),
        "due": len(due),
        "completed": completed,
        "missed": missed,
        "pending_due": pending_due
    }

def generate_recommendation(name, activity_type, stats):
    """Формирование рекомендации по предмету."""
    labels = {
        "lab": "лабораторных работ",
        "lecture": "лекционных отметок",
        "practice": "практических отметок"
    }
    label = labels[activity_type]
    messages = []
    if stats["missed"] > 0:
        messages.append(
            f"{name}: подтверждено пропущенных "
            f"{label} — {stats['missed']}."
        )
    if stats["pending_due"] > 0:
        messages.append(
            f"{name}: {stats['pending_due']} "
            f"{label} не посещены, могут быть долги"
        )
    return messages