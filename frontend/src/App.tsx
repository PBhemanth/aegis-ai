import React, { useState } from 'react';
import { ArrowRight, BookOpen, Search, Sparkles } from 'lucide-react';
import { api } from './services/api';
import { ArxivPaper, PlanData } from './types';

const forbidden = /\b(?:and|then|also|but|except|without|not|no|delete|remove|create|upload|save|schedule|send|write|summarize|summarise)\b/i;

export const App: React.FC = () => {
  const [topic, setTopic] = useState('');
  const [busy, setBusy] = useState(false);
  const [plan, setPlan] = useState<PlanData | null>(null);
  const [error, setError] = useState('');
  const [searched, setSearched] = useState('');

  const search = async (event: React.FormEvent) => {
    event.preventDefault();
    const query = topic.trim();
    if (!/^[\w -]{2,100}$/.test(query) || forbidden.test(query)) {
      setError('Enter a short topic using letters, numbers, spaces or hyphens. Use a topic only, such as machine learning.');
      return;
    }
    setBusy(true); setError(''); setPlan(null); setSearched(query);
    try {
      const generated = await api.generatePlan(`search arxiv for ${query}`);
      if (generated.planner_result?.plan_dag?.planning_source !== 'local_arxiv' || !generated.plan_id) {
        throw new Error('The no-AI search was unavailable. No search was run.');
      }
      const initial = await api.getPlan(generated.plan_id);
      setPlan(initial);
      const outcome = await api.executePlan(initial.id);
      const updated = await api.getPlan(initial.id);
      setPlan(updated);
      if (outcome.status !== 'COMPLETED') throw new Error(outcome.halt_reason || 'The search could not be completed. Please try again.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The search could not be completed. Please try again.');
    } finally { setBusy(false); }
  };

  const step = plan?.steps.find(item => item.tool_name === 'web_search_arxiv');
  let result = step?.execution_result;
  if (!result && step?.execution_result_json) {
    try { result = JSON.parse(step.execution_result_json); } catch { result = null; }
  }
  const papers: ArxivPaper[] = Array.isArray(result?.papers) ? result.papers : [];

  return <div className="min-h-screen bg-[#f6f8fc] text-slate-900">
    <header className="border-b border-slate-200 bg-white"><div className="mx-auto flex max-w-5xl items-center gap-3 px-5 py-5"><div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white"><Sparkles size={20}/></div><div><div className="font-bold text-lg tracking-tight">Aegis AI</div><div className="text-xs text-slate-500">A simpler way to research</div></div><span className="ml-auto rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">Private prototype</span></div></header>
    <main className="mx-auto max-w-5xl px-5 py-10 sm:py-14">
      <div className="grid gap-8 md:grid-cols-[1fr_280px]">
        <section><div className="mb-3 text-sm font-semibold text-indigo-600">RESEARCH WITHOUT AN AI PLANNING CALL</div><h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Find papers, save AI usage.</h1><p className="mt-4 max-w-xl leading-relaxed text-slate-600">Search arXiv for research papers directly. Aegis prepares this search without asking an AI model to plan it.</p>
          <form onSubmit={search} className="mt-8 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6"><label htmlFor="topic" className="block text-sm font-semibold">What topic are you researching?</label><p className="mt-1 text-sm text-slate-500">For example: machine learning or graph neural networks</p><div className="mt-4 flex flex-col gap-3 sm:flex-row"><input id="topic" value={topic} onChange={e=>setTopic(e.target.value)} placeholder="Enter a research topic" maxLength={100} className="min-w-0 flex-1 rounded-xl border border-slate-300 px-4 py-3 text-base outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100" required/><button disabled={busy} className="flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-6 py-3 font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"><Search size={18}/>{busy ? 'Searching…' : 'Find papers'}</button></div></form>
          {error && <div role="alert" className="mt-5 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">{error}</div>}
          {plan && <section aria-live="polite" className="mt-8"><div className="flex items-center justify-between gap-3"><div><h2 className="text-xl font-bold">Your results</h2><p className="mt-1 text-sm text-slate-500">{busy ? 'Searching arXiv…' : `Research topic: ${searched}`}</p></div><span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">No Gemini planning call</span></div>
            {!busy && step?.status === 'VERIFIED' && papers.length === 0 && <p className="mt-5 text-slate-600">No papers were returned. Try a different topic.</p>}
            <div className="mt-4 space-y-4">{papers.map((paper, index)=><article key={paper.arxiv_id || index} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><h3 className="font-semibold leading-snug">{paper.title}</h3><p className="mt-2 text-sm text-slate-500">{Array.isArray(paper.authors) ? paper.authors.join(', ') : ''}{paper.published ? ` · ${paper.published.slice(0,10)}` : ''}</p>{paper.summary && <p className="mt-3 line-clamp-4 text-sm leading-relaxed text-slate-600">{paper.summary}</p>}<a href={`https://arxiv.org/abs/${encodeURIComponent(paper.arxiv_id)}`} target="_blank" rel="noopener noreferrer" className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-indigo-700 hover:underline">Read on arXiv <ArrowRight size={15}/></a></article>)}</div></section>}
        </section>
        <aside className="h-fit rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"><div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><BookOpen size={20}/></div><h2 className="mt-4 font-bold">How this saves usage</h2><p className="mt-2 text-sm leading-relaxed text-slate-600">This search skips the Gemini planning call and retrieves up to three papers from arXiv.</p><div className="mt-5 border-t border-slate-100 pt-4 text-sm leading-relaxed text-slate-500">Aegis cannot currently reduce credits used inside other apps or show your account limits. Paper searches still need an internet connection.</div></aside>
      </div>
    </main>
  </div>;
};

export default App;
