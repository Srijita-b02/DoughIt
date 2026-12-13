import re
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from cake_dates import is_item_reply, order_deadline, pickup_timing
from query_nlp import ORDER_TOTAL, interpret, normalize, split_requests,split_quote_and_deadline
from quotes import CUSTOM_CAKE, QuoteOptions, QuoteRequest, catalog, dollars, is_price_request, quote_options
from rag import BM25, FALLBACK, OllamaUnavailable, generate_answer

ROOT = Path(__file__).resolve().parent
INDEX = BM25(ROOT / "data")
CATALOG = catalog(INDEX.passages)
app = FastAPI(title="Dough It")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    previous_question: str = Field(default="", max_length=500)
    earlier_question: str = Field(default="", max_length=500)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a question.")
        return value.strip()


class Source(BaseModel):
    title: str
    section: str
    url: str


class ChatReply(BaseModel):
    answer: str
    sources: list[Source]
    order_item_follow_up: bool = False
    quote: QuoteOptions | None = None


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/sources/{filename}/{number}")
def source(filename: str, number: int):
    for passage in INDEX.passages:
        if (passage.filename, passage.number) == (filename, number):
            return PlainTextResponse(f"{passage.title}\n\n{passage.heading}\n\n{passage.body}\n")
    raise HTTPException(404, "Source section not found.")


@app.post("/api/chat", response_model=ChatReply)
def chat(request: ChatRequest):
    options = quote_options(
        request.question, request.previous_question, request.earlier_question,
        [item for item, _ in CATALOG.values()],
    )
    try:
        reply = answer_chat(request)
    except HTTPException as exc:
        if options is None or exc.status_code != 503:
            raise
        reply = ChatReply(answer="Select your items and quantities to calculate a quote.", sources=[])
    if options and reply.answer == FALLBACK:
        reply.answer = "Select your items and quantities to calculate a quote."
    reply.quote = options
    return reply


@app.post("/api/quote", response_model=ChatReply)
def calculate_quote(request: QuoteRequest):
    if request.quantities.keys() - CATALOG.keys():
        raise HTTPException(422, "One of the selected items is no longer on the menu.")
    lines = []
    sources = {}
    subtotal = 0
    for key, quantity in request.quantities.items():
        item, passage = CATALOG[key]
        if item.unit_cents is None:
            lines.append(f"{quantity} × {item.label} · Contact the bakery for a price")
        else:
            cents = item.unit_cents * quantity
            subtotal += cents
            lines.append(f"{quantity} × {item.label} at {dollars(item.unit_cents)} · {dollars(cents)}")
        url = f"/sources/{passage.filename}/{passage.number}"
        sources[url] = Source(title=passage.title, section=passage.heading, url=url)
    if CUSTOM_CAKE in request.quantities:
        if subtotal:
            lines.append(f"\nStandard items subtotal: {dollars(subtotal)}")
        lines.append("Email hello@flourandfable.example with your cake details for the final quote.")
    else:
        lines.append(f"\nTotal: {dollars(subtotal)}")
    return ChatReply(answer="\n".join(lines), sources=list(sources.values()))


def answer_chat(request: ChatRequest) -> ChatReply:
    quote_and_deadline = split_quote_and_deadline(request.question)
    if quote_and_deadline is not None:
        deadline_question, remaining_questions = quote_and_deadline
        deadline = deadline_reply(
            request,
            deadline_question,
            show_bulk_alternative=True,
        )

        if deadline is not None:
            replies = [
                ChatReply(
                    answer="Select your items and quantities to see the total.",
                    sources=[],
                ),
                deadline,
            ]
            replies.extend(
                answer_question(request, question)
                for question in remaining_questions
            )
            return combine_replies(replies)

    clauses = split_requests(request.question)
    if len(clauses) == 1:
        return answer_question(request, request.question)

    cake_context = next(
        (clause for clause in clauses if re.search(r"\bcakes?\b", clause, re.I)),
        "",
    )
    return combine_replies([
        answer_compound_part(request, clause, cake_context)
        for clause in clauses
    ])

