from types import SimpleNamespace

from app.orchestration.query_analysis import QueryAnalysisService, QueryCategory


def test_classifier_covers_research_query_categories() -> None:
    assert QueryAnalysisService.classify("Compare the two methods") == QueryCategory.COMPARISON
    assert QueryAnalysisService.classify("What accuracy did the model achieve?") == QueryCategory.RESULT
    assert QueryAnalysisService.classify("How was the model trained?") == QueryCategory.METHODOLOGY
    assert QueryAnalysisService.classify("What does BM25 mean?") == QueryCategory.DEFINITION
    assert QueryAnalysisService.classify("What are the limitations?") == QueryCategory.LIMITATION
    assert QueryAnalysisService.classify("Which paper cited this method?") == QueryCategory.CITATION_LOOKUP


def test_rewriter_only_calls_gemini_for_context_dependent_followups() -> None:
    class FakeClient:
        calls = 0

        def generate_content(self, **_kwargs):
            self.calls += 1
            return SimpleNamespace(text="What dataset size did the paper report?")

    client = FakeClient()
    service = QueryAnalysisService(client=client)
    history = [{"role": "user", "content": "Which dataset did the paper use?"}, {"role": "assistant", "content": "It used Dataset X."}]

    standalone = service.analyze("What result did it report?", [])
    followup = service.analyze("What was its size?", history)

    assert not standalone.was_rewritten
    assert client.calls == 1
    assert followup.was_rewritten
    assert followup.rewritten_query == "What dataset size did the paper report?"
