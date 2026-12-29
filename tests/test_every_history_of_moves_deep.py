"""THE SAME RULE, DEEPER AND ON THE OTHER STORE (`tests/test_no_history_brings_container_work_to_the_host.py`, whose walk and family
these are): every history of the walk's ten kinds of move eleven deep, and the family and the signed FAILs on the memory store. Apart from that file
because it takes minutes: that one is a criterion's pin under a bound a loaded machine must meet, this one is no criterion's."""
from __future__ import annotations

import pytest

from tests.test_no_history_brings_container_work_to_the_host import CELLS, SIGNED, a_cell, a_signed_fail, walked
from tests.two_machines import store, two_repositories, world  # noqa: F401


#: at eleven the design critic's model of these moves made 23478
@pytest.mark.parametrize("store, depth, moves", [("memory", 11, 23478), ("sqlite, no file", 11, 23478)], indirect=["store"])
def test_the_walk_eleven_moves_deep(world, depth, moves):  # noqa: F811
    walked(world, depth, moves)


@pytest.mark.parametrize("carrier, who", CELLS)
def test_a_cell_of_the_family_on_the_memory_store(world, carrier, who):  # noqa: F811
    a_cell(world, carrier, who)


@pytest.mark.parametrize("who, lost", SIGNED)
def test_a_fail_signed_by_each_on_the_memory_store(world, who, lost):  # noqa: F811
    a_signed_fail(world, who, lost)
