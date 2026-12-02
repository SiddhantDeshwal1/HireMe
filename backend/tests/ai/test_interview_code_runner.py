"""
Tests for HireMe Curated DSA Catalog (`interview_dsa_catalog.py`)
and Hardened Multi-Language Code Runner (`code_runner.py`).
"""
from __future__ import annotations

import glob
import os
import tempfile
import uuid

import pytest

from app.ai.interview import code_runner
from app.db import database
from app.db import interview_db
from app.ai.interview import dsa_catalog as interview_dsa_catalog
from app.models.interview import CreateInterviewRequest


# ── Catalog Seeding & Selection Tests ────────────────────────────────────────

def test_dsa_catalog_has_26_complete_problems():
    problems = interview_dsa_catalog.DSA_CATALOG_PROBLEMS
    assert len(problems) == 26

    required_topics = {
        "Arrays & Hashing",
        "Two Pointers",
        "Sliding Window",
        "Stack",
        "Binary Search",
        "Linked List/Design",
        "Trees",
        "Graphs",
        "Dynamic Programming",
        "Intervals",
        "Heaps/Priority Queue",
    }
    found_topics = {p["topic"] for p in problems}
    assert required_topics.issubset(found_topics)

    required_langs = {"python", "javascript", "typescript", "go", "java", "cpp"}
    seen_ids = set()
    for prob in problems:
        pid = prob["problem_id"]
        assert pid not in seen_ids
        seen_ids.add(pid)
        assert prob["title"]
        assert prob["owned_prompt"]
        assert prob["difficulty"] in {"easy", "medium", "hard"}
        assert prob["expected_time_minutes"] > 0
        assert len(prob["constraints"]) >= 1
        assert len(prob["examples"]) >= 2
        assert prob["solution_outline"]
        assert "time" in prob["complexity_targets"] and "space" in prob["complexity_targets"]
        assert len(prob["edge_cases"]) >= 2
        assert len(prob["hidden_tests"]) >= 5
        assert required_langs.issubset(set(prob["starter_code"].keys()))
        assert all(prob["starter_code"][lang].strip() for lang in required_langs)
        assert len(prob["company_pattern_tags"]) >= 1
        assert len(prob["role_tags"]) >= 1
        links = prob["canonical_practice_links"]
        assert len(links) >= 1
        assert all(lnk.get("post_evaluation_only") is True for lnk in links)
        assert all("leetcode.com/problems/" in lnk["canonical_url"] for lnk in links)
        assert len(prob["embedding"]) > 0


def test_seed_dsa_catalog_is_idempotent():
    first = interview_dsa_catalog.seed_dsa_catalog()
    assert first["problems_seeded"] == 26
    assert first["links_seeded"] >= 26

    second = interview_dsa_catalog.seed_dsa_catalog()
    assert second["problems_seeded"] == 26
    assert second["links_seeded"] >= 26

    db = database.get_connection()
    prob_count = db.execute(
        "SELECT COUNT(*) AS cnt FROM question_catalog WHERE problem_id LIKE 'dsa_%'"
    ).fetchone()["cnt"]
    link_count = db.execute(
        "SELECT COUNT(*) AS cnt FROM question_source_links WHERE id LIKE 'lnk_dsa_%'"
    ).fetchone()["cnt"]
    assert prob_count == 26
    assert link_count == second["links_seeded"]

    # Verify DB roundtrip preserves starter code, hidden tests, and source links
    fetched = interview_db.get_catalog_problem("dsa_lru_cache", include_hidden_tests=True)
    assert fetched is not None
    assert fetched["title"] == "O(1) Least Recently Used Cache"
    assert len(fetched["hidden_tests"]) >= 5
    assert len(fetched["source_links"]) >= 1
    assert "post-evaluation" in fetched["source_links"][0]["attribution_label"].lower()


