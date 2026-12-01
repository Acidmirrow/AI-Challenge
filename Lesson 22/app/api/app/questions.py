"""Десять контрольных вопросов урока 22 и ожидаемые ответы."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ControlQuestion:
    id: int
    question: str
    expected: str
    source: str
    section: str
    terms: tuple[str, ...]
    min_hits: int = 2

    def public(self) -> dict[str, object]:
        return {
            "id": self.id,
            "question": self.question,
            "expected": self.expected,
            "source": self.source,
            "section": self.section,
            "terms": list(self.terms),
            "min_hits": self.min_hits,
        }


QUESTIONS: tuple[ControlQuestion, ...] = (
    ControlQuestion(
        1,
        "Назови четыре контура AI-Disrupt PDLC: намерение, реализация, валидация и управление.",
        "Четыре контура: петля намерения (что и зачем строить), петля реализации "
        "(от спецификации до production), контур валидации и контур управления.",
        "aipdlc_whitepaper.md",
        "Формула-1: четыре контура",
        ("намерен", "реализац", "валидац", "управлен"),
        3,
    ),
    ControlQuestion(
        2,
        "Чем SDLC отличается от PDLC?",
        "PDLC шире SDLC: описывает продукт от гипотезы до ухода с рынка, а SDLC — "
        "инженерный цикл создания и сопровождения ПО внутри этого продукта.",
        "diasoft_sdlc.md",
        "Жизненный цикл ПО: понятия, которые важно не путать",
        ("pdlc", "sdlc", "шире"),
    ),
    ControlQuestion(
        3,
        "Что такое петля намерения?",
        "Первая петля двухпетлевой модели: отвечает на вопрос, что и зачем строить, "
        "и переводит бизнес-замысел в спецификацию.",
        "aipdlc_whitepaper.md",
        "2.2 Петля намерения",
        ("намерен", "зачем", "спецификац"),
    ),
    ControlQuestion(
        4,
        "Какие уровни зрелости L0–L5 описаны в AI-Disrupt PDLC?",
        "L0 — нет систематических ИИ-практик; L1 — эпизодические инструменты; "
        "L2 — регулярное использование; L3 — агентные конвейеры; L4 — зрелая "
        "агентная архитектура; L5 — полностью автономная среда.",
        "aipdlc_whitepaper.md",
        "3.6 Уровни зрелости команды L0–L5",
        ("l0", "l5", "автоном"),
    ),
    ControlQuestion(
        5,
        "Какие уровни автономии R0–R5 описаны в AI-Disrupt PDLC?",
        "R0 — агент только предлагает; R1 — атомарные задачи под надзором; "
        "R2 — задачи в рамках сессии; R3 — многошаговые задачи; R4 — оркестрация "
        "подзадач; R5 — полностью автономный агент.",
        "aipdlc_whitepaper.md",
        "Уровни автономии (R0–R5)",
        ("r0 —", "r1 —", "r2 —", "r5 —"),
    ),
    ControlQuestion(
        6,
        "Что такое Evidence Bundle?",
        "Проверочный пакет артефактов, подтверждающих соответствие результата "
        "требованиям; контракт завершения агентной задачи.",
        "aipdlc_whitepaper.md",
        "2.11 Eval-driven development и evidence bundle",
        ("evidence bundle", "артефакт", "требован"),
    ),
    ControlQuestion(
        7,
        "Какие стандарты жизненного цикла ПО упоминаются в статье?",
        "ISO/IEC 12207 (ГОСТ Р ИСО/МЭК 12207), ГОСТ Р 59793-2021 для "
        "автоматизированных систем и ГОСТ 19.102-77 для стадий разработки программ.",
        "diasoft_sdlc.md",
        "Стандарты жизненного цикла ПО",
        ("iso/iec 12207", "гост р 59793", "гост 19.102"),
    ),
    ControlQuestion(
        8,
        "Что такое STLC и чем он отличается от SDLC?",
        "STLC — жизненный цикл тестирования: планирование, анализ, проектирование "
        "тестов, исполнение и закрытие; SDLC шире и охватывает создание ПО, "
        "включая тестирование как одну из стадий.",
        "diasoft_sdlc.md",
        "SDLC, PDLC и STLC: в чем разница",
        ("stlc", "тест", "sdlc"),
    ),
    ControlQuestion(
        9,
        "Что такое AI SDLC?",
        "Версия SDLC, в которой ИИ встроен в шаги жизненного цикла: требования, "
        "проектирование, код, тестирование и сопровождение.",
        "diasoft_sdlc.md",
        "AI SDLC и AI PDLC",
        ("ai sdlc", "цикл", "искусственн"),
    ),
    ControlQuestion(
        10,
        "С чего новичку начать обучение тестированию по QA Bible?",
        "С базового курса по Computer Science и теории тестирования, затем практика "
        "на реальных проектах, чтение документации и постепенное углубление в "
        "автоматизацию.",
        "qa_bible_intro.md",
        "С чего начать обучение и куда развиваться?",
        ("курс", "практик", "тестирован"),
    ),
)

BY_ID = {item.id: item for item in QUESTIONS}


def question_by_id(question_id: int) -> ControlQuestion | None:
    return BY_ID.get(question_id)


def all_questions() -> list[dict[str, object]]:
    return [item.public() for item in QUESTIONS]
