"""EA's LOC string files, on hand-built ones."""

from __future__ import annotations

import struct

import pytest

from retro_roster_patcher.formats import ea_loc


def _loc(texts, *, index=True, slack=0):
    """A `LOCH` file of `texts`, with a `LOCI` (id -> index) chunk or not, and
    `slack` spare zero bytes at the end of its `LOCL`."""
    body = b"".join(t.encode("utf-16-le") + b"\0\0" for t in texts)
    offsets, at = [], 16 + 4 * len(texts)
    for t in texts:
        offsets.append(at)
        at += 2 * len(t) + 2
    locl_size = 16 + 4 * len(texts) + len(body) + slack
    locl = b"LOCL" + struct.pack("<III", locl_size, 0, len(texts))
    locl += struct.pack(f"<{len(texts)}I", *offsets) + body + bytes(slack)
    loci = b""
    if index:
        pairs = b"".join(struct.pack("<HH", 100 + i, i) for i in range(len(texts)))
        loci = b"LOCI" + struct.pack("<III", 16 + len(pairs), len(texts), 0) + pairs
    head = b"LOCH" + struct.pack("<IIII", 0x14, 1, 1, 0x14 + len(loci))
    return head + loci + locl


TEXTS = ["Accept", "BOS", "Red Sox", "Accept", "Boston Red Sox", "SF"]


@pytest.mark.parametrize("index", [True, False])
def test_strings_reads_every_text_in_index_order(index):
    assert ea_loc.strings(_loc(TEXTS, index=index)) == TEXTS


def test_an_unchanged_file_is_returned_as_it_was():
    data = _loc(TEXTS)
    assert ea_loc.replace(data, {}) == data
    assert ea_loc.replace(data, {1: "BOS"}) == data


def test_a_longer_text_takes_the_room_of_shared_duplicates_and_keeps_the_length():
    data = _loc(TEXTS)
    out = ea_loc.replace(data, {1: "DNA", 5: "YOM", 2: "BayStar"})
    assert out is not None and len(out) == len(data)
    assert ea_loc.strings(out) == ["Accept", "DNA", "BayStar", "Accept", "Boston Red Sox", "YOM"]
    assert out[: out.index(b"LOCL")] == data[: data.index(b"LOCL")]


def test_texts_that_do_not_fit_leave_the_file_alone():
    assert ea_loc.replace(_loc(TEXTS), {5: "Yokohama DeNA BayStars"}) is None


def test_spare_bytes_at_the_end_are_room_too():
    out = ea_loc.replace(_loc(TEXTS, slack=40), {5: "Yokohama DeNA BayStars"})
    assert out is not None and ea_loc.strings(out)[5] == "Yokohama DeNA BayStars"


@pytest.mark.parametrize("data", [b"", b"NOPE" + bytes(40), _loc(TEXTS)[:30]])
def test_malformed_files_are_refused(data):
    with pytest.raises(ea_loc.LocError):
        ea_loc.strings(data)