def test_get_problem_for_interview_selectors():
    interview_dsa_catalog.seed_dsa_catalog()

    by_id = interview_dsa_catalog.get_problem_for_interview("dsa_merge_intervals")
    assert by_id is not None
    assert by_id["problem_id"] == "dsa_merge_intervals"
    assert by_id["hidden_tests"] == []  # stripped by default

    by_diff = interview_dsa_catalog.get_problem_for_interview("easy")
    assert by_diff is not None
    assert by_diff["difficulty"] == "easy"

    by_topic = interview_dsa_catalog.get_problem_for_interview("Trees")
    assert by_topic is not None
    assert by_topic["topic"] == "Trees"

    by_dict = interview_dsa_catalog.get_problem_for_interview(
        {"difficulty": "hard", "topic": "Dynamic Programming", "role_tags": ["senior"]}
    )
    assert by_dict is not None
    assert by_dict["problem_id"] == "dsa_edit_distance"


# ── Similar Problem Recommendation Tests ─────────────────────────────────────

def test_recommend_similar_problems_slots_and_exclusions():
    interview_dsa_catalog.seed_dsa_catalog()

    # Medium problem in Trees (has easy + medium + medium in Trees)
    recs = interview_dsa_catalog.recommend_similar_problems("dsa_level_order_batches")
    assert recs["source_problem_id"] == "dsa_level_order_batches"
    assert recs["easier"] is not None
    assert recs["easier"]["difficulty"] == "easy"
    assert recs["easier"]["topic"] == "Trees"  # same pattern easier!
    assert len(recs["same_level"]) == 2
    assert all(r["difficulty"] == "medium" for r in recs["same_level"])
    assert recs["stretch"] is not None
    assert recs["stretch"]["difficulty"] == "hard"

    all_ids = [r["problem_id"] for r in recs["recommendations"]]
    assert len(all_ids) == 4
    assert len(set(all_ids)) == 4
    assert "dsa_level_order_batches" not in all_ids
    assert all(r["hidden_tests"] == [] for r in recs["recommendations"])

    # Excluding completed IDs and boosting weak_topics
    completed = {all_ids[0], all_ids[1], "dsa_validate_bst"}
    recs2 = interview_dsa_catalog.recommend_similar_problems(
        "dsa_level_order_batches",
        completed_ids=completed,
        weak_topics=["Graphs"],
    )
    ids2 = {r["problem_id"] for r in recs2["recommendations"]}
    assert ids2.isdisjoint(completed)
    assert "dsa_level_order_batches" not in ids2
    assert len(recs2["recommendations"]) == 4

    # Edge: already-easy source problem still returns 1 easier/warmup, 2 same, 1 stretch
    easy_recs = interview_dsa_catalog.recommend_similar_problems("dsa_pair_sum_lookup")
    assert easy_recs["easier"] is not None
    assert len(easy_recs["same_level"]) == 2
    assert easy_recs["stretch"] is not None


# ── Code Runner Execution Tests ──────────────────────────────────────────────

def test_python_visible_vs_submission_and_no_hidden_leak():
    solution = """
def pair_sum_lookup(nums: list[int], target: int) -> list[int]:
    seen = {}
    for i, x in enumerate(nums):
        comp = target - x
        if comp in seen:
            return [seen[comp], i]
        seen[x] = i
    return []
"""
    # Visible run (is_submission=False)
    vis = code_runner.run_code(
        problem_id="dsa_pair_sum_lookup",
        language="python",
        source_code=solution,
        is_submission=False,
    )
    assert vis["compile_ok"] is True
    assert vis["visible_passed"] == vis["visible_total"] == 2
    assert vis["hidden_passed"] == 0
    assert vis["hidden_total"] == 0
    assert vis["error_summary"] is None
    assert len(vis["test_results"]) == 2
    assert all(tr["visibility"] == "visible" for tr in vis["test_results"])
    assert vis["sandbox_backend"] in ("bwrap", "podman", "docker", "restricted")

    # Full submission run (is_submission=True)
    sub = code_runner.run_code(
        problem_id="dsa_pair_sum_lookup",
        language="python",
        source_code=solution,
        is_submission=True,
    )
    assert sub["compile_ok"] is True
    assert sub["visible_passed"] == 2
    assert sub["visible_total"] == 2
    assert sub["hidden_passed"] == 5
    assert sub["hidden_total"] == 5
    assert sub["runtime_ms"] >= 1
    assert len(sub["test_results"]) == 7

    hidden_entries = [tr for tr in sub["test_results"] if tr["visibility"] == "hidden"]
    assert len(hidden_entries) == 5
    for h in hidden_entries:
        assert h["passed"] is True
        assert "expected" not in h
        assert "input" not in h


