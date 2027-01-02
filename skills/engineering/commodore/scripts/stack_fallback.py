"""The stack fallback: the engineer's answer that lets a stack run ship without a stack."""

import importlib.util
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("answer_check", HERE / "answer-check.py")
answer_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(answer_check)
schema_check = answer_check.schema_check

QUESTION = "stack-fallback"
LABEL = "Ship without a stack"
ID_MAX = 64


class NotApproved(Exception):
    pass


def run_item(stem, run_name):
    """Whether `stem` is an item id this run can have published."""
    match = re.fullmatch(r".*(-q[1-9][0-9]*)", stem)
    if not match or len(stem) > ID_MAX:
        return False
    suffix = match.group(1)
    return stem == re.sub(r"[^A-Za-z0-9_-]", "-", run_name)[: ID_MAX - len(suffix)] + suffix


def read(path, schema):
    try:
        value = schema_check.load(path)
    except (OSError, ValueError) as error:
        raise NotApproved(f"can't read {path}: {error}") from error
    errors = schema_check.check(schema_check.load(HERE.parent / "references" / schema), value)
    if errors:
        raise NotApproved(f"{path} breaks {schema}: {errors[0]}")
    return value


def answer_to(path, run_name):
    """The answer file that approves the fallback named by `path`; NotApproved with the reason otherwise."""
    if not path.is_absolute():
        raise NotApproved(f"{path} isn't an absolute path")
    if path.suffix != ".json" or not run_item(path.stem, run_name):
        raise NotApproved(f"{path.name} isn't one of this run's items, <run-name>-q<n>.json")
    item = read(path, "admiral-inbox-item.schema.json")
    if item["kind"] != "question" or item["id"] != path.stem:
        raise NotApproved(f"{path} isn't the question item {path.stem}")
    question = {q["id"]: q for q in item["question"]["questions"]}.get(QUESTION)
    if not question or question["multi"] or LABEL not in [o["label"] for o in question["options"]]:
        raise NotApproved(f"{path} needs a single-choice question '{QUESTION}' with the option '{LABEL}'")
    answered = path.with_name(f"{path.stem}.answer.json")
    if not answered.is_file():
        raise NotApproved(f"{path.stem} isn't answered")
    answer = read(answered, "admiral-answer.schema.json")
    errors = answer_check.problems(item, answer)
    if errors:
        raise NotApproved(f"{answered} doesn't answer its item: {errors[0]}")
    given = answer["answers"][QUESTION]
    if given.get("choice") != LABEL or "other" in given:
        raise NotApproved(f"the answer to {path.stem} isn't '{LABEL}' alone")
    return answer


def resolve(run_dir, values):
    """(the approved line, "") or ("", why not) for team.env's STACK_FALLBACK; both empty when it isn't set."""
    setting = values.get("STACK_FALLBACK", "")
    if not setting:
        return "", ""
    try:
        answer = answer_to(Path(setting), Path(run_dir).name)
    except NotApproved as refused:
        return "", f"the stack fallback isn't approved: {refused}"
    note = "".join(c for c in " ".join(answer.get("note", "").split()) if c.isprintable())
    return f"stack fallback: the engineer approved it in {setting}" + (f"; note: {note}" if note else ""), ""
