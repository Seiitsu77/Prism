"""Prints what the 6B trial says in each agreed state, and the table that traces each sentence of S3. All invented.

    app/.venv/Scripts/python -B -m tests.agent.phase6b_show
"""
import tempfile

from tests.agent.phase6b_advisor import LOCALES, lookup, render, render_trial, write
from tests.agent.phase6b_cases import STATES, run_trial, state
from tests.integration import pinned


def held(ref, one, ranked):
    found = lookup(ref, one, ranked)
    if ref.startswith("v3."):
        return "；".join(f"{factor['channel']} " + " ".join(f"{part}={value:.4f}" for part, value in factor["contributions"].items()) for factor in found["factors"]) or "冷启动，无贡献"
    if ref.endswith("premise"):
        return "已核对的梗概"
    return {True: "有效", None: "没有记录"}.get(found, found) if not isinstance(found, tuple) else "、".join(found)


def table(one, ranked, locale):
    print("| 句子 | 类型 | 依据 |\n|---|---|---|")
    for answer in ("pick", "alternative"):
        for text, claims in write(one, ranked, locale, answer):
            places = [(claim.kind, "；".join(f"`{ref}`" for ref in claim.refs)) for claim in claims]
            print(f"| {text} | {'<br>'.join(kind for kind, _ in places)} | {'<br>'.join(refs for _, refs in places)} |")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        parts = pinned.load(directory)
        for name, one in {**STATES, "S3，取消 Like": state(taste=True, tonight=True, liked=[]), "S0，取消 Like": state(liked=[])}.items():
            ranked = run_trial(parts, one)
            print(f"\n## {name}：{', '.join(ranked['order']) or '空'}")
            for locale in LOCALES:
                told = render_trial(one, ranked, locale)
                print(f"\n{told['reply']}\n\n> {told['alternative']}\n\n> {render(one, ranked, locale, 'why')['reply']}")
        one, ranked = STATES["S3"], run_trial(parts, STATES["S3"])
        for locale in LOCALES:
            print(f"\n## S3 {locale}\n")
            table(one, ranked, locale)
        places = dict.fromkeys(ref for part in render_trial(one, ranked, "en")["basis"] for ref in part["refs"])
        print("\n| 定位符 | 现在的值 |\n|---|---|")
        for ref in places:
            print(f"| `{ref}` | {held(ref, one, ranked)} |")