def test_python_class_ops_and_linked_list_and_tree():
    lru_code = """
class Node:
    def __init__(self, k=0, v=0):
        self.k = k
        self.v = v
        self.prev = None
        self.next = None

class LRUCache:
    def __init__(self, capacity: int):
        self.cap = capacity
        self.map = {}
        self.head = Node()
        self.tail = Node()
        self.head.next = self.tail
        self.tail.prev = self.head

    def _remove(self, node):
        p, n = node.prev, node.next
        p.next = n
        n.prev = p

    def _add_front(self, node):
        nxt = self.head.next
        self.head.next = node
        node.prev = self.head
        node.next = nxt
        nxt.prev = node

    def get(self, key: int) -> int:
        if key not in self.map:
            return -1
        node = self.map[key]
        self._remove(node)
        self._add_front(node)
        return node.v

    def put(self, key: int, value: int) -> None:
        if key in self.map:
            self._remove(self.map[key])
        node = Node(key, value)
        self._add_front(node)
        self.map[key] = node
        if len(self.map) > self.cap:
            lru = self.tail.prev
            self._remove(lru)
            del self.map[lru.k]
"""
    res_lru = code_runner.run_code(
        problem_id="dsa_lru_cache",
        language="python",
        source_code=lru_code,
        is_submission=True,
    )
    assert res_lru["compile_ok"] is True
    assert res_lru["visible_passed"] == res_lru["visible_total"]
    assert res_lru["hidden_passed"] == res_lru["hidden_total"] == 5

    rev_code = """
def reverse_linked_list(head):
    prev = None
    curr = head
    while curr:
        nxt = curr.next
        curr.next = prev
        prev = curr
        curr = nxt
    return prev
"""
    res_ll = code_runner.run_code(
        problem_id="dsa_reverse_linked_list",
        language="python",
        source_code=rev_code,
        is_submission=True,
    )
    assert res_ll["compile_ok"] is True
    assert res_ll["visible_passed"] == 2
    assert res_ll["hidden_passed"] == 5

    level_code = """
from collections import deque
def level_order_batches(root):
    if not root:
        return []
    out = []
    q = deque([root])
    while q:
        batch = []
        for _ in range(len(q)):
            node = q.popleft()
            batch.append(node.val)
            if node.left:
                q.append(node.left)
            if node.right:
                q.append(node.right)
        out.append(batch)
    return out
"""
    res_tree = code_runner.run_code(
        problem_id="dsa_level_order_batches",
        language="python",
        source_code=level_code,
        is_submission=True,
    )
    assert res_tree["compile_ok"] is True
    assert res_tree["visible_passed"] == 2
    assert res_tree["hidden_passed"] == 5


def test_javascript_and_typescript_valid_solutions():
    runtimes = code_runner.get_available_runtimes()
    if not runtimes["javascript"]:
        pytest.skip("node runtime unavailable")

    js_code = """
function pairSumLookup(nums, target) {
    const seen = new Map();
    for (let i = 0; i < nums.length; i++) {
        const comp = target - nums[i];
        if (seen.has(comp)) return [seen.get(comp), i];
        seen.set(nums[i], i);
    }
    return [];
}
"""
    js_res = code_runner.run_code(
        problem_id="dsa_pair_sum_lookup",
        language="javascript",
        source_code=js_code,
        is_submission=True,
    )
    assert js_res["compile_ok"] is True
    assert js_res["visible_passed"] == 2
    assert js_res["hidden_passed"] == 5

    ts_code = """
function climbStairs(n: number): number {
    if (n <= 2) return n;
    let a: number = 1;
    let b: number = 2;
    for (let i = 3; i <= n; i++) {
        const next: number = a + b;
        a = b;
        b = next;
    }
    return b;
}
"""
    ts_res = code_runner.run_code(
        problem_id="dsa_staircase_ways",
        language="typescript",
        source_code=ts_code,
        is_submission=True,
    )
    assert ts_res["compile_ok"] is True
    assert ts_res["visible_passed"] == 2
    assert ts_res["hidden_passed"] == 5


