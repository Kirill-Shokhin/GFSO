"""The node read the page's panel is built from (`GET /api/tasks/{id}`) carries what the tool door's `get_task` carries.
The route shaped the node itself and lost what the tool served: the panel then showed less than the agent read (ui,
2026-10-26).

CONTROL: shape the route from `task_out` again and the test goes red."""
from __future__ import annotations

from fastapi.testclient import TestClient

import gfso.tools as T
from gfso.api.server import create_app
from gfso.core.types import Mode
from tests.test_an_auto_roots_dispute_is_the_systems import _auto_root, _challenged, _no_l2  # noqa: F401
from tests.test_the_mode_decides_who_holds_what import _engine


def test_the_panel_reads_what_the_tool_door_reads():
    e = _engine(Mode.AUTO)
    _auto_root(e)
    _challenged(e, "root")
    body, tool = TestClient(create_app(e)).get("/api/tasks/root").json(), T.get_task(e, "root")
    assert set(tool) <= set(body), set(tool) - set(body)
    assert body["audit"] and "children" in body
    e.stop()
