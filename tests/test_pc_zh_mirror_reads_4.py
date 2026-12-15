"""The mirror dungeon's nodes on part 4 of 8 of the PC Simplified Chinese stills: each hits what tests/pc_zh_mirror.py lists
for it and no other mirror node (one child reads the part; the other parts are the sibling files)."""

import pytest

import pc_zh_mirror as mirror

PART = 4
reads = mirror.reads_fixture(PART)


@pytest.mark.parametrize("still", mirror.stills(PART))
def test_a_still_hits_the_mirror_nodes_listed_for_it_and_none_other(reads, still):
    assert reads[still] == mirror.EXPECTED[still]
