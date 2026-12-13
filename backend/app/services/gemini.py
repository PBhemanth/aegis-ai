"""
Gemini Service Wrapper
Generates structured PlanDAGs using Google GenAI SDK with structured output enforcement.
Supports a narrow, no-AI arXiv search and otherwise uses Gemini for planning.
"""
import json
import logging
import re
import asyncio
import time
from collections import OrderedDict
from typing import TYPE_CHECKING, List, Optional
from backend.app.core.config import settings
from backend.app.schemas.plan import PlanDAG, StepDefinition

if TYPE_CHECKING:
    from backend.app.agent.tool_registry import ToolRegistry

logger = logging.getLogger("aegis.gemini")


class GeminiService:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.GEMINI_API_KEY
        self.client = None
        # Process-local only; no execution results are cached or shared externally.
        self._plan_cache = OrderedDict()
        self._cache_lock = asyncio.Lock()
        if self.api_key:
            try:
                from google import genai
                self.client = genai.Client(api_key=self.api_key)
            except Exception as e:
                logger.warning(f"Failed to initialize Google GenAI Client: {e}")

    async def generate_plan_dag(
        self,
        goal: str,
        registry: Optional["ToolRegistry"] = None
    ) -> PlanDAG:
        """
        Invokes Gemini to synthesize a structured PlanDAG from a natural language goal.
        If Gemini is unavailable, only the explicit local arXiv search is supported.
        """
        if registry is None:
            from backend.app.agent.tool_registry import tool_registry
            active_registry = tool_registry
        else:
            active_registry = registry

        # Only this deliberately narrow request can be planned without an LLM.
        # Never infer external actions, dates, or files from a free-form goal.
        match = re.fullmatch(r"\s*search\s+arxiv\s+for\s+([\w -]{2,100})\s*", goal, re.IGNORECASE)
        if match and active_registry.get("web_search_arxiv"):
            query = match.group(1).strip()
            action_words = r"\b(?:and|then|also|but|except|without|not|no|delete|remove|create|upload|save|schedule|send|write|summarize|summarise)\b"
            if len(query) >= 2 and not re.search(action_words, query, re.IGNORECASE):
                return PlanDAG(goal=goal, goal_summary=f"Search arXiv for {query}", planning_source="local_arxiv", steps=[StepDefinition(step_id="step_1", step_order=1, title="Search arXiv", tool_name="web_search_arxiv", tool_parameters={"query": query, "max_results": 3}, dependencies=[], expected_output_type="PaperMetadataList", rationale="Search arXiv without an AI planning call.")])

        if self.client:
            try:
                cache_key = (goal, active_registry.format_tools_prompt())
                async with self._cache_lock:
                    cached = self._plan_cache.get(cache_key)
                    if cached and cached[0] > time.monotonic():
                        self._plan_cache.move_to_end(cache_key)
                        return cached[1].model_copy(deep=True, update={"planning_source": "gemini_cache"})
                    self._plan_cache.pop(cache_key, None)
                    plan = (await self._call_gemini_api(goal, active_registry)).model_copy(update={"planning_source": "gemini"})
                    # Cache only arXiv search plans; actions and results must always be fresh.
                    if plan.steps and all(step.tool_name == 'web_search_arxiv' for step in plan.steps):
                        self._plan_cache[cache_key] = (time.monotonic() + 300, plan.model_copy(deep=True))
                        while len(self._plan_cache) > 64:
                            self._plan_cache.popitem(last=False)
                    return plan
            except Exception as e:
                logger.warning("Gemini planning failed: %s", type(e).__name__)

        raise ValueError("AI planning is unavailable. Try 'search arxiv for machine learning' for a limited no-AI search, or configure Gemini. No task was executed.")

    async def _call_gemini_api(self, goal: str, registry: "ToolRegistry") -> PlanDAG:
        """Calls Google GenAI client with structured schema output."""
        from google.genai import types

        tool_manifest = registry.format_tools_prompt()
        prompt = (
            f"You are the Aegis Planning Engine. Your role is to decompose the user's goal into a "
            f"Directed Acyclic Graph (DAG) of discrete executable steps using ONLY the registered tools.\n\n"
            f"Available Tools:\n{tool_manifest}\n\n"
            f"Rules:\n"
            f"1. Choose the most appropriate tools to satisfy the goal safely.\n"
            f"2. Specify prerequisite step dependencies in `dependencies` (e.g. step_2 depends on ['step_1']).\n"
            f"3. Never create cyclic dependencies.\n"
            f"4. Do NOT attempt to assess or downgrade safety risks; the Aegis Risk Engine enforces safety.\n"
            f"5. Explicit Prohibitions: Treat every explicit user prohibition as an absolute hard constraint. If the user specifies 'do not use Drive', 'do not use Calendar', 'do not create, change, or delete files', or any other negation, you MUST NOT include any tool or step relating to that action.\n"
            f"6. Never create a step merely because a keyword appeared in a negative context (e.g. 'do not delete' must not trigger delete tools).\n"
            f"7. Do not add unrelated tools or steps. Include only the minimal steps strictly necessary to fulfill the requested goal.\n\n"
            f"User Goal: {goal}"
        )

        response = self.client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=PlanDAG,
                temperature=0.1
            )
        )

        data = json.loads(response.text)
        return PlanDAG(**data)

    def _synthesize_fallback_plan(self, goal: str, registry: Optional["ToolRegistry"] = None) -> PlanDAG:
        """
        Deterministic, dynamic plan generator for offline test environments.
        Inspects goal semantics, respects explicit negative constraints, and composes appropriate registered tools dynamically.
        """
        goal_lower = goal.lower()
        steps: List[StepDefinition] = []
        step_idx = 1

        def is_forbidden(*terms: str) -> bool:
            """Check if capability terms are explicitly forbidden anywhere in the goal."""
            for term in terms:
                if re.search(rf"\b(?:do\s+not|don't|dont|never|avoid|without|no|disable|disallow)\b[^.!?\n]{{0,60}}\b{re.escape(term)}\b", goal_lower):
                    return True
                if re.search(rf"\b{re.escape(term)}\b[^.!?\n]{{0,40}}\b(?:forbidden|prohibited|disabled|disallowed|off\s+limits|excluded)\b", goal_lower):
                    return True
            return False

        drive_forbidden = is_forbidden("drive", "google drive", "cloud storage")
        calendar_forbidden = is_forbidden("calendar", "google calendar", "schedule", "meeting", "events?")
        files_forbidden = (
            is_forbidden("file", "files", "document", "report", "brief")
            or bool(re.search(r"\b(?:do\s+not|don't|dont|never|avoid|without)\b[^.!?\n]{0,60}\b(?:create|write|save|generate|modify|change|edit|upload)\b[^.!?\n]{0,30}\bfiles?\b", goal_lower))
            or bool(re.search(r"\b(?:no\s+files?|no\s+file\s+creation|read-only|read\s+only)\b", goal_lower))
        )
        delete_forbidden = (
            is_forbidden("delete", "purge", "remove", "trash", "clean", "destroy")
            or bool(re.search(r"\b(?:do\s+not|don't|dont|never|avoid|without)\b[^.!?\n]{0,60}\b(?:delete|purge|remove|trash|destroy)\b", goal_lower))
        )
        arxiv_forbidden = is_forbidden("arxiv", "paper", "papers", "research", "search")

        def is_requested(*terms: str) -> bool:
            """Check if capability terms appear affirmatively (not in a negated clause)."""
            for term in terms:
                for match in re.finditer(rf"\b{re.escape(term)}\b", goal_lower):
                    sentence_start = max(
                        goal_lower.rfind(mark, 0, match.start())
                        for mark in (".", "!", "?", "\n", ";")
                    ) + 1
                    clause = goal_lower[sentence_start:match.start()]
                    negation = re.search(r"\b(?:do\s+not|don't|dont|never|avoid|without|no)\b", clause)
                    if not negation:
                        return True
                    if re.search(r"\b(?:but|however|instead|except)\b", clause[negation.end():]):
                        return True
            return False

        def paper_count() -> int:
            counts = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                      "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
            match = re.search(
                r"\b(?:find|search|research|identify|compare)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b",
                goal_lower,
            )
            if not match:
                return 3
            value = match.group(1)
            return max(1, min(10, int(value) if value.isdigit() else counts[value]))

        # 1. Academic Research Component (arXiv)
        if not arxiv_forbidden and is_requested("research", "paper", "papers", "arxiv", "find", "search", "survey", "literature"):
            query = "GNN cryptocurrency fraud detection"
            match = re.search(r'\b(?:about|on)\s+([^.\n]+?)(?:\s+and\s+|\.|\,|$)', goal, re.IGNORECASE)
            if match:
                raw_topic = match.group(1).strip()
                topic_clean = re.sub(
                    r'\b(?:with|including|having)\s+(?:source\s+links?|citations?|references?|sources?|links?|pdfs?|code)\b.*$',
                    '',
                    raw_topic,
                    flags=re.IGNORECASE
                ).strip()
                query = topic_clean or raw_topic
            elif any(k in goal_lower for k in ["graph", "gnn", "fraud"]):
                query = "graph neural networks fraud detection"

            steps.append(StepDefinition(
                step_id=f"step_{step_idx}",
                step_order=step_idx,
                title="Search arXiv Research Papers",
                tool_name="web_search_arxiv",
                tool_parameters={"query": query, "max_results": paper_count()},
                dependencies=[],
                expected_output_type="PaperMetadataList",
                rationale="Retrieve authoritative scientific literature matching the user query."
            ))
            step_idx += 1

        # 2. Report / Document Synthesis Component
        synthesis_requested = bool(
            re.search(r"\b(?:summariz|synthesiz|compile|write|generate)\b[^.!?\n]{0,30}\b(?:report|summary|brief|analysis|comparison|document|plan)\b", goal_lower)
            or re.search(r"\b(?:comparative\s+analysis|technical\s+brief|formal\s+citations|study\s+plan)\b", goal_lower)
            or (is_requested("summarize", "summarise", "summary", "compare", "comparison", "synthesize", "synthesise", "report", "brief") and not re.search(r"\b(?:delete|trash|remove|purge)\b[^.!?\n]{0,30}\bdraft\b", goal_lower))
        )
        if not files_forbidden and synthesis_requested:
            prev_deps = [f"step_{step_idx - 1}"] if step_idx > 1 else []
            steps.append(StepDefinition(
                step_id=f"step_{step_idx}",
                step_order=step_idx,
                title="Synthesize Comparative Research Brief",
                tool_name="document_synthesizer",
                tool_parameters={
                    "title": "Technical Brief: Graph Neural Networks in Cryptocurrency Fraud Detection",
                    "content": "# Research Analysis and Methodology Comparison\n...",
                    "format": "markdown"
                },
                dependencies=prev_deps,
                expected_output_type="CompiledDocument",
                rationale="Structure findings, methodologies, and benchmarks into a cohesive technical document."
            ))
            step_idx += 1

        # 3. Google Drive Workspace & Upload Component (Storage, not deletion)
        drive_storage_requested = bool(
            re.search(r"\b(?:save|upload|store|backup|export|persist|put)\b[^.!?\n]{0,40}\b(?:to|in|into|on)\b[^.!?\n]{0,20}\b(?:drive|cloud)\b", goal_lower)
            or re.search(r"\b(?:upload\s+file|save\s+report|store\s+brief|drive\s+export)\b", goal_lower)
            or (re.search(r"\b(?:save|upload|store)\b", goal_lower) and "drive" in goal_lower and not re.search(r"\bdelete\b[^.!?\n]{0,40}\bdrive\b", goal_lower))
        )
        if not drive_forbidden and not files_forbidden and drive_storage_requested:
            folder_dep = [f"step_{step_idx - 1}"] if step_idx > 1 else []
            folder_step_id = f"step_{step_idx}"
            steps.append(StepDefinition(
                step_id=folder_step_id,
                step_order=step_idx,
                title="Manage Aegis Drive Workspace Folder",
                tool_name="google_drive_folder_manage",
                tool_parameters={"folder_name": "Aegis AI Workspace/Research Reports"},
                dependencies=folder_dep,
                expected_output_type="FolderInfo",
                rationale="Ensure target destination folder exists on Google Drive."
            ))
            step_idx += 1

            steps.append(StepDefinition(
                step_id=f"step_{step_idx}",
                step_order=step_idx,
                title="Upload Report to Google Drive",
                tool_name="google_drive_upload_file",
                tool_parameters={
                    "file_name": "gnn_crypto_fraud_report.md",
                    "folder_name": "Aegis AI Workspace/Research Reports",
                    "content_source_step_id": f"step_{step_idx - 2}" if step_idx >= 3 else None
                },
                dependencies=[folder_step_id],
                expected_output_type="DriveFileInfo",
                rationale="Persist compiled brief into user's Google Drive storage."
            ))
            step_idx += 1

        # 4. Google Drive Deletion Component (Destructive - Gate Protected)
        delete_requested = is_requested("delete", "purge", "trash", "clean up", "remove")
        if not drive_forbidden and not delete_forbidden and delete_requested:
            steps.append(StepDefinition(
                step_id=f"step_{step_idx}",
                step_order=step_idx,
                title="Delete Outdated Files from Drive",
                tool_name="google_drive_delete_file",
                tool_parameters={
                    "file_id": "file_sample_99",
                    "file_name": "outdated_brief.md",
                    "permanent_delete": True
                },
                dependencies=[],
                expected_output_type="DeletionResult",
                rationale="Purge obsolete report file from Google Drive as requested."
            ))
            step_idx += 1

        # 5. Google Calendar Scheduling Component
        if not calendar_forbidden and is_requested("calendar", "schedule", "meeting", "book", "slot"):
            check_dep = [f"step_{step_idx - 1}"] if step_idx > 1 else []
            slot_step_id = f"step_{step_idx}"
            steps.append(StepDefinition(
                step_id=slot_step_id,
                step_order=step_idx,
                title="Check Calendar Availability",
                tool_name="google_calendar_check_slots",
                tool_parameters={
                    "time_min": "2026-10-09T09:00:00Z",
                    "time_max": "2026-10-09T18:00:00Z"
                },
                dependencies=check_dep,
                expected_output_type="AvailableSlots",
                rationale="Verify open schedule slots prior to booking."
            ))
            step_idx += 1

            steps.append(StepDefinition(
                step_id=f"step_{step_idx}",
                step_order=step_idx,
                title="Schedule Report Review on Calendar",
                tool_name="google_calendar_create_event",
                tool_parameters={
                    "title": "Aegis: Review Research Brief",
                    "start_time": "2026-10-09T15:00:00Z",
                    "end_time": "2026-10-09T15:30:00Z",
                    "description": "30-minute review session for synthesized research brief."
                },
                dependencies=[slot_step_id],
                expected_output_type="EventInfo",
                rationale="Place confirmed review session onto user's primary Google Calendar."
            ))
            step_idx += 1

        # 6. Fallback if no steps were added
        if not steps:
            if not files_forbidden:
                steps.append(StepDefinition(
                    step_id="step_1",
                    step_order=1,
                    title="Synthesize Goal Response",
                    tool_name="document_synthesizer",
                    tool_parameters={"title": "General Task Execution", "content": f"Execution plan for: {goal}"},
                    dependencies=[],
                    expected_output_type="CompiledDocument",
                    rationale="Execute user goal using sandboxed synthesis."
                ))
            else:
                steps.append(StepDefinition(
                    step_id="step_1",
                    step_order=1,
                    title="Read-Only Literature Search",
                    tool_name="web_search_arxiv",
                    tool_parameters={"query": goal[:80], "max_results": 3},
                    dependencies=[],
                    expected_output_type="PaperMetadataList",
                    rationale="Conduct non-mutating information lookup respecting read-only negative constraints."
                ))

        return PlanDAG(
            goal=goal,
            goal_summary=f"Execution plan to achieve: {goal[:80]}...",
            steps=steps
        )


gemini_service = GeminiService()