def test_javascript_and_typescript_v8_rlimit_and_restricted_sandbox():
    import json
    import resource
    import subprocess
    import sys

    _, host_as_hard = resource.getrlimit(resource.RLIMIT_AS)
    _, host_data_hard = resource.getrlimit(resource.RLIMIT_DATA)

    for lang, expected_min_as in (
        ("javascript", 4 * 1024 * 1024 * 1024),
        ("typescript", 12 * 1024 * 1024 * 1024),
    ):
        preexec = code_runner._make_preexec_limits(
            cpu_seconds=3,
            memory_mb=256,
            language=lang,
            is_compile=False,
        )
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import json, resource; print(json.dumps({'as': resource.getrlimit(resource.RLIMIT_AS), 'data': resource.getrlimit(resource.RLIMIT_DATA)}))",
            ],
            capture_output=True,
            text=True,
            preexec_fn=preexec,
            timeout=5.0,
        )
        assert proc.returncode == 0, proc.stderr
        limits = json.loads(proc.stdout.strip())
        expected_as = (
            expected_min_as
            if host_as_hard == resource.RLIM_INFINITY
            else min(expected_min_as, host_as_hard)
        )
        assert limits["as"][0] == expected_as
        assert limits["as"][1] == expected_as
        assert limits["data"] == [host_data_hard, host_data_hard]

    runtimes = code_runner.get_available_runtimes()
    if not runtimes["javascript"]:
        pytest.skip("node runtime unavailable")

    js_res = code_runner.run_code(
        problem_id="custom_v8_js_exec",
        language="javascript",
        source_code=(
            "const fs = require('fs');\n"
            "const raw = fs.readFileSync(0, 'utf8').trim();\n"
            "const hasFlag = process.execArgv.includes('--max-old-space-size=256') || "
            "(process.env.NODE_OPTIONS || '').includes('--max-old-space-size=256');\n"
            "console.log(hasFlag ? String(Number(raw) * 2) : 'MISSING_FLAG');\n"
        ),
        is_submission=False,
        custom_tests=[{"id": "js_stdin", "stdin": "21\n", "expected_stdout": "42"}],
        sandbox_backend="restricted",
    )
    assert js_res["sandbox_backend"] == "restricted"
    assert js_res["compile_ok"] is True, js_res["compile_output"]
    assert js_res["visible_passed"] == 1, js_res["stderr"]
    assert "CodeRange" not in js_res["stderr"]
    assert "MemoryChunk" not in js_res["stderr"]

    ts_res = code_runner.run_code(
        problem_id="custom_v8_ts_exec",
        language="typescript",
        source_code=(
            "import * as fs from 'fs';\n"
            "const raw: string = fs.readFileSync(0, 'utf8').trim();\n"
            "const val: number = Number(raw) + 8;\n"
            "console.log(String(val));\n"
        ),
        is_submission=False,
        custom_tests=[{"id": "ts_stdin", "stdin": "34\n", "expected_stdout": "42"}],
        sandbox_backend="restricted",
    )
    assert ts_res["sandbox_backend"] == "restricted"
    assert ts_res["compile_ok"] is True, ts_res["compile_output"]
    assert ts_res["visible_passed"] == 1, ts_res["stderr"]
    assert "CodeRange" not in ts_res["stderr"]
    assert "MemoryChunk" not in ts_res["stderr"]


