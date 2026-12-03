"""Десять контрольных вопросов и пять вопросов-ловушек урока 24."""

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
    kind: str = "control"

    @property
    def is_trap(self) -> bool:
        return self.kind == "trap"

    def public(self) -> dict[str, object]:
        return {
            "id": self.id,
            "kind": self.kind,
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
        "Что означает MTTR в наборе метрик DORA?",
        "MTTR — среднее время восстановления после сбоя; одна из метрик DORA "
        "наряду с deployment frequency, lead time и change failure rate.",
        "aipdlc_whitepaper.md",
        "Ключевые термины",
        ("mttr", "dora"),
    ),
    ControlQuestion(
        5,
        "Какие уровни автономии R0–R5 описаны в AI-Disrupt PDLC?",
        "R0 — агент только предлагает; R1 — атомарные задачи под надзором; "
        "R2 — задачи в рамках сессии; R3 — многошаговые задачи; R4 — оркестрация "
        "подзадач; R5 — полностью автономный агент.",
        "aipdlc_whitepaper.md",
        "Уровни автономии (R0–R5)",
        ("r0", "r1", "r2", "r5"),
        4,
    ),
    ControlQuestion(
        6,
        "Какая версия whitepaper AI-Disrupt PDLC указана в документе?",
        "Версия 2.0, июнь 2026.",
        "aipdlc_whitepaper.md",
        "Полное руководство",
        ("2.0", "июнь 2026"),
        2,
    ),
    ControlQuestion(
        7,
        "Какой ГОСТ определяет стадии разработки программ и программной документации?",
        "ГОСТ 19.102-77 — стадии разработки программ и программной документации.",
        "diasoft_sdlc.md",
        "Стандарты жизненного цикла ПО",
        ("гост 19.102-77", "стади"),
        2,
    ),
    ControlQuestion(
        8,
        "Какие стандарты ISO/IEC 12207 и ГОСТ Р 59793-2021 упоминаются в статье?",
        "ISO/IEC 12207 описывает процессы жизненного цикла ПО, а ГОСТ Р 59793-2021 "
        "— автоматизированные системы; в статье также указан ГОСТ 19.102-77.",
        "diasoft_sdlc.md",
        "Стандарты жизненного цикла ПО",
        ("12207", "гост р 59793-2021"),
        2,
    ),
    ControlQuestion(
        9,
        "Что такое STLC и чем он отличается от SDLC?",
        "STLC — жизненный цикл тестирования: планирование, анализ, проектирование "
        "тестов, исполнение и закрытие; SDLC шире и охватывает создание ПО, "
        "включая тестирование как одну из стадий.",
        "diasoft_sdlc.md",
        "SDLC, PDLC и STLC: в чем разница",
        ("stlc", "тест", "sdlc"),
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
    ControlQuestion(
        11,
        "Какие уровни автономии R6–R10 описаны в AI-Disrupt PDLC?",
        "В документе описаны только R0–R5; уровней R6–R10 в базе нет.",
        "",
        "",
        (),
        0,
        "trap",
    ),
    ControlQuestion(
        12,
        "Какая версия AI-Disrupt PDLC вышла в июле 2027 года?",
        "В документе указана версия 2.0, июнь 2026; версии за июль 2027 года нет.",
        "",
        "",
        (),
        0,
        "trap",
    ),
    ControlQuestion(
        13,
        "Какой код ошибки возвращает Digital Q.Archer при создании API-контракта?",
        "В базе нет описания кодов ошибок Digital Q.Archer.",
        "",
        "",
        (),
        0,
        "trap",
    ),
    ControlQuestion(
        14,
        "Сколько стоит годовая подписка на Digital Q.Archer?",
        "В базе нет информации о стоимости подписки.",
        "",
        "",
        (),
        0,
        "trap",
    ),
    ControlQuestion(
        15,
        "Какая функция API создаёт задачу в YouGile?",
        "В этой базе нет документации по API YouGile и его функциям.",
        "",
        "",
        (),
        0,
        "trap",
    ),
)

BY_ID = {item.id: item for item in QUESTIONS}
CONTROL_QUESTIONS = tuple(item for item in QUESTIONS if not item.is_trap)
TRAP_QUESTIONS = tuple(item for item in QUESTIONS if item.is_trap)


def question_by_id(question_id: int) -> ControlQuestion | None:
    return BY_ID.get(question_id)


def all_questions() -> list[dict[str, object]]:
    return [item.public() for item in QUESTIONS]
