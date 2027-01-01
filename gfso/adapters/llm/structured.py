"""Provider-agnostic structured-output machinery — OURS, not the transport's.

No provider is trusted to enforce a schema: the instruction appends the JSON schema to the user
content, and `parse` validates the reply (fenced block preferred, read by `_loads`). Every LLMProviderPort adapter
(headless Anthropic, generic OpenAI-compatible) composes these same three pieces, which is what
makes the one-shot layer provider-portable by construction.
"""
from __future__ import annotations

import json
import re

# Every fenced block, each matched up to its OWN closing fence. A greedy single match spanned from
# the first fence to the last, so a reply that emitted more than one block (observed live: models
# echo the schema, then answer) parsed as nothing — and a checker with no verdict is a checker that
# silently fails closed. Every block is read; those that satisfy the schema are the reply's answers (`_whole_answers`).
FENCED = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)

#: a backslash and what it escapes, read as JSON's own lexer reads them: `\u` only with its four hex digits
_ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)", re.S)
#: the parser's words for an escape JSON does not have — `\u` with no four hex digits after it is the second
_UNKNOWN_ESCAPE = ("Invalid \\escape", "Invalid \\uXXXX escape")


def _kept(m: re.Match) -> bool:
    return len(m[1]) == 5 or m[1] in "\"\\/bfnrt"


def kept_escapes(raw: str) -> str:
    """`raw` with every escape JSON does not have written so it reads as its two literal characters — a model quoting
    `\\xNN` in prose made a whole report unread (s18b2), and so did `\\u` with no hex after it (a path, `\\user`). It
    changes no valid document: there every backslash starts an escape JSON has."""
    return _ESCAPE.sub(lambda m: m[0] if _kept(m) else "\\\\" + m[1], raw)


def _as_written(raw: str, pos: int) -> int:
    """The position in `raw` of `pos` in `kept_escapes(raw)`: the parser's diagnostic after the repair pointed into the
    repaired text, one column right of the model's for every backslash the repair added before it."""
    added = 0
    for m in _ESCAPE.finditer(raw):
        if m.start() + added >= pos:
            break
        added += not _kept(m)
    return pos - added


def _loads(raw: str, **kw):
    """`json.loads` as every structured reply is read — control characters inside strings kept, an escape JSON does not
    have kept as written (`kept_escapes`); a failure after that repair is located in `raw`, as the model wrote it."""
    try:
        return json.loads(raw, strict=False, **kw)
    except json.JSONDecodeError as e:
        if e.msg not in _UNKNOWN_ESCAPE:
            raise
    try:
        return json.loads(kept_escapes(raw), strict=False, **kw)
    except json.JSONDecodeError as e:
        raise json.JSONDecodeError(e.msg, raw, _as_written(raw, e.pos)) from None


RETRY_SUFFIX = ("\n\nYour previous output could not be parsed against the schema "
                "(missing required keys or invalid JSON). Re-emit the ONE fenced json "
                "object, complete and valid.")


def why_unread(text: str, schema: dict) -> str:
    """What the parser met in a reply it could not read — the JSON error and where, with the text around it, the
    required keys it lacks, or that its answers differ — '' where it met nothing wrong. One reading for the retry that
    tells the model and the record that tells the issuer: the record held only the text's last 400 characters, which
    ended a valid object, and the cause of a stranger's unread report (s17c) was lost with the text before them."""
    # …in the candidate the parser tried: the fenced block, else the object after the prose, else from its first brace
    t = (text or "").strip()
    blocks = [m.group(1) for m in FENCED.finditer(t)] or _bare_objects(t) or [t[t.find("{"):] if "{" in t else t]
    required, broken, obj = (schema or {}).get("required", ()), "", None
    try:
        obj = _loads(max(blocks, key=len))          # as the parser it explains reads
    except json.JSONDecodeError as e:
        broken = (f"The JSON is invalid: {e.msg} at line {e.lineno} column {e.colno}, here: "
                  f"{json.dumps(e.doc[max(0, e.pos - 160):e.pos + 60], ensure_ascii=False)}")
    # …where no key is required, the pieces of one broken object may read as answers: it is told what broke it
    if (required or not broken) and len(_whole_answers(text, schema or {})) > 1:
        return "The reply holds more than one whole answer and they differ, so none was read: give only the final one."
    missing = [k for k in required if not isinstance(obj, dict) or k not in obj]
    return broken or (f"The object lacks the required keys: {', '.join(missing)}." if missing else "")


