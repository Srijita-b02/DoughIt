import re
from calendar import day_name, month_abbr, month_name
from datetime import date, datetime, timedelta

MONTHS = {
    name.lower(): number
    for names in (month_abbr, month_name)
    for number, name in enumerate(names)
    if number
}
MONTHS["sept"] = 9
MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
DATE_PATTERNS = (
    re.compile(rf"\b{DAY}\s+(?:of\s+)?(?P<month>{MONTH})(?:[ ,]+(?P<year>\d{{4}}))?\b", re.I),
    re.compile(rf"\b(?P<month>{MONTH})\s+{DAY}(?:[ ,]+(?P<year>\d{{4}}))?\b", re.I),
    re.compile(r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})\b"),
)
TIME_PATTERN = re.compile(r"\b(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?m\.?\b|\b([01]\d|2[0-3]):([0-5]\d)\b", re.I)
CAKE = re.compile(r"\bcakes?\b", re.I)
BAKED_GOODS = re.compile(r"\b(?:bread|pastr(?:y|ies)|cookies?|croissants?|buns?|scones?|muffins?|baguettes?|sourdough|focaccia|rye|loaves|loaf)\b", re.I)
ITEM = rf"(?:(?:a|an|the|some|\d+)\s+)?(?:celebration\s+)?(?:{CAKE.pattern}|{BAKED_GOODS.pattern})"
ITEM_REPLY = re.compile(
    rf"(?:actually[,]?\s+)?(?:(?:only|just)\s+)?{ITEM}"
    rf"(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*){ITEM})*"
    r"(?:\s+(?:customi[sz]ed|only|please))?[.!]?",
    re.I,
)


def is_item_reply(question: str) -> bool:
    return ITEM_REPLY.fullmatch(question.strip()) is not None


PICKUP_TIMING = re.compile(
    r"\b(?:when|earliest)\b.*\b(?:receive|pick\s*up|collect|earliest|"
    r"get\s+(?:(?:the|my|our)\s+)?(?:order|cake|it|products?|items?))\b", re.I
)


def pickup_timing(question: str, previous: str, earlier: str, hours: str, today: date) -> str | None:
    if re.search(r"\b(?:refund|cancel\w*|deadline)\b", question, re.I):
        return None
    if not PICKUP_TIMING.search(question) and not (
        is_item_reply(question) and PICKUP_TIMING.search(previous)
    ):
        return None
    match = next(
        (found for turn in (question, previous, earlier) for pattern in DATE_PATTERNS
         if (found := pattern.search(turn))), None
    )
    if not match:
        return "What date do you need to pick up your order?"
    try:
        pickup = resolve_date(match, today)
    except ValueError:
        return "That pickup date is invalid. Please enter a valid date."
    if pickup < today:
        return f"{format_date(pickup)} has passed. What date would you like to pick up?"
    closure = re.search(r"closed (\w+) and (\w+)\.", hours)
    weekdays = {name: index for index, name in enumerate(day_name)}
    if not closure or any(day not in weekdays for day in closure.groups()):
        return None
    closed_days = {weekdays[day] for day in closure.groups()}
    if pickup.weekday() not in closed_days:
        return f"You can request pickup on {format_date(pickup)}. The bakery confirms availability and the pickup time."
    before = after = pickup
    while before.weekday() in closed_days:
        before -= timedelta(days=1)
    while after.weekday() in closed_days:
        after += timedelta(days=1)
    earlier_option = f" For your event, request pickup by {format_date(before)}." if before >= today else ""
    return f"We’re closed on {format_date(pickup)}. The next pickup day is {format_date(after)}.{earlier_option} The bakery needs to confirm availability."


def resolve_date(match: re.Match[str], today: date) -> date:
    month_text = match["month"].lower()
    month = int(month_text) if month_text.isdecimal() else MONTHS[month_text]
    day = int(match["day"])
    if match["year"]:
        return date(int(match["year"]), month, day)
    date(2000, month, day)  # Validate while allowing February 29.
    for year in range(today.year, min(today.year + 9, 10000)):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if candidate >= today:
            return candidate
    raise ValueError("No upcoming date")


