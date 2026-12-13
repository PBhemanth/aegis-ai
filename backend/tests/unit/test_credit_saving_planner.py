import pytest
from backend.app.services.gemini import GeminiService
from backend.app.schemas.plan import PlanDAG, StepDefinition


@pytest.mark.asyncio
async def test_simple_arxiv_search_skips_gemini_even_when_configured(monkeypatch):
    service = GeminiService()
    service.client = object()
    calls = []
    async def unexpected_call(*args):
        calls.append(args)
        raise AssertionError('Gemini must not be called for this search')
    monkeypatch.setattr(service, '_call_gemini_api', unexpected_call)
    plan = await service.generate_plan_dag('search arxiv for machine learning')
    assert not calls
    assert plan.planning_source == 'local_arxiv'
    assert plan.steps[0].tool_parameters['query'] == 'machine learning'
    assert plan.steps[0].tool_name == 'web_search_arxiv'


@pytest.mark.asyncio
async def test_unavailable_ai_does_not_return_placeholder_plan():
    service = GeminiService()
    service.client = None
    with pytest.raises(ValueError, match='No task was executed'):
        await service.generate_plan_dag('Delete files from my Drive')
    with pytest.raises(ValueError, match='No task was executed'):
        await service.generate_plan_dag('search arxiv for fraud and delete files')


@pytest.mark.asyncio
async def test_only_identical_research_plans_are_reused(monkeypatch):
    service = GeminiService()
    service.client = object()
    calls = []
    async def fake_provider(goal, registry):
        calls.append(goal)
        tool = 'google_drive_upload_file' if goal == 'write file' else 'web_search_arxiv'
        return PlanDAG(goal=goal, goal_summary=goal, steps=[StepDefinition(step_id='s1', step_order=1, title='Search', tool_name=tool, tool_parameters={'query':'machine learning'})])
    monkeypatch.setattr(service, '_call_gemini_api', fake_provider)
    first = await service.generate_plan_dag('find academic research on machine learning')
    assert first.planning_source == 'gemini'
    first.steps[0].tool_parameters['query'] = 'changed by caller'
    second = await service.generate_plan_dag('find academic research on machine learning')
    assert second.planning_source == 'gemini_cache'
    assert second.steps[0].tool_parameters['query'] == 'machine learning'
    assert len(calls) == 1
    await service.generate_plan_dag('write file')
    await service.generate_plan_dag('write file')
    assert calls.count('write file') == 2


@pytest.mark.asyncio
async def test_local_plan_can_be_created_through_api(client, monkeypatch):
    from backend.app.agent.planner import dynamic_planner
    monkeypatch.setattr(dynamic_planner.gemini, 'client', None)
    response = await client.post('/api/plan/generate', json={'goal': 'search arxiv for machine learning', 'user_id': 'test_user'})
    assert response.status_code == 200
    result = response.json()
    assert result['planner_result']['plan_dag']['planning_source'] == 'local_arxiv'
    assert result['planner_result']['steps'][0]['tool_parameters']['query'] == 'machine learning'