def answer_compound_part(
    request: ChatRequest, question: str, cake_context: str = ""
) -> ChatReply:
    try:
        return answer_question(request, question, cake_context)
    except HTTPException as exc:
        if exc.status_code != 503:
            raise

        return ChatReply(
            answer=(
                f'I couldn’t answer “{question.strip()}” because '
                "bakery guide lookup is temporarily unavailable."
            ),
            sources=[],
        )
def combine_replies(replies: list[ChatReply]) -> ChatReply:
    sources = {source.url: source for reply in replies for source in reply.sources}
    return ChatReply(
        answer="\n\n".join(reply.answer for reply in replies),
        sources=list(sources.values()),
        order_item_follow_up=any(reply.order_item_follow_up for reply in replies),
    )


def answer_question(request: ChatRequest, question: str, cake_context: str = "") -> ChatReply:
    previous = cake_context if cake_context and cake_context != question else request.previous_question
    query, product = interpret(question, previous, request.earlier_question)
    custom_guide = next((p for p in INDEX.passages if p.heading == "Custom cake design, ingredients & pricing"), None)
    context = normalize(f"{question} {previous} {request.earlier_question}")
    if custom_guide and ORDER_TOTAL.search(question) and re.search(r"\bcustom\b", context) and re.search(r"\bcakes?\b", context):
        return ChatReply(answer=custom_guide.body.split("\n\n")[-1], sources=[
            Source(title=custom_guide.title, section=custom_guide.heading,
                   url=f"/sources/{custom_guide.filename}/{custom_guide.number}")
        ])
    hours = next((p for p in INDEX.passages if p.heading == "Opening hours & location"), None)
    if hours:
        timing = pickup_timing(question, previous, request.earlier_question, hours.body, date.today())
        if timing:
            return ChatReply(answer=timing, order_item_follow_up=is_item_reply(question), sources=[
                Source(title=hours.title, section=hours.heading, url=f"/sources/{hours.filename}/{hours.number}")
            ])
    if re.search(r"\bcandles?\b", query) and not INDEX.search("candle"):
        return ChatReply(
            answer="The menu doesn’t list birthday candles. Email hello@flourandfable.example to check availability.",
            sources=[],
        )
    if re.search(r"\bcustom\b", query) and re.search(r"\bcakes?\b", query):
        guide = custom_guide
        if guide:
            return ChatReply(answer=guide.body.split("\n\n", 1)[0], sources=[
                Source(title=guide.title, section=guide.heading, url=f"/sources/{guide.filename}/{guide.number}")
            ])

    deadline = deadline_reply(request, question, previous=previous)
    if deadline:
        return deadline
    options = quote_options(
        question, previous, request.earlier_question, [item for item, _ in CATALOG.values()]
    )
    allowed_sections = None
    if options and (options.suggested or options.related):
        price_sections = [CATALOG[item.id][1] for item in options.items]
        if {section.heading for section in price_sections} == {"Pastries"}:
            allowed_sections = {(section.filename, section.number) for section in price_sections}
    passages = INDEX.search(query, allowed_sections=allowed_sections)
    if not passages:
        return ChatReply(answer=FALLBACK, sources=[])
    try:
        answer, ids = generate_answer(question, passages, product, query)
    except OllamaUnavailable as exc:
        raise HTTPException(503, "The local model is unavailable. Start Ollama and make sure qwen2.5:3b is installed, then try again.") from exc
    cited = [passages[i - 1] for i in ids]
    return ChatReply(answer=answer, sources=[
        Source(title=p.title, section=p.heading, url=f"/sources/{p.filename}/{p.number}") for p in cited
    ])


def deadline_reply(
    request: ChatRequest, question: str, *, previous: str | None = None, show_bulk_alternative: bool = False,
) -> ChatReply | None:
    ordering = next((p for p in INDEX.passages if p.filename == "ordering.md" and p.heading == "Order deadlines"), None)
    if not ordering:
        return None
    deadline = order_deadline(
        question, request.previous_question if previous is None else previous, request.earlier_question,
        ordering.body, date.today(), show_bulk_alternative=show_bulk_alternative,
    )
    if not deadline:
        return None
    return ChatReply(answer=deadline, order_item_follow_up=is_item_reply(question), sources=[
        Source(title=ordering.title, section=ordering.heading, url=f"/sources/{ordering.filename}/{ordering.number}")
    ])
