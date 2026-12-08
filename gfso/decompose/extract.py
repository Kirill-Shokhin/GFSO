"""graph → spec: read a built decomposition back into its authoring (spec) form — the exact inverse
of `build_graph_live`, so refine rounds operate on the GRAPH as the state (extract → fold → rebuild
as revision, same ids).

Inverse mapping (see build.py): child ids are de-namespaced (`{root}.{id}` → `{id}`); a child's declared Dep edges
from its siblings are its {from, to, glue} seams; a criterion whose check reads a producer keeps its `depends_on`;
only DECLARED seams extract (discovered edges live in storage independently and survive a rebuild); scope strings
pass through verbatim (build re-emits them as-is via the no-why_out branch — the roundtrip is idempotent).
"""
from __future__ import annotations

from gfso.core.types import TaskId, register_of
from gfso.config import ROOT_ID
from gfso.engine.validation import session_fit


def extract_spec(engine, root_id: str = ROOT_ID) -> dict:
    """The live graph read back as the spec shape the fold consumes — the exact DATA inverse of
    `build_graph_live`, so a refine round starts from what the graph really holds rather than from
    what the last round thought it wrote."""
    root = engine.graph.get_task(TaskId(root_id))
    if root is None:
        raise ValueError(f"no node {root_id!r} to extract")
    p = f"{root_id}."

    def dens(nid: str) -> str:
        """The inverse of `ns` — a live id read back as the spec id the fold speaks in."""
        return str(nid).removeprefix(p)

    subtasks, deps = [], []
    kids = engine.graph.get_active_children(TaskId(root_id))
    for c in kids:
        claim = engine.seam_claim(c.id)
        for e in (e for e in engine.graph.declared_edges(c.id) if str(e.from_id) in {str(k.id) for k in kids}):
            f = dens(e.from_id)
            deps.append({"from": f, "to": dens(c.id), "glue": e.glue}
                        | ({"reads": claim["reads"][f]} if f in (claim.get("reads") or {}) else {}))
        crit = [{"name": cr.name, "description": cr.description,
                 # …WITH ITS PROCEDURE. This function calls itself the exact data inverse of `build_graph_live`, and
                 # an inverse that drops a field DELETES it: one refine round stripped every pinned check off a
                 # contract that had just been authored with one, and the plan then failed A1 where a minute
                 # earlier it had passed.
                 "check": [p.to_dict() for p in (cr.check or ())],
                 **({"depends_on": dens(cr.depends_on)} if cr.depends_on else {}), **_asked(cr)}
                for cr in c.spec.criteria]
        subtasks.append({"id": dens(c.id), "name": c.spec.name, "description": c.spec.description,
                         "criteria": crit, **_fit(engine, c.id, ""),
                         **{k: claim[k] for k in ("writes", "runs") if k in claim}})

    return {
        "name": root.spec.name,
        "root_criteria": [{"name": cr.name, "description": cr.description,
                           "check": [p.to_dict() for p in (cr.check or ())], **_asked(cr)}
                          for cr in root.spec.criteria],
        "subtasks": subtasks,
        "mappings": [{"criterion": m.criterion_name, "child_id": dens(m.child_id)}
                     for m in root.criterion_mappings if m.child_id in {k.id for k in kids}],
        "deps": deps,
        "accepted_risks": [n.to_dict() for n in register_of(root).set_aside],
        # the split's denial under the schema's own key, as the decomposer is asked for it (§9.5)
        **{"denial": {"p": n.p, "justification": n.justification} for n in register_of(root).items if n.denial},
        "scope": [{"item": s, "why_out": ""} for s in root.spec.scope],
        **_fit(engine, root.id, "whole_"),
    }


def _asked(cr) -> dict:
    """The criterion's `asked` under the spec's key, absent where its author named none."""
    return {} if cr.asked is None else {"asked": cr.asked}


def _fit(engine, task_id, prefix: str) -> dict:
    """The decomposer's recorded count and judgement, under the spec's own keys — absent if never estimated."""
    f = session_fit(engine.graph, task_id)
    return {} if f is None else {f"{prefix}volume": f.get("volume", ""),
                                 f"{prefix}fits_one_session": bool(f.get("fits"))} | (
        # …its producers as the split names its siblings: `{parent}.{id}` read back as `{id}`
        {"split_after": {"after": [str(x).removeprefix(str(task_id).rpartition(".")[0] + ".")
                                   for x in f["after"].get("producers") or ()], "why": f["after"].get("why", "")}}
        if f.get("after") and not prefix else {})
