import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, os.pardir)
sys.path.insert(0, ROOT)

import pixiv_novel_items as I                                # noqa: E402


def _resp(exists, deleted=False):
    if exists:
        return json.dumps({"error": False, "body": {"content": "x"}}).encode()
    if deleted:
        return json.dumps({"error": True, "message": "deleted"}).encode()
    return json.dumps({"error": True, "message": ""}).encode()


def test_novel_exists_true_for_ok_response(monkeypatch):
    monkeypatch.setattr(I, "fetch", lambda url, log=print: (200, _resp(True)))
    assert I.novel_exists(100) is True


def test_novel_exists_true_for_deleted_response(monkeypatch):
    monkeypatch.setattr(I, "fetch", lambda url, log=print: (200, _resp(False, deleted=True)))
    assert I.novel_exists(100) is True


def test_novel_exists_false_for_never_issued(monkeypatch):
    monkeypatch.setattr(I, "fetch", lambda url, log=print: (200, _resp(False)))
    assert I.novel_exists(999999999) is False


def test_detect_frontier_coarse_then_fine_search(monkeypatch):
    REAL_FRONTIER = 12_000_000
    calls = []

    def fake_exists(nid, log=print):
        calls.append(nid)
        return nid <= REAL_FRONTIER

    monkeypatch.setattr(I, "novel_exists", fake_exists)
    frontier = I.detect_frontier(seed=1, margin=0, coarse_step=5_000_000,
                                 confirm_run=5)
    # confirm_run=5 binary search narrows to within confirm_run of the truth.
    assert abs(frontier - REAL_FRONTIER) <= 5
    assert len(calls) < 500


def test_detect_frontier_survives_a_local_gap_near_the_true_frontier(monkeypatch):
    """A scattered, narrower-than-confirm_run gap must not be mistaken for
    the real frontier -- the actual bug this design fixes (see module
    docstring: id 230 and 1,000,000-1,000,005 don't exist on the real
    site even though surrounding ids do)."""
    REAL_FRONTIER = 12_000_000
    GAP_START, GAP_WIDTH = 8_000_000, 3   # narrower than confirm_run=10 below

    def fake_exists(nid, log=print):
        if GAP_START <= nid < GAP_START + GAP_WIDTH:
            return False
        return nid <= REAL_FRONTIER

    monkeypatch.setattr(I, "novel_exists", fake_exists)
    frontier = I.detect_frontier(seed=1, margin=0, coarse_step=5_000_000,
                                 confirm_run=10)
    assert abs(frontier - REAL_FRONTIER) <= 10


def test_detect_frontier_applies_margin(monkeypatch):
    monkeypatch.setattr(I, "novel_exists", lambda nid, log=print: nid <= 500)
    frontier = I.detect_frontier(seed=1, margin=100, coarse_step=200,
                                 confirm_run=5)
    # within confirm_run of the true 500+100=600 -- the binary search's own
    # resolution limit, not an exact value.
    assert abs(frontier - 600) <= 5


def test_detect_frontier_raises_if_seed_itself_missing(monkeypatch):
    monkeypatch.setattr(I, "novel_exists", lambda nid, log=print: False)
    try:
        I.detect_frontier(seed=1)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "does not exist" in str(exc)


def test_main_writes_sequential_items_and_updates_state(tmp_path):
    out_path = str(tmp_path / "out.txt")
    state_path = str(tmp_path / "state.json")
    rc = I.main(["--start", "10", "--end", "13", "--limit", "100",
                "--out", out_path, "--state", state_path, "--quiet"])
    assert rc == 0
    with open(out_path) as fh:
        lines = fh.read().splitlines()
    assert lines == ["novel:10", "novel:11", "novel:12", "novel:13"]
    state = I.load_state(state_path)
    assert state["last_id"] == 13

    rc = I.main(["--end", "15", "--limit", "100",
                "--out", out_path, "--state", state_path, "--quiet"])
    assert rc == 0
    with open(out_path) as fh:
        lines = fh.read().splitlines()
    assert lines == ["novel:10", "novel:11", "novel:12", "novel:13",
                     "novel:14", "novel:15"]


def test_main_shuffle_order_does_not_advance_state(tmp_path):
    out_path = str(tmp_path / "out.txt")
    state_path = str(tmp_path / "state.json")
    rc = I.main(["--start", "1", "--end", "100", "--limit", "10",
                "--order", "shuffle", "--seed", "1",
                "--out", out_path, "--state", state_path, "--quiet"])
    assert rc == 0
    state = I.load_state(state_path)
    assert state["last_id"] == 0
    with open(out_path) as fh:
        assert len(fh.read().splitlines()) == 10


def test_main_limit_truncates(tmp_path):
    out_path = str(tmp_path / "out.txt")
    rc = I.main(["--start", "1", "--end", "1000", "--limit", "3",
                "--out", out_path, "--quiet"])
    assert rc == 0
    with open(out_path) as fh:
        assert fh.read().splitlines() == ["novel:1", "novel:2", "novel:3"]
