"""Measure retrieval and answer quality on a labelled question set.

Run from the backend folder:
    python evaluate_rag.py --repo owner/name
    python evaluate_rag.py --repo owner/name --answers
"""
import argparse
import json
import time
from pathlib import Path

import models
import retrieval
from database import SessionLocal, engine
from embeddings import embed_query
from retrieval import hybrid_search, keyword_search, vector_search

QUESTIONS_FILE = Path(__file__).parent / "eval_questions.json"
TOP_K = 10
CUTOFFS = (1, 3, 5)
MODES = ("vector", "keyword", "hybrid")


def load_questions(path=QUESTIONS_FILE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def first_hit_rank(files, expected):
    """1-based position of the first retrieved chunk from an expected file, or None."""
    for rank, path in enumerate(files, start=1):
        if path in expected:
            return rank
    return None


def summarize(ranks):
    total = len(ranks)
    summary = {
        f"hit@{k}": sum(1 for r in ranks if r is not None and r <= k) / total
        for k in CUTOFFS
    }
    summary["mrr"] = sum(1 / r for r in ranks if r is not None) / total
    return summary


def retrieved_files(db, repo_id, question, vector, mode):
    if mode == "vector":
        return [c.file_path for c in vector_search(db, repo_id, vector, TOP_K)]
    if mode == "keyword":
        return [c.file_path for c in keyword_search(db, repo_id, question, TOP_K)]
    return [r["file_path"] for r in hybrid_search(db, repo_id, question, vector, TOP_K)]


def evaluate_retrieval(db, repo, answerable, vectors):
    rows = {}
    misses = []
    for mode in MODES:
        ranks = []
        for item in answerable:
            question = item["question"]
            files = retrieved_files(db, repo.id, question, vectors[question], mode)
            rank = first_hit_rank(files, set(item["expected_files"]))
            ranks.append(rank)
            if mode == "hybrid" and (rank is None or rank > 5):
                misses.append((question,files))
        rows[mode] = summarize(ranks)
    return rows, misses


def print_retrieval(rows, count):
    print(f"\nRetrieval on {count} answerable questions (rank counts chunks)")
    print(f"{'mode':<9}{'hit@1':>8}{'hit@3':>8}{'hit@5':>8}{'MRR':>8}")
    for mode, s in rows.items():
        print(
            f"{mode:<9}{s['hit@1']:>8.2f}{s['hit@3']:>8.2f}"
            f"{s['hit@5']:>8.2f}{s['mrr']:>8.2f}"
        )


def evaluate_answers(db, repo, questions, vectors, pause):
    # Imported here so retrieval-only runs do not need a Groq key
    from graph import NO_ANSWER, rag_graph

    refused = refused_total = 0
    answered = cited = answerable_total = errors = 0
    problems = []

    def short(text):
        return " ".join(text.split())[:160]

    for item in questions:
        question = item["question"]
        expected = set(item["expected_files"])
        chunks = hybrid_search(db, repo.id, question, vectors[question], 5)
        try:
            result = rag_graph.invoke(
                {"question": question, "chunks": chunks, "answer": "", "sources": []}
            )
        except Exception as error:  # noqa: BLE001
            # Keep evaluating the remaining questions if one model call fails
            errors += 1
            print(f"  error on '{question}': {error}")
            time.sleep(pause)
            continue

        abstained = result["answer"] == NO_ANSWER
        cited_files = sorted({s["file_path"] for s in result["sources"]})
        retrieved = sorted({c["file_path"] for c in chunks})

        if expected:
            answerable_total += 1
            if abstained:
                problems.append(("answerable but refused", question, ""))
            else:
                answered += 1
                if any(path in expected for path in cited_files):
                    cited += 1
                elif not any(path in expected for path in retrieved):
                    problems.append(("right file not retrieved", question, ", ".join(retrieved)))
                elif not cited_files:
                    problems.append(("no citations found in answer", question, short(result["answer"])))
                else:
                    problems.append(("cited other files", question, ", ".join(cited_files)))
        else:
            refused_total += 1
            if abstained:
                refused += 1
            else:
                problems.append(("unanswerable but answered", question, short(result["answer"])))
        time.sleep(pause)

    print("\nAnswers")
    print(f"  Unanswerable questions correctly refused: {refused}/{refused_total}")
    print(f"  Answerable questions answered:            {answered}/{answerable_total}")
    print(f"  Answers citing an expected file:          {cited}/{answerable_total}")
    if errors:
        print(f"  Questions skipped because of errors:      {errors}")

    if problems:
        print("\nProblem cases")
        for reason, question, detail in problems:
            print(f"  [{reason}] {question}")
            if detail:
                print(f"      {detail}")

    print("\nAnswers")
    print(f"  Unanswerable questions correctly refused: {refused}/{refused_total}")
    print(f"  Answerable questions answered:            {answered}/{answerable_total}")
    print(f"  Answers citing an expected file:          {cited}/{answerable_total}")
    if errors:
        print(f"  Questions skipped because of errors:      {errors}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="Repository name, e.g. owner/name")
    parser.add_argument(
        "--answers", action="store_true", help="Also test generated answers (uses Groq)"
    )
    parser.add_argument("--pause", type=float, default=4.0, help="Seconds between Groq calls")
    parser.add_argument(
        "--keyword-weight", type=float, default=None,
        help="Weight of the keyword list in hybrid search (default: the code's value)",
    )
    parser.add_argument(
        "--questions", default=str(QUESTIONS_FILE), help="Path to the question file"
    )
    args = parser.parse_args()
    if args.keyword_weight is not None:
        retrieval.KEYWORD_WEIGHT = args.keyword_weight
    questions = load_questions(args.questions)
    answerable = [q for q in questions if q["expected_files"]]

    db = SessionLocal()
    repo = (
        db.query(models.Repository)
        .filter(models.Repository.name == args.repo, models.Repository.status == "ready")
        .order_by(models.Repository.id.desc())
        .first()
    )
    if repo is None:
        raise SystemExit(f"No ready repository named {args.repo} in this database.")
    print(f"Database host: {engine.url.host} | repository id: {repo.id} | chunks: {repo.chunk_count}")

    indexed = {
        row[0]
        for row in db.query(models.CodeChunk.file_path)
        .filter(models.CodeChunk.repository_id == repo.id)
        .distinct()
    }
    missing = sorted({f for q in answerable for f in q["expected_files"]} - indexed)
    if missing:
        print("Warning: these expected files are not in the index:", ", ".join(missing))

    vectors = {q["question"]: embed_query(q["question"]) for q in questions}

    rows, misses = evaluate_retrieval(db, repo, answerable, vectors)
    print_retrieval(rows, len(answerable))
    if misses:
        print("\nHybrid search missed (top 5) on:")
        for question, files in misses:
            print(f"  - {question}")
            print(f"      got: {', '.join(files[:5])}")

    if args.answers:
        evaluate_answers(db, repo, questions, vectors, args.pause)
    db.close()


if __name__ == "__main__":
    main()