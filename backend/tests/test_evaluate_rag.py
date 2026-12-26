from pathlib import Path

import evaluate_rag


def test_first_hit_rank():
    assert evaluate_rag.first_hit_rank(["a.py", "b.py", "a.py"], {"b.py"}) == 2
    assert evaluate_rag.first_hit_rank(["a.py"], {"z.py"}) is None
    assert evaluate_rag.first_hit_rank([], {"a.py"}) is None


def test_summarize_hit_rates_and_mrr():
    summary = evaluate_rag.summarize([1, 3, None, 6])
    assert summary["hit@1"] == 0.25
    assert summary["hit@3"] == 0.5
    assert summary["hit@5"] == 0.5
    assert abs(summary["mrr"] - (1 + 1 / 3 + 1 / 6) / 4) < 1e-9


def test_question_file_is_valid():
    questions = evaluate_rag.load_questions()
    assert len(questions) >= 20
    assert all(q["question"].strip() for q in questions)
    assert all(isinstance(q["expected_files"], list) for q in questions)
    assert any(q["expected_files"] for q in questions)
    assert any(not q["expected_files"] for q in questions)
    assert len({q["question"] for q in questions}) == len(questions)

def test_holdout_file_is_valid_and_separate():
    path = Path(evaluate_rag.__file__).parent / "eval_holdout.json"
    holdout = evaluate_rag.load_questions(path)
    assert len(holdout) >= 8
    assert all(q["expected_files"] for q in holdout)
    main_questions = {q["question"] for q in evaluate_rag.load_questions()}
    assert not main_questions & {q["question"] for q in holdout}

def test_first_chunk_hit_rank_requires_snippet_when_given():
    chunks = [("main.py", "def signup(): ..."), ("main.py", "def add_repository(): ...")]
    assert evaluate_rag.first_chunk_hit_rank(chunks, {"main.py"}) == 1
    assert evaluate_rag.first_chunk_hit_rank(chunks, {"main.py"}, ["def add_repository"]) == 2
    assert evaluate_rag.first_chunk_hit_rank(chunks, {"main.py"}, ["no such text"]) is None