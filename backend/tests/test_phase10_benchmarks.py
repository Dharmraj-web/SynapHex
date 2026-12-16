from collections import Counter
from pathlib import Path
import sys

BENCHMARKS_DIR = Path(__file__).resolve().parents[2] / "benchmarks"
if str(BENCHMARKS_DIR) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_DIR))

from evaluate import load_benchmark_dataset, run_benchmark_evaluation  # noqa: E402


def test_benchmark_dataset_has_30_questions_across_6_categories() -> None:
    dataset = load_benchmark_dataset()
    assert len(dataset) == 30
    counts = Counter(item["category"] for item in dataset)
    assert counts == {
        "current_affairs": 5,
        "science_tech": 5,
        "economics": 5,
        "politics_ir": 5,
        "academic": 5,
        "complex_comparative": 5,
    }


def test_benchmark_evaluation_suite_passes_all_10_metrics() -> None:
    metrics = run_benchmark_evaluation()
    assert metrics["total_questions"] == 30
    assert metrics["execution_reliability"] == 1.0
    assert metrics["source_relevance"] >= 0.70
    assert metrics["source_diversity"] >= 0.80
    assert metrics["citation_correctness"] == 1.0
    assert metrics["factual_accuracy"] >= 0.70
    assert metrics["completeness"] >= 0.80
    assert metrics["contradiction_detection"] == 1.0
    assert metrics["hallucination_rate"] == 0.0
    assert metrics["avg_latency_ms"] >= 0.0
    assert metrics["estimated_total_tokens"] > 0
