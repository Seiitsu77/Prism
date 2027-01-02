"""Prints what the 6C trial says in both groups, the sentences of 0111 with their basis, and both conversations. All invented.

    app/.venv/Scripts/python -B -m tests.agent.phase6c_show
"""
import tempfile

from tests.agent.phase6c_advisor import LOCALES, render_trial, verify, write
from tests.agent.phase6c_cases import STATES, VARIANTS, run_trial
from tests.agent.phase6c_session import SCRIPT, Desk
from tests.integration import pinned


def states(parts):
    for (digits, one), variant in ((one, variant) for one in STATES.items() for variant in VARIANTS):
        ranked = run_trial(parts, one, variant)
        for locale in LOCALES:
            told = render_trial(one, ranked, locale, variant)
            print(f"\n## {digits} {variant} {locale}：{', '.join(told['order']) or '空'} · {told['preference_mode']}\n\n{told['reply']}\n\n> {told['alternative']}")


def table(parts, digits, variant):
    one, ranked = STATES[digits], run_trial(parts, STATES[digits], variant)
    checked = verify(one, ranked, variant)
    print(f"\n## {digits} {variant}\n\n| 句子 | 依据 |\n|---|---|")
    for answer in ("pick", "alternative"):
        for (zh, claims), (en, _) in zip(*(write(one, checked, locale, answer) for locale in LOCALES), strict=True):
            print(f"| {zh}<br>{en} | {'<br>'.join(claim.kind + '：' + '、'.join(f'`{ref}`' for ref in claim.refs) for claim in claims)} |")


def evenings(parts):
    for variant in VARIANTS:
        for locale, lines in SCRIPT.items():
            desk = Desk(lambda state, group: run_trial(parts, state, group), variant)
            desk.unlike("f2")
            session = desk.open()
            desk.confirm(session, "taste")
            desk.confirm(session, "tonight")
            print(f"\n## {variant} {locale}")
            for text in lines:
                told = desk.say(session, text, locale)
                print(f"\n> {text}\n\n{told['reply']}（{', '.join(told['order'])} · {told['preference_mode']}）")
            desk.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        loaded = pinned.load(directory)
        states(loaded)
        table(loaded, "0111", "direct")
        table(loaded, "0101", "direct")
        evenings(loaded)
