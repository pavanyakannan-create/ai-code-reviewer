import os
from typing import TypedDict

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph

load_dotenv()

class ReviewState(TypedDict):
    code: str
    language: str
    style_review: str
    bug_review: str
    security_review: str
    summary: str

llm = ChatGroq(model="openai/gpt-oss-120b", api_key=os.getenv("GROQ_API_KEY"))

CONCISE_INSTRUCTION = (
    "Be concise. Use short headings and 1-2 lines per point. "
    "Skip a section entirely if there's nothing meaningful to say. "
    "Do not include code refactors or long explanations — just the key points."
)

def review_style(state: ReviewState) -> ReviewState:
    prompt = (
        f"Review this {state['language']} code for style and readability issues only. "
        f"{CONCISE_INSTRUCTION}\n\n{state['code']}"
    )
    response = llm.invoke(prompt)
    return {"style_review": response.content}

def review_bugs(state: ReviewState) -> ReviewState:
    prompt = (
        f"Review this {state['language']} code for potential bugs and logic errors only. "
        f"{CONCISE_INSTRUCTION}\n\n{state['code']}"
    )
    response = llm.invoke(prompt)
    return {"bug_review": response.content}

def review_security(state: ReviewState) -> ReviewState:
    prompt = (
        f"Review this {state['language']} code for security vulnerabilities only. "
        f"{CONCISE_INSTRUCTION}\n\n{state['code']}"
    )
    response = llm.invoke(prompt)
    return {"security_review": response.content}

def summarize(state: ReviewState) -> ReviewState:
    prompt = (
        "Combine these three code reviews into ONE short, well-organized summary. "
        "Use brief headings (Style, Bugs, Security) with 1-2 lines each. "
        "Skip a heading if that section says there's nothing to report. "
        "Keep the whole summary under 150 words.\n\n"
        f"STYLE REVIEW:\n{state['style_review']}\n\n"
        f"BUG REVIEW:\n{state['bug_review']}\n\n"
        f"SECURITY REVIEW:\n{state['security_review']}"
    )
    response = llm.invoke(prompt)
    return {"summary": response.content}

graph = StateGraph(ReviewState)
graph.add_node("review_style", review_style)
graph.add_node("review_bugs", review_bugs)
graph.add_node("review_security", review_security)
graph.add_node("summarize", summarize)

graph.set_entry_point("review_style")
graph.set_entry_point("review_bugs")
graph.set_entry_point("review_security")

graph.add_edge("review_style", "summarize")
graph.add_edge("review_bugs", "summarize")
graph.add_edge("review_security", "summarize")
graph.add_edge("summarize", END)

app_graph = graph.compile()

class ChatState(TypedDict):
    code: str
    review: str
    history: list[dict]
    question: str
    answer: str


def answer_question(state: ChatState) -> ChatState:
    system = SystemMessage(
        content=(
            "You are a helpful code review assistant. The user submitted code and "
            "received a review. Answer their follow-up questions about the code and "
            "the review. Be concise. When asked for a fix, show only the relevant "
            "corrected code. If a question is unrelated to the code or the review, "
            "politely steer back to it.\n\n"
            f"CODE:\n{state['code']}\n\n"
            f"REVIEW SUMMARY:\n{state['review']}"
        )
    )
    messages = [system]
    for message in state["history"]:
        if message["role"] == "user":
            messages.append(HumanMessage(content=message["content"]))
        else:
            messages.append(AIMessage(content=message["content"]))
    messages.append(HumanMessage(content=state["question"]))

    response = llm.invoke(messages)
    return {"answer": response.content}


chat_builder = StateGraph(ChatState)
chat_builder.add_node("answer_question", answer_question)
chat_builder.set_entry_point("answer_question")
chat_builder.add_edge("answer_question", END)
chat_graph = chat_builder.compile()