def retry_suffix(text: str, schema: dict) -> str:
    """The retry, with WHAT failed in the reply (`why_unread`). Told only "could not be parsed", a model re-emitted the
    same reply — a plan's fold dropped the closers after every probe carrying `inputs`, six calls of six (E3 c_compiler,
    own plan, 2026-10-23)."""
    why = why_unread(text, schema)
    return RETRY_SUFFIX + (f"\n{why}" if why else "") + (
        "\nA common cause is a closing `]` or `}` left out after a nested list (a probe's `inputs`, a criterion's "
        "`check`): close every array and object you open." if why.startswith("The JSON is invalid") else "")


#: The retry when the first answer was CUT at the output limit (`stop_reason == "max_tokens"`): asked again for the
#: whole object, a model meets the same limit again — the retry used to repeat the full request unchanged.
RETRY_SHORTER = ("\n\nYour previous output was cut off at the output-length limit before the json object closed. "
                 "Re-emit the ONE fenced json object, complete and valid, and SHORTER: terse descriptions, no "
                 "restated goal text, nothing repeated between fields — every required key and every item kept.")


def schema_instruction(schema: dict) -> str:
    """The sentence appended to a prompt that makes the model answer in a schema we can parse.

    One owner, because every verb that reads structure appends it: two spellings would be two
    contracts with the model, and the parse failure they cause is charged to the caller's round."""
    return (
        "\n\n# OUTPUT FORMAT (mechanical requirement, not content guidance)\n"
        "Return your answer as ONE fenced ```json code block containing a single object that conforms "
        "to this JSON schema (every `required` key present, exact key names):\n"
        f"```json\n{json.dumps(schema)}\n```"
    )


def _bare_objects(text: str) -> list:
    """Every top-level `{...}` in the text (`_object_spans`)."""
    return [text[a:b] for a, b, _ in _object_spans(text)]


