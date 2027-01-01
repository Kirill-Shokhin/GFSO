"""What a criterion reads once the part that produced it left the plan. A criterion that references another task's result is a Dep edge
from that task (§2.7): where the plan itself names the part that is the producer now, the criterion reads that one. Elsewhere it stands as
written, naming none, and the plan's review says so: what a dependency carries is reported, and holds nothing (§8.6, §20.10)."""
from __future__ import annotations

from gfso.config import ROOT_ID

from .cuts import Cuts, stands_whole
from .seams import waves

#: what a review's line on such a criterion opens with, as its other lines that gate nothing do
REPORTED = "[reported, not gating — a dependency]"


def _local(ref) -> str:
    """A part as the file names it, from its id under the goal's."""
    return str(ref or "").removeprefix(f"{ROOT_ID}.")


def with_producers(spec: dict, cuts: Cuts) -> tuple[dict, list[str]]:
    """(the plan `spec` the rounds of `cuts` left, no criterion of it reading a part it has not; a line on each that read one which left,
    with no part named as its producer). The plan names one where a single part holds the gone one's whole text, word for word."""
    parts = {str(k.get("id")): k for k in spec.get("subtasks") or ()}
    had = {(str(k.get("id")), c.get("name")): _local(c.get("depends_on")) for k in (cuts.began or {}).get("subtasks") or () for c in k.get("criteria") or ()}
    deps, lost, seamed = [*(spec.get("deps") or ())], [], {(d.get("from"), d.get("to")) for d in spec.get("deps") or ()}
    edges = [*deps, *({"from": _local(c["depends_on"]), "to": i} for i, k in parts.items() for c in k.get("criteria") or () if c.get("depends_on"))]

    def reads(part: str, c: dict) -> dict:
        """The criterion `c` of `part`, reading a part of the plan or none."""
        bare, was = {k: v for k, v in c.items() if k != "depends_on"}, _local(c.get("depends_on")) or had.get((part, c.get("name")))
        if not was or was in parts:
            return {**bare, "depends_on": was} if c.get("depends_on") else c
        gone = cuts.gone.get((was, 0))
        whole = [i for i, k in parts.items() if gone and stands_whole(gone["description"], k.get("description"))]
        if whole == [part]:             # …merged into its own reader, it is that part's own work
            return bare
        seam = {"from": whole[0], "to": part, "glue": c.get("description") or ""} if len(whole) == 1 else None
        # …one that waits on the reader, by the seams written before this one too, would make a ring of the plan (§2.7)
        if seam is None or sum(map(len, waves({**spec, "deps": [*edges, seam]}))) < len(parts):
            lost.append(f"{REPORTED} criterion {c.get('name')} of {part} read the result of {was}, which "
                        f"{'left the plan' if gone else 'is no part of it'}; no part is named as giving it")
            return bare
        edges.append(seam)
        if (whole[0], part) not in seamed:
            seamed.add((whole[0], part))
            deps.append(seam)
        return {**bare, "depends_on": whole[0]}
    kids = [{**k, "criteria": [reads(str(k.get("id")), c) for c in k.get("criteria") or ()]} for k in spec.get("subtasks") or ()]
    return {**spec, "subtasks": kids, "deps": deps} if kids else spec, lost


def reported(review: dict) -> list[str]:
    """Those lines of a plan file's `review`."""
    return [x for x in str(review.get("semantic_findings") or "").splitlines() if x.startswith(REPORTED)]
