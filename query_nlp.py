"""Normalize bakery language and resolve short, context-dependent questions."""

import re
import unicodedata


PHRASES = (
    (r"\b(?:what time do you (?:close|open)|when do you (?:close|open)|business hours|store hours|closing time)\b", "opening hours"),
    (r"\b(?:how far (?:ahead|in advance)|how early|how much notice|lead time)\b", "order deadlines"),
    (r"\b(?:place (?:an?|my) order|order ahead|pre[ -]order|reserve)\b", "preorder"),
    (r"\b(?:drop (?:it|them|my order) off|bring (?:it|them|my order) to me|drop[ -]off)\b", "delivery"),
    (r"\b(?:pick up|collect(?:ion)?)\b", "pickup"),
    (r"\b(?:friend|family member|someone else)\b(?=[^.!?]{0,35}\bpickup\b)", "someone else"),
    (r"\b(?:get my money back|reimburse(?:ment)?)\b", "refund"),
    (r"\b(?:walk[ -]ins?|(?:(?:show up|come in|stop by) )?without (?:a )?preorder)\b", "walk-in availability"),
    (r"\b(?:how many (?:does it|do they) feed|feed|feeds|servings?|portions?)\b", "serves"),
    (r"\b(?:birthday|party|celebration) cakes?\b", "celebration cake"),
    (r"\b(?:write (?:a |the )?(?:name|message)|cake wording|personalized message)\b", "inscription"),
    (r"\b(?:keep fresh|stay fresh|shelf life|store it)\b", "storage"),
    (r"\b(?:plant[ -]based|without animal products)\b", "vegan"),
    (r"\b(?:coeliac|celiac)\b", "gluten free"),
    (r"\b(?:gift voucher|gift certificate)\b", "gift card"),
    (r"\b(?:costs?|priced|prices?)\b", "pricing"),
    (r"\bhow much\b(?!\s+notice)", "pricing"),
    (r"\bcrois{1,2}ants?\b", "croissant"),
    (r"\b(?:choc|choclate)\b", "chocolate"),
    (r"\b(?:customisted|customi[sz](?:ed|e|ation)|personalised|personalized)\b", "custom"),
)
NORMALIZATIONS = [(re.compile(pattern), replacement) for pattern, replacement in PHRASES]
PRODUCT = re.compile(
    r"\b(?:(?:dark chocolate|vanilla bean|celebration) cake|(?:[68][ -]inch )?cake|"
    r"(?:butter|chocolate|almond) croissant|croissant|"
    r"(?:country )?sourdough|(?:rosemary sea[ -]salt )?focaccia|(?:seeded )?rye|"
    r"(?:brown butter chocolate chip|tahini chocolate chip|tahini|oatmeal raisin) cookie|cookie|"
    r"(?:french )?baguette|(?:blueberry )?muffin|"
    r"(?:raspberry jam )?scone|(?:cardamom )?bun|pastry box|pastry|bread|gift card)s?\b"
)
REFERENCE = re.compile(r"\b(?:it|they|them|that (?:one|item)|those|this (?:one|item))\b")
SHORT_QUESTION = re.compile(
    r"(?:and )?(?:pricing|(?:and )?prices?|ingredients|allergens?|storage|serves|vegan|gluten free|"
    r"what about (?:pricing|storage|ingredients|allergens?))(?: please)?"
)

ADD_ON = re.compile(
    r"(?:\s*[,;!?]\s*(?:and\s+|also\s+)?|\s+and\s+|\s+also\s+)"
    r"(?=(?:(?:i (?:also )?(?:want|need|would like)|(?:do|can|could|would) (?:you|u|i)|"
    r"what about|how (?:much|will)|when\b|(?:birthday )?candles?\b)))",
    re.I,
)
ORDER_TOTAL = re.compile(r"\b(?:total\s+(?:cost|price)|(?:cost|price)\s+(?:in total|altogether|for everything)|how much\b.*\b(?:total|altogether|everything))\b", re.I)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    for pattern, replacement in NORMALIZATIONS:
        text = pattern.sub(replacement, text)
    return text


def interpret(question: str, previous: str, earlier: str) -> tuple[str, str]:
    """Return search text and a product reference to supply to the answer model."""
    query = normalize(question)
    if PRODUCT.search(query) or not (
        REFERENCE.search(query) or SHORT_QUESTION.fullmatch(query.strip(" ?!."))
    ):
        return query, ""
    for turn in (previous, earlier):
        products = list(dict.fromkeys(match.group() for match in PRODUCT.finditer(normalize(turn))))
        if len(products) == 1:
            product = products[0]
            return f"{query} {product}", product
        if products:
            break
    return query, ""


def split_requests(question: str) -> list[str]:
    parts = []
    for clause in ADD_ON.split(question):
        clause = clause.strip(" ,;.!?")
        if not clause:
            continue
        if parts and not ORDER_TOTAL.search(clause) and re.match(r"how (?:much|will)\b", clause, re.I) and re.search(
            r"\bcustom\b", normalize(parts[-1])
        ):
            parts[-1] = f"{parts[-1]} {clause}"
        else:
            parts.append(clause)
    return parts or [question]

def split_quote_and_deadline(question: str) -> tuple[str, list[str]] | None:
    """Return the deadline question with its order context, plus other requests."""
    price_question = r"how\s+much\b(?!\s+notice\b)"
    deadline_question = (
        r"when\s+(?:should|do|can|must)\s+(?:i|we)\s+"
        r"(?:order|pre[- ]?order|book)\b"
    )

    if not re.search(price_question, question, re.I):
        return None
    if not re.search(deadline_question, question, re.I):
        return None

    # Make a sentence break before either question visible to split_requests().
    prepared = re.sub(
        rf"\.\s+(?=(?:{price_question}|{deadline_question}))",
        ", ",
        question,
        flags=re.I,
    )

    # Handle "6th Dec how much..." while preserving "and how much...".
    prepared = re.sub(
        rf"(?<=\w)(?<!\band)\s+(?={price_question})",
        ", ",
        prepared,
        flags=re.I,
    )

    clauses = split_requests(prepared)
    if len(clauses) < 3:
        return None

    context, first, second, *remaining = clauses

    # These requests have their own handlers. Keep them on the normal path
    # if they're already part of the opening clause.
    if re.search(r"\b(?:custom|candles?|refunds?)\b", normalize(context)):
        return None

    if re.match(price_question, first, re.I) and re.match(
        deadline_question, second, re.I
    ):
        deadline_clause = second
    elif re.match(deadline_question, first, re.I) and re.match(
        price_question, second, re.I
    ):
        deadline_clause = first
    else:
        return None

    return f"{context} {deadline_clause}", remaining