def order_deadline(
    question: str, previous: str, earlier: str, policy: str, today: date,
    *, show_bulk_alternative: bool = False,
) -> str | None:
    follow_up = re.fullmatch(r"\s*(?:so\s+)?(?:when(?:\s+exactly)?|(?:exact |what )(?:date|day|time)|what(?:'s| is) the (?:exact )?(?:date|time))[?.!\s]*", question, re.I)
    time_follow_up = TIME_PATTERN.fullmatch(re.sub(r"^at\s+", "", question.strip(), flags=re.I).rstrip("?!."))
    if is_item_reply(question):
        dated_question = earlier if is_item_reply(previous) else previous
        request = f"{dated_question} {question}"
    elif follow_up or time_follow_up:
        request = f"{earlier} {previous}" if is_item_reply(previous) else previous
        if time_follow_up:
            request = f"{request} {question}"
    else:
        request = question
    if not re.search(
        r"\b(?:when|book\w*|pre\s*order\w*|order\w*|deadline|notice)\b", request, re.I
    ) or re.search(r"\b(?:cancel\w*|refund\w*)\b", request, re.I):
        return None

    match = next((found for pattern in DATE_PATTERNS if (found := pattern.search(request))), None)
    if not match:
        return None
    item_context = request if CAKE.search(request) or BAKED_GOODS.search(request) else earlier if follow_up or time_follow_up else previous
    is_cake = bool(CAKE.search(item_context))
    is_baked_goods = bool(BAKED_GOODS.search(item_context))
    if not (is_cake or is_baked_goods):
        return "What are you ordering for that date: a celebration cake, or bread, pastries, or cookies?"
    if is_cake:
        rule = re.search(r"Celebration cakes require at least (\d+) hours", policy)
    else:
        bulk = re.search(r"For orders of (\d+) or more pastries or cookies, allow at least (\d+) hours", policy)
        quantity = re.search(
            r"\b(\d+)\s+(?:(?:butter|chocolate|almond|cardamom|raspberry jam|blueberry|"
            r"brown butter chocolate chip|tahini chocolate chip|oatmeal raisin)\s+)?"
            r"(?:pastr(?:y|ies)|cookies?|croissants?|buns?|scones?|muffins?)\b", item_context, re.I
        )
        rule = re.search(r"Submit bread, pastry, and cookie preorders at least (\d+) hours", policy)
    if not rule:
        return None

    try:
        pickup = resolve_date(match, today)
    except ValueError:
        return "That pickup date is invalid. Please enter a valid date."

    notice = int(rule[1])
    if not is_cake and bulk and quantity and int(quantity[1]) >= int(bulk[1]):
        notice = int(bulk[2])
    bulk_notice = None
    if show_bulk_alternative and not is_cake and bulk and not quantity and re.search(
        r"\b(?:pastr(?:y|ies)|cookies?|croissants?|buns?|scones?|muffins?)\b", item_context, re.I
    ):
        bulk_notice = int(bulk[2])
    order = "both" if is_cake and is_baked_goods else "the cake" if is_cake else "your items"
    if pickup.toordinal() <= (notice + 23) // 24:
        return "Please enter a later pickup date so I can calculate the deadline."
    pickup_time = TIME_PATTERN.search(request, match.end())
    if pickup_time:
        hour, minute, period, hour24, minute24 = pickup_time.groups()
        if period and not 1 <= int(hour) <= 12:
            return "Please enter a valid pickup time, such as 10 a.m. or 14:30."
        hours = int(hour) % 12 + (12 if period.lower() == "p" else 0) if period else int(hour24)
        pickup_at = datetime(pickup.year, pickup.month, pickup.day, hours, int(minute or minute24 or 0))
        deadline = pickup_at - timedelta(hours=notice)
        answer = f"Order {order} by {format_date(deadline)} at {format_time(deadline)}"
        if bulk_notice:
            bulk_deadline = pickup_at - timedelta(hours=bulk_notice)
            answer += f" For {bulk[1]} or more pastries or cookies, order by {format_date(bulk_deadline)} at {format_time(bulk_deadline)}"
        return answer

    deadline = pickup - timedelta(days=notice // 24)
    if notice % 24:
        return f"This order requires at least {notice} hours’ notice. What time would you like to pick up on {format_date(pickup)}?"
    answer = f"Order {order} by {format_date(deadline)}, at the same time of day as pickup."
    if bulk_notice and bulk_notice % 24 == 0:
        bulk_deadline = pickup - timedelta(days=bulk_notice // 24)
        answer += f" For {bulk[1]} or more pastries or cookies, order by {format_date(bulk_deadline)} at the pickup time."
    if follow_up:
        return f"{answer} What time would you like to pick up?"
    return answer


def format_date(value: date) -> str:
    return f"{value:%A, %B} {value.day}, {value.year}"


def format_time(value: datetime) -> str:
    period = "a.m." if value.hour < 12 else "p.m."
    return f"{value.hour % 12 or 12}:{value.minute:02d} {period}"