def test_compiled_languages_cpp_java_go():
    runtimes = code_runner.get_available_runtimes()

    if runtimes["cpp"]:
        cpp_code = """
class Solution {
public:
    vector<int> pairSumLookup(vector<int>& nums, int target) {
        unordered_map<int, int> seen;
        for (int i = 0; i < (int)nums.size(); i++) {
            int comp = target - nums[i];
            if (seen.count(comp)) return {seen[comp], i};
            seen[nums[i]] = i;
        }
        return {};
    }
};
"""
        cpp_res = code_runner.run_code(
            problem_id="dsa_pair_sum_lookup",
            language="cpp",
            source_code=cpp_code,
            is_submission=True,
        )
        assert cpp_res["compile_ok"] is True, cpp_res["compile_output"]
        assert cpp_res["visible_passed"] == 2
        assert cpp_res["hidden_passed"] == 5

    if runtimes["java"]:
        java_code = """
import java.util.*;
class Solution {
    public int[] pairSumLookup(int[] nums, int target) {
        Map<Integer, Integer> seen = new HashMap<>();
        for (int i = 0; i < nums.length; i++) {
            int comp = target - nums[i];
            if (seen.containsKey(comp)) {
                return new int[]{seen.get(comp), i};
            }
            seen.put(nums[i], i);
        }
        return new int[]{};
    }
}
"""
        java_res = code_runner.run_code(
            problem_id="dsa_pair_sum_lookup",
            language="java",
            source_code=java_code,
            is_submission=True,
        )
        assert java_res["compile_ok"] is True, java_res["compile_output"]
        assert java_res["visible_passed"] == 2
        assert java_res["hidden_passed"] == 5

    if runtimes["go"]:
        go_code = """
func pairSumLookup(nums []int, target int) []int {
	seen := make(map[int]int)
	for i, x := range nums {
		if j, ok := seen[target-x]; ok {
			return []int{j, i}
		}
		seen[x] = i
	}
	return []int{}
}
"""
        go_res = code_runner.run_code(
            problem_id="dsa_pair_sum_lookup",
            language="go",
            source_code=go_code,
            is_submission=True,
        )
        assert go_res["compile_ok"] is True, go_res["compile_output"]
        assert go_res["visible_passed"] == 2
        assert go_res["hidden_passed"] == 5


def test_failing_solution_and_compile_errors():
    # Wrong answer in Python (passes nothing or partial)
    bad_py = """
def climb_stairs(n: int) -> int:
    return 2 if n == 2 else 0
"""
    fail_res = code_runner.run_code(
        problem_id="dsa_staircase_ways",
        language="python",
        source_code=bad_py,
        is_submission=True,
    )
    assert fail_res["compile_ok"] is True
    assert fail_res["visible_passed"] == 1
    assert fail_res["visible_total"] == 2
    assert fail_res["hidden_passed"] == 0
    assert fail_res["hidden_total"] == 5
    assert fail_res["error_summary"] is not None

    # Syntax error in Python
    syn_res = code_runner.run_code(
        problem_id="dsa_staircase_ways",
        language="python",
        source_code="def climb_stairs(n:\n    return n",
        is_submission=False,
    )
    assert syn_res["compile_ok"] is False
    assert syn_res["compile_output"]
    assert syn_res["visible_passed"] == 0
    assert syn_res["error_summary"] is not None

    # Compile error in C++ (if g++ installed)
    if code_runner.get_available_runtimes()["cpp"]:
        cpp_bad = code_runner.run_code(
            problem_id="dsa_staircase_ways",
            language="cpp",
            source_code="class Solution { public: int climbStairs(int n) { return undeclared_var; } };",
            is_submission=False,
        )
        assert cpp_bad["compile_ok"] is False
        assert cpp_bad["compile_output"]


def test_timeout_protection_infinite_loop():
    infinite_code = """
def climb_stairs(n: int) -> int:
    while True:
        pass
"""
    res = code_runner.run_code(
        problem_id="dsa_staircase_ways",
        language="python",
        source_code=infinite_code,
        is_submission=False,
        timeout_seconds=1.0,
    )
    assert res["timed_out"] is True
    assert res["visible_passed"] == 0
    assert res["error_summary"] is not None
    assert "time limit" in res["error_summary"].lower()


