"""Диалоговый RAG урока 25: история, восстановление вопроса и память задачи."""

from __future__ import annotations

import re
from typing import Any, Protocol

from .llm import LLMAnswer
from .query import restore_query
from .rag import ask_question
from .retrieval import (
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    VARIANT_BY_ID,
    IndexBundle,
)
from .scenarios import SCENARIOS, Scenario, scenario_by_id
from .store import ChatStore


class Completer(Protocol):
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 900,
        temperature: float = 0.1,
    ) -> LLMAnswer: ...


def _norm(text: str) -> str:
    value = (text or "").lower().replace("ё", "е")
    value = re.sub(r"[^\w\s/.-]", " ", value)
    return " ".join(value.split())


def _hit(
    results: list[dict[str, Any]],
    source: str,
    terms: tuple[str, ...],
    min_hits: int,
) -> dict[str, Any]:
    """Проверить, что нужный источник и факты попали в top-k."""
    if not source or not terms:
        return {
            "expected_source": source or None,
            "expected_terms": list(terms),
            "hit": None,
            "rank": None,
            "matched_terms": [],
            "matched_chunk_id": None,
            "top_source": results[0].get("source") if results else None,
        }
    for rank, result in enumerate(results, start=1):
        if str(result.get("source") or "") != source:
            continue
        haystack = _norm(
            " ".join(
                str(result.get(key) or "")
                for key in ("source", "title", "section", "text")
            )
        )
        matched = [term for term in terms if _norm(term) in haystack]
        if len(matched) >= max(1, min_hits):
            return {
                "expected_source": source,
                "expected_terms": list(terms),
                "hit": True,
                "rank": rank,
                "matched_terms": matched,
                "matched_chunk_id": result.get("chunk_id"),
                "top_source": results[0].get("source") if results else None,
            }
    return {
        "expected_source": source,
        "expected_terms": list(terms),
        "hit": False,
        "rank": None,
        "matched_terms": [],
        "matched_chunk_id": None,
        "top_source": results[0].get("source") if results else None,
    }


