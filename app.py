import re
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from cake_dates import is_item_reply, order_deadline, pickup_timing
from query_nlp import interpret, split_requests
from rag import BM25, FALLBACK, OllamaUnavailable, generate_answer

ROOT = Path(__file__).resolve().parent
INDEX = BM25(ROOT / "data")
app = FastAPI(title="Flour & Fable")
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
    clauses = split_requests(request.question)
    if len(clauses) == 1:
        return answer_question(request, request.question)

    cake_context = next((clause for clause in clauses if re.search(r"\bcakes?\b", clause, re.I)), "")
    replies = [answer_question(request, clause, cake_context) for clause in clauses]
    sources = {source.url: source for reply in replies for source in reply.sources}
    return ChatReply(
        answer="\n\n".join(reply.answer for reply in replies),
        sources=list(sources.values()),
        order_item_follow_up=any(reply.order_item_follow_up for reply in replies),
    )


def answer_question(request: ChatRequest, question: str, cake_context: str = "") -> ChatReply:
    query, product = interpret(question, request.previous_question, request.earlier_question)
    hours = next((p for p in INDEX.passages if p.heading == "Opening hours & location"), None)
    if hours:
        timing = pickup_timing(question, request.previous_question, request.earlier_question, hours.body, date.today())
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
        guide = next((p for p in INDEX.passages if p.heading == "Custom cake design, ingredients & pricing"), None)
        if guide:
            return ChatReply(answer=guide.body.split("\n\n", 1)[0], sources=[
                Source(title=guide.title, section=guide.heading, url=f"/sources/{guide.filename}/{guide.number}")
            ])

    ordering = next((p for p in INDEX.passages if p.filename == "ordering.md" and p.heading == "Order deadlines"), None)
    if ordering:
        deadline = order_deadline(
            question, cake_context or request.previous_question, request.earlier_question, ordering.body, date.today()
        )
        if deadline:
            return ChatReply(answer=deadline, order_item_follow_up=is_item_reply(question), sources=[
                Source(title=ordering.title, section=ordering.heading, url=f"/sources/{ordering.filename}/{ordering.number}")
            ])
    passages = INDEX.search(query)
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