def test_network_isolation_inside_bwrap_sandbox():
    if not code_runner.get_available_runtimes()["bwrap"]:
        pytest.skip("bwrap unavailable in environment")

    net_probe_code = """
import socket
def climb_stairs(n: int) -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    s.connect(("1.1.1.1", 80))
    return n
"""
    res = code_runner.run_code(
        problem_id="dsa_staircase_ways",
        language="python",
        source_code=net_probe_code,
        is_submission=False,
        sandbox_backend="bwrap",
    )
    assert res["sandbox_backend"] == "bwrap"
    assert res["visible_passed"] == 0
    assert res["test_results"][0]["passed"] is False
    err_msg = (res["test_results"][0].get("error") or "").lower()
    assert any(tok in err_msg for tok in ("network is unreachable", "oserror", "permission", "errno"))


def test_output_truncation_and_temp_cleanup():
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "hireme_sandbox_*")))

    spam_code = """
def climb_stairs(n: int) -> int:
    print("X" * 120000)
    return 2 if n == 2 else 3
"""
    res = code_runner.run_code(
        problem_id="dsa_staircase_ways",
        language="python",
        source_code=spam_code,
        is_submission=False,
    )
    assert res["visible_passed"] == 2
    assert len(res["stdout"].encode("utf-8")) <= code_runner.MAX_OUTPUT_BYTES + 64
    assert "truncated at 64kb" in res["stdout"].lower()

    after = set(glob.glob(os.path.join(tempfile.gettempdir(), "hireme_sandbox_*")))
    assert after == before


def test_custom_tests_and_stdin_and_persistence():
    # 1. Custom args/expected tests on catalog problem (does NOT leak hidden tests)
    custom_res = code_runner.run_code(
        problem_id="dsa_staircase_ways",
        language="python",
        source_code="def climb_stairs(n: int) -> int:\n    a, b = 1, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
        is_submission=False,
        custom_tests=[
            {"id": "custom_1", "input": "n = 6", "args": [6], "expected": 13},
            {"id": "custom_2", "input": "n = 7", "args": [7], "expected": 21},
        ],
    )
    assert custom_res["visible_passed"] == 2
    assert custom_res["visible_total"] == 2
    assert custom_res["hidden_total"] == 0

    # 2. Stdin/stdout custom test mode
    stdin_res = code_runner.run_code(
        problem_id="custom_stdin_add",
        language="python",
        source_code="import sys\na, b = map(int, sys.stdin.read().split())\nprint(a + b)\n",
        is_submission=False,
        custom_tests=[
            {"id": "stdin_1", "stdin": "12 30\n", "expected_stdout": "42"},
            {"id": "stdin_2", "stdin": "-5 8\n", "expected_stdout": "3"},
        ],
    )
    assert stdin_res["compile_ok"] is True
    assert stdin_res["visible_passed"] == 2
    assert stdin_res["visible_total"] == 2

    # 3. Restricted backend fallback + SQLite persistence
    interview_db.init_interview_tables()
    user = f"runner_user_{uuid.uuid4().hex[:6]}"
    db = database.get_connection()
    with db:
        db.execute(
            "INSERT OR IGNORE INTO users (username, password_hash, role, created_at) VALUES (?, 'h', 'user', '2026-01-01T00:00:00Z')",
            (user,),
        )
    sess = interview_db.create_session(user, CreateInterviewRequest(interview_mode="dsa"))
    persisted = code_runner.run_and_persist_code_run(
        session_id=sess["id"],
        username=user,
        request_data={
            "problem_id": "dsa_staircase_ways",
            "language": "python",
            "source_code": "def climb_stairs(n: int) -> int:\n    a, b = 1, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
            "is_submission": True,
            "stated_time_complexity": "O(N)",
            "stated_space_complexity": "O(1)",
        },
        sandbox_backend="restricted",
    )
    assert persisted["sandbox_backend"] == "restricted"
    assert persisted["visible_passed"] == 2
    assert persisted["hidden_passed"] == 5
    runs = interview_db.get_code_runs(sess["id"], user)
    assert len(runs) == 1
    assert runs[0]["id"] == persisted["id"]
