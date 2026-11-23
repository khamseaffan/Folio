"""The plan a research run starts from: the sub-questions to answer and how the report will be
organized. One call with no tools; the run goes on without a plan if the reply is empty."""

from collections.abc import Callable

from app.model import Block, Reply, ToolSpec
from app.web import clean

PLAN_CHARS = 6000

PLAN_PROMPT = (
    "You plan a piece of web research before it starts. Write 3 to 6 sub-questions that the "
    "research must answer to answer the question well, as a numbered list. Then write one line "
    "on how the report will be organized. Write in the language of the question. Start with "
    "the list, with no preamble."
)


def make_plan(
    complete: Callable[[str, list[Block], tuple[ToolSpec, ...]], Reply],
    question: str,
) -> str:
    reply = complete(PLAN_PROMPT, [Block(role="person", text=question)], ())
    return clean(reply.text).strip()[:PLAN_CHARS]
