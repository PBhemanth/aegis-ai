import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import App from '../App';
import { api } from '../services/api';

vi.mock('../services/api', () => ({ api: { generatePlan: vi.fn(), getPlan: vi.fn(), executePlan: vi.fn() } }));
beforeEach(() => vi.clearAllMocks());

it('runs a local research plan and shows the resulting paper', async () => {
  vi.mocked(api.generatePlan).mockResolvedValue({ plan_id: 'p', status: 'PLANNED', goal: '', planner_result: { status: 'ok', plan_dag: { steps: [], planning_source: 'local_arxiv' } } });
  const base = { id: 'p', user_id: 'u', raw_goal: '', goal_summary: '', status: 'PLANNING' as const, created_at: '', steps: [] };
  vi.mocked(api.getPlan).mockResolvedValueOnce(base).mockResolvedValueOnce({ ...base, steps: [{ id: 's', plan_id: 'p', step_order: 1, title: 'Search', tool_name: 'web_search_arxiv', risk_tier: 'TIER_0_READ', status: 'VERIFIED', execution_result: { papers: [{ arxiv_id: '1234.5678', title: 'Example paper', authors: ['Author'], summary: 'A paper.' }] } }] });
  vi.mocked(api.executePlan).mockResolvedValue({ status: 'COMPLETED' } as Awaited<ReturnType<typeof api.executePlan>>);
  render(<App />);
  fireEvent.change(screen.getByLabelText(/what topic/i), { target: { value: 'machine learning' } });
  fireEvent.click(screen.getByRole('button', { name: /find papers/i }));
  expect(await screen.findByText('Example paper')).toBeInTheDocument();
  expect(api.generatePlan).toHaveBeenCalledWith('search arxiv for machine learning');
  expect(api.executePlan).toHaveBeenCalledWith('p');
});

it('does not execute a plan that was not produced locally', async () => {
  vi.mocked(api.generatePlan).mockResolvedValue({ plan_id: 'p', status: 'PLANNED', goal: '', planner_result: { status: 'ok', plan_dag: { steps: [], planning_source: 'gemini' } } });
  render(<App />);
  fireEvent.change(screen.getByLabelText(/what topic/i), { target: { value: 'machine learning' } });
  fireEvent.click(screen.getByRole('button', { name: /find papers/i }));
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('No search was run'));
  expect(api.executePlan).not.toHaveBeenCalled();
});
