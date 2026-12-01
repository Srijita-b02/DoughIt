import re
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field

from query_nlp import normalize
from rag import Passage

PRICE_REQUEST = re.compile(r"\b(?:pricing|price|cost|charges?|quote|total|how much)\b")
CUSTOM_CAKE = "custom-cake"

# Labels and lookup keys identify menu entries. Prices come from the guides.
MENU = (
    ("country-sourdough", "Country sourdough", "Bread", r"Country sourdough is"),
    ("rosemary-focaccia", "Rosemary sea-salt focaccia", "Bread", r"sea-salt focaccia is"),
    ("seeded-rye", "Seeded rye", "Bread", r"Seeded rye is"),
    ("french-baguette", "French baguette", "Bread", r"A French baguette is"),
    ("butter-croissant", "Butter croissant", "Pastries", r"A butter croissant is"),
    ("chocolate-croissant", "Chocolate croissant", "Pastries", r"A chocolate croissant is"),
    ("cardamom-bun", "Cardamom bun", "Pastries", r"A cardamom bun is"),
    ("raspberry-scone", "Raspberry jam scone", "Pastries", r"A raspberry jam scone is"),
    ("almond-croissant", "Almond croissant", "Pastries", r"An almond croissant is"),
    ("blueberry-muffin", "Blueberry muffin", "Pastries", r"A blueberry muffin is"),
    ("brown-butter-cookie", "Brown butter chocolate chip cookie", "Cookies & boxes", r"A brown butter chocolate chip cookie is"),
    ("tahini-cookie", "Tahini chocolate chip cookie", "Cookies & boxes", r"A tahini chocolate chip cookie is"),
    ("oatmeal-raisin-cookie", "Oatmeal raisin cookie", "Cookies & boxes", r"An oatmeal raisin cookie is"),
    ("pastry-box", "Pastry box", "Cookies & boxes", r"The"),
    ("cake-6", "6-inch celebration cake", "Cakes", r"A 6-inch [^.]+? is"),
    ("cake-8", "8-inch celebration cake", "Cakes", r"An 8-inch [^.]+? is"),
)


class QuoteItem(BaseModel):
    id: str
    label: str
    unit_cents: int | None


class QuoteOptions(BaseModel):
    items: list[QuoteItem]
    suggested: list[str]
    related: list[str]


class QuoteRequest(BaseModel):
    quantities: dict[str, Annotated[int, Field(strict=True, ge=1, le=999)]] = Field(min_length=1, max_length=len(MENU) + 1)


def catalog(passages: list[Passage]) -> dict[str, tuple[QuoteItem, Passage]]:
    sections = {p.heading: p for p in passages if p.filename == "menu.md"}
    items = {}
    for key, label, heading, entry in MENU:
        section = sections.get(heading)
        suffix = r" pastry box\b" if key == "pastry-box" else r"\b"
        match = re.search(rf"{entry} \$(\d+(?:\.\d{{2}})?){suffix}", section.body, re.I) if section else None
        if match:
            items[key] = (QuoteItem(id=key, label=label, unit_cents=int(Decimal(match[1]) * 100)), section)
    custom = sections.get("Custom cake design, ingredients & pricing")
    if custom:
        items[CUSTOM_CAKE] = (QuoteItem(id=CUSTOM_CAKE, label="Custom cake", unit_cents=None), custom)
    return items


def quote_options(question: str, previous: str, earlier: str, items: list[QuoteItem]) -> QuoteOptions | None:
    query = normalize(question)
    if not is_price_request(query):
        return None
    suggestions = []
    related = []
    for turn in (query, normalize(previous), normalize(earlier)):
        groups = set()
        if re.search(r"\b(?:pastr(?:y|ies)|croissants?|muffins?)\b", turn):
            groups.add("Pastries")
        if re.search(r"\bcookies?\b", turn):
            groups.add("Cookies & boxes")
        if re.search(r"\b(?:bread|loaves|loaf|baguettes?)\b", turn):
            groups.add("Bread")
        if re.search(r"\bcakes?\b", turn):
            groups.add("Cakes")
        for item in items:
            if item.id == CUSTOM_CAKE:
                matched = re.search(r"\bcakes?\b", turn) and re.search(r"\b(?:custom|wedding)\b", turn)
            elif item.id in {"cake-6", "cake-8"}:
                matched = re.search(rf"\b{item.id[-1]}[ -]inch\b", turn) and re.search(r"\bcakes?\b", turn)
            else:
                plural = "(?:es)?" if item.id == "pastry-box" else "s?"
                matched = re.search(rf"\b{re.escape(normalize(item.label))}{plural}\b", turn)
            if matched:
                suggestions.append(item.id)
        named_groups = {group for key, _, group, _ in MENU if key in suggestions}
        if CUSTOM_CAKE in suggestions:
            named_groups.add("Cakes")
        related = [key for key, _, group, _ in MENU if group in groups - named_groups and key != "pastry-box"]
        if suggestions or related:
            allowed = set(suggestions) | set(related)
            return QuoteOptions(
                items=[item for item in items if item.id in allowed],
                suggested=suggestions,
                related=related,
            )
    return QuoteOptions(items=items, suggested=suggestions, related=related)


def is_price_request(question: str) -> bool:
    return bool(PRICE_REQUEST.search(normalize(question))) and not re.search(r"\brefunds?\b", question, re.I)


def dollars(cents: int) -> str:
    return f"${cents // 100:,}.{cents % 100:02d}"
