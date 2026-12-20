"""Optional framework adapters. Run on synthetic or approved/redacted data only."""
from day5_evaluation import EvalRequest
from day5_guardrails import redact

async def ragas_scores(req: EvalRequest):
    import os
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import Faithfulness, ContextRecall, ContextPrecision
    # Groq exposes an OpenAI-compatible API. Model must support structured output
    # required by the RAGAS instructor adapter; configure and verify on your account.
    model = os.environ["ROOTSCOPE_JUDGE_MODEL"]
    async with AsyncOpenAI(api_key=os.environ["GROQ_API_KEY"],
                           base_url="https://api.groq.com/openai/v1",
                           timeout=30, max_retries=1) as client:
        llm = llm_factory(model, client=client)
        query = redact(req.expected.question)
        context = [redact(x.text) for x in req.actual.retrieved]
        faith = await Faithfulness(llm=llm).ascore(
            user_input=query, response=redact(req.actual.answer), retrieved_contexts=context)
        recall = await ContextRecall(llm=llm).ascore(
            user_input=query, reference=redact(req.expected.reference), retrieved_contexts=context)
        precision = await ContextPrecision(llm=llm).ascore(
            user_input=query, reference=redact(req.expected.reference), retrieved_contexts=context)
        report = {"faithfulness":faith.value, "context_recall":recall.value,
                  "context_precision":precision.value}
        # Optional local embeddings: no paid embedding API required.
        if os.getenv("ROOTSCOPE_EVAL_RELEVANCE") == "true":
            from ragas.embeddings import HuggingFaceEmbeddings
            from ragas.metrics.collections import AnswerRelevancy
            embeddings = HuggingFaceEmbeddings(
                model="sentence-transformers/all-MiniLM-L6-v2", device="cpu")
            relevance = await AnswerRelevancy(llm=llm, embeddings=embeddings).ascore(
                user_input=query, response=redact(req.actual.answer))
            report["answer_relevancy"] = relevance.value
        return report

def deepeval_tools(req):

    import os

    from deepeval.test_case import LLMTestCase, ToolCall
    from deepeval.metrics import ToolCorrectnessMetric
    from deepeval.models import LocalModel

    # Configure Groq through its OpenAI-compatible API.
    judge_model = LocalModel(
        model=os.environ["ROOTSCOPE_JUDGE_MODEL"],
        base_url="https://api.groq.com/openai/v1",
        api_key=os.environ["GROQ_API_KEY"],
        temperature=0
    )

    # Create evaluation test case.
    case = LLMTestCase(
        input=redact(req.expected.question),
        actual_output=redact(req.actual.answer),

        tools_called=[
            ToolCall(name=event.tool)
            for event in req.actual.tool_events
        ],

        expected_tools=[
            ToolCall(name=tool)
            for tool in req.expected.expected_tools
        ]
    )

    # Evaluate actual tools against expected tools.
    metric = ToolCorrectnessMetric(
        model=judge_model,
        threshold=1.0,
        should_exact_match=True,
        async_mode=False
    )

    metric.measure(case)

    return {
        "tool_correctness": metric.score,
        "passed": metric.is_successful()
    }