def _object_spans(text: str) -> list:
    """(start, end, left open?) of every top-level `{...}` in the text, brace-balanced and string-aware, in order, and of
    one nothing closes, up to the next fence.

    Not a JSON parser and not a repairer: it only decides where an object STARTS and ENDS so the
    real parser can be handed a clean candidate. A quoted brace inside a probe command
    (`grep -c "^}" file`) is exactly why this counts strings and escapes rather than regexing.
    """
    out, i, n = [], 0, len(text)
    while True:
        start = text.find("{", i)
        if start < 0:
            return out
        depth, j, in_str, esc = 0, start, False, False
        while j < n:
            ch = text[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    out.append((start, j + 1, False))
                    break
            j += 1
        if depth != 0:                     # left open: nothing balances it before the next fence, and a repair may read it
            end = fence if (fence := text.find("```", start)) > 0 else n
            out.append((start, text.rfind("}", start, end) + 1 or end, True))
            j = end
        i = j + 1


def holds_an_object(text: str) -> bool:
    """Does the text carry a JSON object — the shape every structured answer of this system takes?"""
    for cand in _bare_objects(text or ""):
        try:
            if isinstance(_loads(cand), dict):
                return True
        except ValueError:
            continue
    return False


def parse_structured(text: str, schema: dict):
    """The reply's one answer: the dict carrying the schema's `required` keys, or None — where none does, or where the
    reply holds several that differ.

    TWO ANSWERS ARE NO ANSWER. A model answers, reconsiders in the same reply and writes a second whole object: five
    replies of 971 to one question, each corrected from «not stated» to «stated», and the first was read. Nor is the last
    one read: every verdict comes through here, and a FAIL followed by a PASS would become a PASS. Read as nothing, a
    reply gives neither a verdict nor a cut, and its caller asks again or holds, as for any reply it could not read."""
    answers = _whole_answers(text, schema)
    return answers[0] if len(answers) == 1 else None


def _whole_answers(text: str, schema: dict) -> list:
    """The different answers of the reply, by value, in order.

    Candidates: each fenced block, then the bare text, then each object in it. Trying them all is what makes a
    schema-echo (or any preamble block) harmless — it parses as JSON but lacks the required keys, so it is no answer."""
    # …AND THE BALANCED OBJECTS IN THE BARE TEXT, which is the shape that actually cost
    # money. Fenced blocks were handled and so was a bare payload; what was not is a report that
    # writes a sentence first and then emits its JSON WITHOUT a fence — `json.loads` sees the
    # prose and fails, the engine records no verdict, and the node waits for a validation that
    # was sitting in the reply. Measured on two honest runs the same afternoon (2026-09-05):
    # after the coverage-discipline refusals fell to zero, THIS became the dominant reason a
    # paid validation round decided nothing — two of the two runs hit it, one twice.
    # Balanced braces, string-aware: a substring found by regex would split on the first `}`
    # inside a quoted probe command. Malformed JSON still fails, save the closers `_restored` identifies.
    text = (text or "").strip()
    objects, taken, found = _object_spans(text), [], []
    fenced, bare = [m.span(1) for m in FENCED.finditer(text)], [(0, len(text)), *((a, b) for a, b, _ in objects)]
    # as written first; then the closers its schema places, before `_restored`'s narrower lift — which, first, nested a
    # validator's later entries inside an earlier entry's probe list (critic, fuzz: 19 of 600, 0 in this order)
    for read in (_parsed, lambda raw: _closed(raw, schema), lambda raw: _restored(raw, schema)):
        for spans in (fenced, bare):
            # …where no key is required nothing tells an answer from an object quoted in prose (`prints {}`): the fenced
            # ones are the answers then, as the format asks
            if taken and spans is bare and not schema.get("required"):
                break
            for a, b in spans:
                # …each stretch of the text by the first pass that reads it, and every stretch: the passes ended at the
                # first answer found, and a FAIL with one trailing comma, read when it stood alone, gave way to the PASS
                # after it
                if not any(a < d and c < b for c, d, _ in taken) and isinstance(obj := read(text[a:b]), dict) and _answers(
                        obj, schema):
                    taken.append((a, b, obj))
    # …from the first object left open on, a bare object may differ from an answer and is none by itself: where that one
    # ends nobody can say, and a FAIL cut short gave way to the PASS after it
    cut = min((a for a, _, left_open in objects if left_open), default=len(text))
    for *_, obj in taken:
        found += [obj] if obj not in found else []
    return found if len(found) > 1 or any(a < cut or (a, b) in (*fenced, bare[0]) for a, b, _ in taken) else []


def _parsed(raw: str):
    try:
        return _loads(raw)
    except ValueError:
        return None


def _restored(raw: str, schema: dict):
    """`raw` with the closers put back that a sunk top-level field names, parsed — else None.

    Haiku writes the last entry's probes, closes them, and goes straight on to the report's own `seams` and
    `failed_criteria` — the entry and the `per_criterion` list left open — in about one long batch report of five (23 of
    the 25 unreadable batch reports kept from two rows), and the batch was run again whole: two minutes on the root's
    critical path (GB_coreutils_tmsy21348). Read only where that is what the text says: inside an entry of a list, a
    field the schema keeps only at the top, followed at that level by such fields alone, none already written at the
    top — then the entry and the list closed before the comma that precedes it, and nothing else moves. A report cut
    short, or broken any other way, stays unread (critic over the first form: a cut reply had its fields lifted and a
    top-level word overwritten); what parses is still held to the schema by the caller."""
    top, keys = _top_only_keys(schema), _keys(raw)
    sunk = next((k for k in keys if len(k[1]) > 1 and k[2] in top), None)
    if sunk is None or sunk[3] is None or sunk[1][1] != "[":
        return None
    # …in a list the schema REQUIRES and whose entries declare their fields: elsewhere an undeclared field is no evidence
    # of where it belongs (critic: a cut reshape's `children` and a patch's subtasks had their fields lifted)
    held = next((k[2] for k in reversed(keys) if k[0] < sunk[0] and len(k[1]) == 1), None)
    if held not in (schema.get("required") or ()) or not ((schema["properties"].get(held) or {}).get("items") or {}).get(
            "properties"):
        return None
    after = [k[2] for k in keys if k[0] >= sunk[0] and k[1] == sunk[1]]
    if not set(after) <= top or len(after) != len(set(after)) or set(after) & {k[2] for k in keys if len(k[1]) == 1}:
        return None
    closers = "".join("]" if c == "[" else "}" for c in reversed(sunk[1][1:]))
    return _parsed(raw[:sunk[3]] + closers + raw[sunk[3]:])


def _top_only_keys(schema: dict) -> set:
    """The schema's top-level fields that no nested object declares."""
    props = schema.get("properties") or {}
    return set(props).difference(*(_field_names(v) for v in props.values()))


def _field_names(s: dict) -> set:
    """Every field name declared anywhere under schema `s`."""
    props = s.get("properties") or {}
    return set(props).union(*(_field_names(v) for v in [*props.values(), *([s["items"]] if s.get("items") else [])]))


def _keys(raw: str) -> list:
    """[(where, the containers open around it, key, the comma before it, their frames)] for every object key outside
    strings; a frame is (its opener, the key it is the value of, the comma before it opened, the keys it held so far)."""
    out, stack, frames, in_str, esc, comma, start, last = [], [], [], False, False, None, 0, None
    for i, ch in enumerate(raw):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
                if raw[i + 1:i + 40].lstrip().startswith(":"):
                    last = raw[start + 1:i]
                    out.append((start, "".join(stack), last, comma, [tuple(f) for f in frames]))
                    if frames:
                        frames[-1][3] += 1
        elif ch == '"':
            in_str, start = True, i
        elif ch in "[{":
            frames.append([ch, last if stack and stack[-1] == "{" else None, comma, 0])
            stack.append(ch)
        elif ch in "]}" and stack:
            stack.pop()
            frames.pop()
        elif ch == ",":
            comma = i
    return out


def _closed(raw: str, schema: dict, rounds: int = 200):
    """`raw` with every closer it left out put back where its schema places the next key, parsed — else None. A model
    closes a probe carrying `inputs` and opens the next criterion inside the last one's `check`: the JSON stays grammatical
    until its end, so it fails only there, and a whole plan's fold failed six calls of six — then no goal at all (E3
    c_compiler, own plan, 2026-10-23). Each round puts back the closers before the first key its object's schema does not
    declare and an enclosing level's does; a reply cut short, or broken any other way, stays unread."""
    raw = _no_trailing_commas(raw)
    for _ in range(rounds):
        twice: list = []

        def _pairs(pairs):
            d = dict(pairs)
            if len(d) != len(pairs):
                twice.append(d)
            return d
        try:
            obj = _loads(raw, object_pairs_hook=_pairs)
        except ValueError:
            obj = None
        if obj is not None:
            # …unless a key now stands twice in an object below the top: the repair merged two items into one — a
            # subtask opened by a key its criteria declare too became the last one's criterion, and a whole subtask was
            # lost (critic, fuzz: 22 wrong objects of 3,600, none after this). Twice at the top is the model's own: it
            # wrote the whole's volume again at the end.
            return None if any(o is not obj for o in twice) else obj
        if (at := _misplaced(raw, schema)) is None:
            return None
        raw = raw[:at[0]] + at[1] + raw[at[0]:]
    return None


def _misplaced(raw: str, schema: dict):
    """(where, the closers) for the first key its object's schema does not declare while an enclosing level's does —
    the object's first key belongs to a list's next item, any other key to an enclosing object — or None."""
    for _, _, key, comma, frames in _keys(raw):
        # …a quoted phrase before a colon outside any container is prose, not a key: a handover note's `- "x": refuted`
        # raised here and took the session's booking with it (GB_c_compiler_ctx3b1285_10301332)
        if not frames:
            continue
        schemas = _frame_schemas(frames, schema)
        props = schemas[-1].get("properties") if schemas else None
        if props is None or key in props:
            continue
        top = frames[-1]
        for j in range(len(frames) - 2, -1, -1):
            if not top[3] and frames[j][0] == "[" and key in ((schemas[j].get("items") or {}).get("properties") or {}):
                return (top[2], _shut(frames[j + 1:-1])) if top[2] is not None else None
            if top[3] and frames[j][0] == "{" and key in (schemas[j].get("properties") or {}):
                return (comma, _shut(frames[j + 1:])) if comma is not None else None
        return None
    return None


def _frame_schemas(frames: list, schema: dict) -> list:
    """The schema each open container is written against, outermost first."""
    out = [schema or {}]
    for parent, f in zip(frames, frames[1:]):
        s = out[-1]
        out.append((s.get("items") if parent[0] == "[" else (s.get("properties") or {}).get(f[1])) or {})
    return out


def _shut(frames: list) -> str:
    return "".join("]" if f[0] == "[" else "}" for f in reversed(frames))


def _no_trailing_commas(raw: str) -> str:
    """`raw` without a comma that closes a list or an object — outside strings only: embedded source has `,]` in it."""
    out, in_str, esc = [], False, False
    for i, ch in enumerate(raw):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "," and raw[i + 1:].lstrip()[:1] in ("]", "}"):
            continue
        out.append(ch)
    return "".join(out)


def _answers(obj: dict, schema: dict) -> bool:
    """Is this object the reply, or something else that also happens to be JSON?

    The required keys are the discriminator wherever there are any. WHERE THERE ARE NONE they say
    nothing — `all(... for k in [])` is true of every object — and the docstring's protection ("an
    echo parses as JSON but lacks the required keys, so it is skipped") is then vacuous. That is not
    a corner: the two PATCH schemas make every field optional on purpose, because a corrective round
    re-emits only what it changes, and those are exactly the schemas the refinement rounds use.
    Probed 2026-09-07: against the fold schema, a schema echo placed before the real answer WINS,
    and so does any unrelated object (`{"note": "nothing"}`); against a schema with required keys
    the real answer wins — the control that pins the mechanism to the empty list.

    With nothing required, what still separates a reply from a bystander is the schema's own
    VOCABULARY: a reply speaks the declared fields, an echo speaks `type` and `properties`. An empty
    object stays a reply, because "nothing to change" is the one honest answer a patch can give and
    refusing it would turn a converged round into a failed call.
    """
    required = schema.get("required") or ()
    if required:
        return all(k in obj for k in required)
    return not obj or bool(set(obj) & set(schema.get("properties") or ()))