def _top(results: list[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    return [
        {
            "source": item.get("source"),
            "section": item.get("section"),
            "chunk_id": item.get("chunk_id"),
            "score": item.get("combined_score"),
            "preview": (item.get("text") or "")[:240],
        }
        for item in results[:limit]
    ]


def _memory_note(memory: dict[str, Any]) -> str:
    parts = []
    if memory.get("goal"):
        parts.append(f"Цель: {memory['goal']}")
    if memory.get("constraints"):
        parts.append(f"Ограничения: {memory['constraints']}")
    clarified = memory.get("clarified") or []
    if clarified:
        parts.append("Уже уточнено: " + "; ".join(str(item) for item in clarified[-4:]))
    return "\n".join(parts)


class ChatService:
    def __init__(self, bundle: IndexBundle, llm: Completer, store: ChatStore) -> None:
        self.bundle = bundle
        self.llm = llm
        self.store = store

    def create_session(
        self,
        *,
        goal: str = "",
        constraints: str = "",
        title: str = "Новый диалог",
    ) -> dict[str, Any]:
        return self.store.create_session(
            title=title, goal=goal, constraints=constraints
        )

    async def chat_turn(
        self,
        session_id: str,
        message: str,
        *,
        candidate_k: int = DEFAULT_CANDIDATE_K,
        top_k: int = DEFAULT_TOP_K,
        threshold: float = DEFAULT_THRESHOLD,
    ) -> dict[str, Any]:
        session = self.store.get_session(session_id)
        if session is None:
            raise KeyError("Сессия не найдена")
        history = self.store.messages(session_id)
        restoration = restore_query(message, history, session)
        restored_query = str(restoration["query"])

        original_found = self.bundle.structure.search_variant(
            message,
            VARIANT_BY_ID["hybrid"],
            candidate_k=candidate_k,
            top_k=top_k,
            threshold=threshold,
        )
        answer = await ask_question(
            self.bundle,
            self.llm,
            restored_query,
            candidate_k=candidate_k,
            top_k=top_k,
            threshold=threshold,
            memory_note=_memory_note(session),
        )
        restored_results = answer.get("results") or []
        original_results = original_found.get("results") or []
        comparison = {
            "original": {
                "query": message,
                **_hit(original_results, "", (), 0),
                "count": len(original_results),
                "top": _top(original_results),
            },
            "restored": {
                "query": restored_query,
                **_hit(restored_results, "", (), 0),
                "count": len(restored_results),
                "top": _top(restored_results),
            },
            "restoration": restoration,
        }

        self.store.add_message(
            session_id,
            "user",
            message,
            restored_query=restored_query,
        )
        self.store.add_message(
            session_id,
            "assistant",
            str(answer.get("answer") or ""),
            restored_query=restored_query,
            sources=answer.get("sources") or [],
            quotes=answer.get("quotes") or [],
            retrieval=comparison,
        )
        clarified = (
            f"{message} → {restored_query[:160]}"
            if restoration.get("incomplete")
            else message
        )
        updated = self.store.update_memory(
            session_id,
            goal=session.get("goal") or message,
            clarified=clarified,
        ) or session
        return {
            "session_id": session_id,
            "message": message,
            "answer": answer.get("answer"),
            "sources": answer.get("sources") or [],
            "quotes": answer.get("quotes") or [],
            "restored_query": restored_query,
            "restoration": restoration,
            "retrieval": {
                "original": comparison["original"],
                "restored": comparison["restored"],
            },
            "gate_triggered": answer.get("gate_triggered"),
            "verification": answer.get("verification"),
            "memory": updated,
            "messages": len(self.store.messages(session_id)),
        }

    async def run_scenario(self, scenario_id: str) -> dict[str, Any]:
        scenario = scenario_by_id(scenario_id)
        if scenario is None:
            raise KeyError(f"Сценарий не найден: {scenario_id}")
        session = self.create_session(
            title=scenario.title,
            goal=scenario.goal,
            constraints=scenario.constraints,
        )
        rows: list[dict[str, Any]] = []
        original_hits = 0
        restored_hits = 0
        checked = 0
        sources_present = 0
        goal_ok = True
        constraints_ok = True
        for index, turn in enumerate(scenario.turns, start=1):
            result = await self.chat_turn(session["id"], turn.text)
            answer_sources = result.get("sources") or []
            if answer_sources:
                sources_present += 1
            memory = result.get("memory") or {}
            goal_ok = goal_ok and memory.get("goal") == scenario.goal
            constraints_ok = constraints_ok and (
                memory.get("constraints") == scenario.constraints
            )
            original = result["retrieval"]["original"]
            restored = result["retrieval"]["restored"]
            hit_original = None
            hit_restored = None
            if turn.checks_retrieval:
                checked += 1
                original_hit = _hit(
                    original.get("top") or [],
                    turn.expected_source,
                    turn.expected_terms,
                    turn.min_hits,
                )
                # В сравнении нужны реальные результаты, а не только top-3.
                # Повторяем проверку по сохранённым top-3 и полному ответу.
                original_full = self.bundle.structure.search_variant(
                    result["message"],
                    VARIANT_BY_ID["hybrid"],
                    candidate_k=DEFAULT_CANDIDATE_K,
                    top_k=DEFAULT_TOP_K,
                    threshold=DEFAULT_THRESHOLD,
                )["results"]
                restored_full = self.bundle.structure.search_variant(
                    result["restored_query"],
                    VARIANT_BY_ID["hybrid"],
                    candidate_k=DEFAULT_CANDIDATE_K,
                    top_k=DEFAULT_TOP_K,
                    threshold=DEFAULT_THRESHOLD,
                )["results"]
                original_check = _hit(
                    original_full,
                    turn.expected_source,
                    turn.expected_terms,
                    turn.min_hits,
                )
                restored_check = _hit(
                    restored_full,
                    turn.expected_source,
                    turn.expected_terms,
                    turn.min_hits,
                )
                hit_original = bool(original_check["hit"])
                hit_restored = bool(restored_check["hit"])
                original_hits += int(hit_original)
                restored_hits += int(hit_restored)
                original.update(original_check)
                restored.update(restored_check)
            final_memory = (result.get("memory") or {})
            rows.append(
                {
                    "index": index,
                    "message": result.get("message"),
                    "restored_query": result.get("restored_query"),
                    "incomplete": bool((result.get("restoration") or {}).get("incomplete")),
                    "answer": result.get("answer"),
                    "sources": answer_sources,
                    "quotes": result.get("quotes") or [],
                    "original_hit": hit_original,
                    "restored_hit": hit_restored,
                    "memory_goal": final_memory.get("goal"),
                    "memory_constraints": final_memory.get("constraints"),
                    "messages": result.get("messages"),
                }
            )
        final_memory = self.store.get_session(session["id"]) or session
        return {
            "scenario_id": scenario.id,
            "title": scenario.title,
            "session_id": session["id"],
            "goal": scenario.goal,
            "constraints": scenario.constraints,
            "messages": len(scenario.turns) * 2,
            "user_messages": len(scenario.turns),
            "checked": checked,
            "original_hits": original_hits,
            "restored_hits": restored_hits,
            "original_hit_rate": round(original_hits / checked, 3) if checked else 0.0,
            "restored_hit_rate": round(restored_hits / checked, 3) if checked else 0.0,
            "sources_present": sources_present,
            "goal_preserved": (
                final_memory.get("goal") == scenario.goal and goal_ok
            ),
            "constraints_preserved": (
                final_memory.get("constraints") == scenario.constraints
                and constraints_ok
            ),
            "final_memory": final_memory,
            "turns": rows,
        }

    async def run_all_scenarios(self) -> dict[str, Any]:
        rows = []
        for scenario in SCENARIOS:
            rows.append(await self.run_scenario(scenario.id))
        checked = sum(row["checked"] for row in rows)
        return {
            "scenarios": rows,
            "summary": {
                "scenarios": len(rows),
                "checked": checked,
                "original_hits": sum(row["original_hits"] for row in rows),
                "restored_hits": sum(row["restored_hits"] for row in rows),
                "original_hit_rate": (
                    round(sum(row["original_hits"] for row in rows) / checked, 3)
                    if checked
                    else 0.0
                ),
                "restored_hit_rate": (
                    round(sum(row["restored_hits"] for row in rows) / checked, 3)
                    if checked
                    else 0.0
                ),
                "sources_present": sum(row["sources_present"] for row in rows),
                "goal_preserved": all(row["goal_preserved"] for row in rows),
                "constraints_preserved": all(
                    row["constraints_preserved"] for row in rows
                ),
            },
        }
