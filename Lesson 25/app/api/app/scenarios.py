"""Два длинных сценария для проверки диалогового RAG урока 25."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ScenarioTurn:
    text: str
    expected_source: str = ""
    expected_terms: tuple[str, ...] = ()
    min_hits: int = 1
    note: str = ""

    @property
    def checks_retrieval(self) -> bool:
        return bool(self.expected_source and self.expected_terms)


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    goal: str
    constraints: str
    turns: tuple[ScenarioTurn, ...]

    @property
    def incomplete_turns(self) -> list[ScenarioTurn]:
        return [turn for turn in self.turns if turn.checks_retrieval]

    def public(self, *, include_text: bool = True) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "goal": self.goal,
            "constraints": self.constraints,
            "messages": len(self.turns),
            "incomplete": len(self.incomplete_turns),
            "turns": [
                {
                    "text": turn.text if include_text else "",
                    "checks_retrieval": turn.checks_retrieval,
                    "expected_source": turn.expected_source or None,
                    "expected_terms": list(turn.expected_terms),
                    "min_hits": turn.min_hits,
                    "note": turn.note,
                }
                for turn in self.turns
            ],
        }


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        id="pilot",
        title="Пилот AI-Disrupt PDLC в команде",
        goal=(
            "Понять, как внедрить AI-Disrupt PDLC в команду, не меняя текущий "
            "SDLC, и какие метрики DORA покажут результат."
        ),
        constraints=(
            "Только источники из базы; не менять текущий стек; отвечать по-русски "
            "и кратко; решения фиксировать в памяти задачи."
        ),
        turns=(
            ScenarioTurn(
                "Назови четыре контура AI-Disrupt PDLC: намерение, реализация, валидация и управление.",
            ),
            ScenarioTurn(
                "Что такое петля намерения?",
            ),
            ScenarioTurn(
                "А зачем она нужна?",
                "aipdlc_whitepaper.md",
                ("намерен", "спецификац"),
                2,
                "предмет «петля намерения» назван в предыдущей реплике",
            ),
            ScenarioTurn(
                "А какие этапы у неё есть?",
                "aipdlc_whitepaper.md",
                ("discovery", "этап"),
                2,
                "«неё» отсылает к петле намерения",
            ),
            ScenarioTurn(
                "А что является результатом её работы?",
                "aipdlc_whitepaper.md",
                ("результат", "спецификац"),
                2,
                "«её» отсылает к петле намерения",
            ),
            ScenarioTurn(
                "Какие уровни автономии R0–R5 описаны?",
            ),
            ScenarioTurn(
                "А какой уровень выбрать, если агент только предлагает?",
                "aipdlc_whitepaper.md",
                ("r0", "r1"),
                2,
                "уровни R0–R5 названы в предыдущей реплике",
            ),
            ScenarioTurn(
                "Что означает MTTR в наборе метрик DORA?",
            ),
            ScenarioTurn(
                "А DORA туда входит?",
                "aipdlc_whitepaper.md",
                ("mttr", "dora"),
                2,
                "«туда» отсылает к метрикам производительности",
            ),
            ScenarioTurn(
                "Что такое Evidence Bundle?",
            ),
            ScenarioTurn(
                "Зачем нужен Evidence Bundle?",
            ),
            ScenarioTurn(
                "Из каких элементов состоит Evidence Bundle?",
            ),
            ScenarioTurn(
                "Какая версия whitepaper AI-Disrupt PDLC указана?",
            ),
            ScenarioTurn(
                "Какой ГОСТ определяет стадии разработки программ?",
            ),
            ScenarioTurn(
                "Что такое STLC?",
            ),
        ),
    ),
    Scenario(
        id="qa-audit",
        title="Аудит QA-процесса: SDLC, PDLC и STLC",
        goal=(
            "Сравнить SDLC, PDLC и STLC, выбрать стандарты жизненного цикла "
            "и собрать план обучения QA-команды."
        ),
        constraints=(
            "Не менять текущий стек; использовать только базу знаний; "
            "сохранять фокус на QA-процессе и практике новичков."
        ),
        turns=(
            ScenarioTurn(
                "Чем SDLC отличается от PDLC?",
            ),
            ScenarioTurn(
                "Что такое STLC?",
            ),
            ScenarioTurn(
                "А как это связано с тестированием?",
                "diasoft_sdlc.md",
                ("stlc", "тест"),
                2,
                "предмет STLC назван в первой реплике, текущая фраза общая",
            ),
            ScenarioTurn(
                "Какие стандарты жизненного цикла ПО упоминаются?",
            ),
            ScenarioTurn(
                "А какой из них про стадии разработки?",
                "diasoft_sdlc.md",
                ("гост 19.102-77",),
                1,
                "«из них» отсылает к стандартам из предыдущей реплики",
            ),
            ScenarioTurn(
                "А второй стандарт что описывает?",
                "diasoft_sdlc.md",
                ("iso/iec 12207",),
                1,
                "«второй» отсылает к ISO/IEC 12207",
            ),
            ScenarioTurn(
                "Что такое SDLC?",
            ),
            ScenarioTurn(
                "С чего новичку начать обучение тестированию?",
            ),
            ScenarioTurn(
                "А какие качества нужны тестировщику?",
                "qa_bible_intro.md",
                ("качеств", "навык"),
                2,
                "«тестировщик» и тема QA названы в предыдущей реплике",
            ),
            ScenarioTurn(
                "А что делать после теории?",
                "qa_bible_intro.md",
                ("практик", "тестирован"),
                2,
                "«после теории» отсылает к обучению QA из предыдущей реплики",
            ),
            ScenarioTurn(
                "Как выбрать модель жизненного цикла под проект?",
            ),
            ScenarioTurn(
                "Какие этапы жизненного цикла разработки ПО?",
            ),
            ScenarioTurn(
                "Как выбрать модель жизненного цикла под проект?",
            ),
            ScenarioTurn(
                "Что описывает ISO/IEC 12207?",
            ),
            ScenarioTurn(
                "Какие стандарты ISO/IEC 12207 и ГОСТ Р 59793-2021 упоминаются?",
            ),
        ),
    ),
)

SCENARIO_BY_ID = {scenario.id: scenario for scenario in SCENARIOS}


def scenario_by_id(scenario_id: str) -> Scenario | None:
    return SCENARIO_BY_ID.get(scenario_id)
