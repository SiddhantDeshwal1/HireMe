"""
HireMe Curated DSA Problem Catalog
==================================
26 original, HireMe-owned Data Structures & Algorithms problems across 11 core
interview patterns:
  1. Arrays & Hashing (3)
  2. Two Pointers (2)
  3. Sliding Window (2)
  4. Stack (2)
  5. Binary Search (2)
  6. Linked List/Design (2)
  7. Trees (3)
  8. Graphs (3)
  9. Dynamic Programming (3)
 10. Intervals (2)
 11. Heaps/Priority Queue (2)

Includes deterministic embedding generation, SQLite seeding (`seed_dsa_catalog`),
interview problem selection (`get_problem_for_interview`), and pattern-based
similar problem recommendation (`recommend_similar_problems`).
"""
from __future__ import annotations

import copy
import math
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

try:
    import interview_db
except ImportError:
    from backend import interview_db


# ── Difficulty & Pattern Embedding Constants ─────────────────────────────────

_DIFFICULTY_ORDER = {"easy": 0, "medium": 1, "hard": 2}

_EMBEDDING_AXES: List[str] = [
    "arrays & hashing",
    "two pointers",
    "sliding window",
    "stack",
    "binary search",
    "linked list/design",
    "trees",
    "graphs",
    "dynamic programming",
    "intervals",
    "heaps/priority queue",
    "hash map",
    "hash set",
    "sorting",
    "strings",
    "dfs",
    "bfs",
    "topological sort",
    "recursion",
    "greedy",
    "design",
    "monotonic stack",
    "heap",
    "dp",
]

_RELATED_TOPICS: Dict[str, List[str]] = {
    "Arrays & Hashing": ["Two Pointers", "Sliding Window", "Heaps/Priority Queue"],
    "Two Pointers": ["Arrays & Hashing", "Sliding Window", "Binary Search"],
    "Sliding Window": ["Two Pointers", "Arrays & Hashing"],
    "Stack": ["Arrays & Hashing", "Linked List/Design", "Trees"],
    "Binary Search": ["Two Pointers", "Arrays & Hashing"],
    "Linked List/Design": ["Arrays & Hashing", "Trees", "Heaps/Priority Queue"],
    "Trees": ["Graphs", "Linked List/Design", "Stack"],
    "Graphs": ["Trees", "Dynamic Programming", "Heaps/Priority Queue"],
    "Dynamic Programming": ["Graphs", "Arrays & Hashing", "Binary Search"],
    "Intervals": ["Heaps/Priority Queue", "Arrays & Hashing", "Two Pointers"],
    "Heaps/Priority Queue": ["Intervals", "Arrays & Hashing", "Graphs"],
}


def compute_problem_embedding(problem: Dict[str, Any]) -> List[float]:
    """Compute a deterministic L2-normalized feature embedding for similarity lookup."""
    text_blob = " ".join([
        str(problem.get("topic", "")),
        " ".join(problem.get("subtopics", [])),
        " ".join(problem.get("company_pattern_tags", [])),
        str(problem.get("title", "")),
    ]).lower()

    vec: List[float] = []
    topic_lower = str(problem.get("topic", "")).lower()
    subtopics_lower = {s.lower() for s in problem.get("subtopics", [])}

    for axis in _EMBEDDING_AXES:
        weight = 0.0
        if axis == topic_lower:
            weight += 2.0
        if axis in subtopics_lower:
            weight += 1.2
        elif axis in text_blob:
            weight += 0.6
        vec.append(weight)

    diff_val = _DIFFICULTY_ORDER.get(str(problem.get("difficulty", "medium")).lower(), 1)
    vec.append((diff_val + 1) * 0.4)

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


# ── Helper for Starter Code & Links ──────────────────────────────────────────

def _extract_lc_number(label: str) -> Optional[int]:
    match = re.search(r"(?:LeetCode\s+|#)(\d+)", label or "")
    return int(match.group(1)) if match else None


def _extract_lc_slug(url: str) -> Optional[str]:
    match = re.search(r"leetcode\.com/problems/([a-z0-9-]+)", url or "", re.IGNORECASE)
    return match.group(1).lower() if match else None


def _lc_link(
    slug: str,
    label: str,
    difficulty: str,
    problem_number: Optional[int] = None,
) -> List[Dict[str, Any]]:
    num = problem_number if problem_number is not None else _extract_lc_number(label)
    return [
        {
            "destination_name": "LeetCode",
            "canonical_url": f"https://leetcode.com/problems/{slug}/",
            "problem_number": num,
            "slug": slug,
            "difficulty": difficulty,
            "attribution_label": f"{label} (Post-evaluation practice only)",
            "post_evaluation_only": True,
            "curator_approved": True,
        }
    ]


# ── 26 Curated HireMe-Owned DSA Problems ─────────────────────────────────────

DSA_CATALOG_PROBLEMS: List[Dict[str, Any]] = [
    # 1. Arrays & Hashing (1/3)
    {
        "problem_id": "dsa_pair_sum_lookup",
        "title": "Pair Sum Target Lookup",
        "owned_prompt": (
            "Given an integer array `nums` and an integer `target`, return the 0-based indices "
            "`[i, j]` (`i != j`) of two elements whose sum equals `target`.\n\n"
            "You may assume each input has exactly one valid pair, and you may return the two "
            "indices in any order."
        ),
        "topic": "Arrays & Hashing",
        "subtopics": ["Hash Map", "Arrays"],
        "difficulty": "easy",
        "expected_time_minutes": 15,
        "constraints": [
            "2 <= len(nums) <= 10^4",
            "-10^9 <= nums[i] <= 10^9",
            "-10^9 <= target <= 10^9",
            "Exactly one valid answer exists."
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "nums = [2, 7, 11, 15], target = 9",
                "output": "[0, 1]",
                "explanation": "nums[0] + nums[1] = 2 + 7 = 9.",
                "args": [[2, 7, 11, 15], 9],
                "expected": [0, 1],
            },
            {
                "id": "ex_2",
                "input": "nums = [3, 2, 4], target = 6",
                "output": "[1, 2]",
                "explanation": "nums[1] + nums[2] = 2 + 4 = 6.",
                "args": [[3, 2, 4], 6],
                "expected": [1, 2],
            },
        ],
        "solution_outline": (
            "Iterate through `nums` while storing `{value: index}` in a hash map. "
            "For each element `x`, compute `complement = target - x`; if `complement` is already "
            "in the map, return `[seen[complement], i]`."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(N)"},
        "edge_cases": [
            "Negative integers and zero values",
            "Duplicate values forming the target sum (e.g., [3, 3], target = 6)",
            "Pair located at the last two elements",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "nums = [3, 3], target = 6", "output": "[0, 1]", "args": [[3, 3], 6], "expected": [0, 1]},
            {"id": "h2", "input": "nums = [-3, 4, 3, 90], target = 0", "output": "[0, 2]", "args": [[-3, 4, 3, 90], 0], "expected": [0, 2]},
            {"id": "h3", "input": "nums = [0, 4, 3, 0], target = 0", "output": "[0, 3]", "args": [[0, 4, 3, 0], 0], "expected": [0, 3]},
            {"id": "h4", "input": "nums = [-10, -2, 5, 12], target = 10", "output": "[1, 3]", "args": [[-10, -2, 5, 12], 10], "expected": [1, 3]},
            {"id": "h5", "input": "nums = [1, 5, 8, 13, 21], target = 34", "output": "[3, 4]", "args": [[1, 5, 8, 13, 21], 34], "expected": [3, 4]},
        ],
        "starter_code": {
            "python": "def pair_sum_lookup(nums: list[int], target: int) -> list[int]:\n    # TODO: Return the 0-based indices of the two numbers adding up to target\n    return []\n",
            "javascript": "function pairSumLookup(nums, target) {\n    // TODO: Return [i, j] such that nums[i] + nums[j] === target\n    return [];\n}\n",
            "typescript": "function pairSumLookup(nums: number[], target: number): number[] {\n    // TODO: Return [i, j] such that nums[i] + nums[j] === target\n    return [];\n}\n",
            "go": "func pairSumLookup(nums []int, target int) []int {\n\t// TODO: Return indices of two elements summing to target\n\treturn []int{}\n}\n",
            "java": "class Solution {\n    public int[] pairSumLookup(int[] nums, int target) {\n        // TODO: Return indices of two elements summing to target\n        return new int[]{};\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<int> pairSumLookup(vector<int>& nums, int target) {\n        // TODO: Return indices of two elements summing to target\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "Backend", "Hash Map", "Warmup"],
        "role_tags": ["swe", "backend", "fullstack", "new_grad"],
        "canonical_practice_links": _lc_link("two-sum", "LeetCode 1. Two Sum", "Easy"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "pair_sum_lookup", "default": "pairSumLookup"},
            "params": [{"name": "nums", "type": "int[]"}, {"name": "target", "type": "int"}],
            "returns": "int[]",
            "compare": "unordered_list",
        },
    },
    # 2. Arrays & Hashing (2/3)
    {
        "problem_id": "dsa_anagram_grouping",
        "title": "Canonical Anagram Bucketing",
        "owned_prompt": (
            "Given an array of lowercase strings `words`, group strings that are anagrams of each other "
            "into buckets. Return the grouped list of string buckets in any order, with words inside "
            "each bucket also in any order."
        ),
        "topic": "Arrays & Hashing",
        "subtopics": ["Hash Map", "Strings", "Sorting"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "1 <= len(words) <= 10^4",
            "0 <= len(words[i]) <= 100",
            "words[i] consists of lowercase English letters.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 'words = ["eat", "tea", "tan", "ate", "nat", "bat"]',
                "output": '[["bat"], ["nat", "tan"], ["ate", "eat", "tea"]]',
                "explanation": "Words with identical character frequencies share a bucket.",
                "args": [["eat", "tea", "tan", "ate", "nat", "bat"]],
                "expected": [["bat"], ["nat", "tan"], ["ate", "eat", "tea"]],
            },
            {
                "id": "ex_2",
                "input": 'words = [""]',
                "output": '[[""]]',
                "explanation": "A single empty string forms one bucket.",
                "args": [[""]],
                "expected": [[""]],
            },
        ],
        "solution_outline": (
            "Map each word to a canonical key: either a 26-element character count tuple (O(K) per word) "
            "or its sorted character string (O(K log K)). Append each word to `groups[key]` and return `list(groups.values())`."
        ),
        "complexity_targets": {"time": "O(N * K)", "space": "O(N * K)"},
        "edge_cases": [
            "Empty strings inside input list",
            "Duplicate identical strings",
            "Single-character strings",
        ],
        "hidden_tests": [
            {"id": "h1", "input": 'words = ["a"]', "output": '[["a"]]', "args": [["a"]], "expected": [["a"]]},
            {"id": "h2", "input": 'words = ["", ""]', "output": '[["", ""]]', "args": [["", ""]], "expected": [["", ""]]},
            {"id": "h3", "input": 'words = ["abc", "bca", "cab", "xyz", "zyx"]', "output": '[["abc", "bca", "cab"], ["xyz", "zyx"]]', "args": [["abc", "bca", "cab", "xyz", "zyx"]], "expected": [["abc", "bca", "cab"], ["xyz", "zyx"]]},
            {"id": "h4", "input": 'words = ["listen", "silent", "enlist", "google"]', "output": '[["listen", "silent", "enlist"], ["google"]]', "args": [["listen", "silent", "enlist", "google"]], "expected": [["listen", "silent", "enlist"], ["google"]]},
            {"id": "h5", "input": 'words = ["ab", "ba", "a", "b", "ab"]', "output": '[["ab", "ba", "ab"], ["a"], ["b"]]', "args": [["ab", "ba", "a", "b", "ab"]], "expected": [["ab", "ba", "ab"], ["a"], ["b"]]},
        ],
        "starter_code": {
            "python": "def group_anagrams(words: list[str]) -> list[list[str]]:\n    # TODO: Group anagrams together\n    return []\n",
            "javascript": "function groupAnagrams(words) {\n    // TODO: Group anagrams together\n    return [];\n}\n",
            "typescript": "function groupAnagrams(words: string[]): string[][] {\n    // TODO: Group anagrams together\n    return [];\n}\n",
            "go": "func groupAnagrams(words []string) [][]string {\n\t// TODO: Group anagrams together\n\treturn [][]string{}\n}\n",
            "java": "import java.util.*;\nclass Solution {\n    public List<List<String>> groupAnagrams(String[] words) {\n        // TODO: Group anagrams together\n        return new ArrayList<>();\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<vector<string>> groupAnagrams(vector<string>& words) {\n        // TODO: Group anagrams together\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "Strings", "Hash Map"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("group-anagrams", "LeetCode 49. Group Anagrams", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "group_anagrams", "default": "groupAnagrams"},
            "params": [{"name": "words", "type": "str[]"}],
            "returns": "list_str_list",
            "compare": "unordered_nested_list",
        },
    },
    # 3. Arrays & Hashing (3/3)
    {
        "problem_id": "dsa_longest_consecutive_run",
        "title": "Longest Consecutive Integer Run",
        "owned_prompt": (
            "Given an unsorted array of integers `nums`, return the length of the longest sequence "
            "of consecutive integers (e.g., `[1, 2, 3, 4]` has length 4).\n\n"
            "Your algorithm must run in `O(N)` expected time."
        ),
        "topic": "Arrays & Hashing",
        "subtopics": ["Hash Set", "Arrays"],
        "difficulty": "medium",
        "expected_time_minutes": 25,
        "constraints": [
            "0 <= len(nums) <= 10^5",
            "-10^9 <= nums[i] <= 10^9",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "nums = [100, 4, 200, 1, 3, 2]",
                "output": "4",
                "explanation": "The longest consecutive run is [1, 2, 3, 4].",
                "args": [[100, 4, 200, 1, 3, 2]],
                "expected": 4,
            },
            {
                "id": "ex_2",
                "input": "nums = [0, 3, 7, 2, 5, 8, 4, 6, 0, 1]",
                "output": "9",
                "explanation": "0 through 8 form a sequence of length 9.",
                "args": [[0, 3, 7, 2, 5, 8, 4, 6, 0, 1]],
                "expected": 9,
            },
        ],
        "solution_outline": (
            "Insert all numbers into a hash set. Iterate over unique numbers in the set; "
            "only start counting upward (`x + 1, x + 2, ...`) when `x - 1` is NOT in the set, "
            "ensuring each element is visited at most twice."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(N)"},
        "edge_cases": [
            "Empty array returns 0",
            "Duplicate numbers should not inflate run length",
            "Negative consecutive numbers (e.g., [-2, -1, 0, 1])",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "nums = []", "output": "0", "args": [[]], "expected": 0},
            {"id": "h2", "input": "nums = [7]", "output": "1", "args": [[7]], "expected": 1},
            {"id": "h3", "input": "nums = [1, 2, 0, 1]", "output": "3", "args": [[1, 2, 0, 1]], "expected": 3},
            {"id": "h4", "input": "nums = [-5, -4, -3, 10, 11]", "output": "3", "args": [[-5, -4, -3, 10, 11]], "expected": 3},
            {"id": "h5", "input": "nums = [9, 1, 4, 7, 3, -1, 0, 5, 8, -1, 6]", "output": "7", "args": [[9, 1, 4, 7, 3, -1, 0, 5, 8, -1, 6]], "expected": 7},
        ],
        "starter_code": {
            "python": "def longest_consecutive_run(nums: list[int]) -> int:\n    # TODO: Find length of longest consecutive sequence in O(N)\n    return 0\n",
            "javascript": "function longestConsecutiveRun(nums) {\n    // TODO: Find length of longest consecutive sequence in O(N)\n    return 0;\n}\n",
            "typescript": "function longestConsecutiveRun(nums: number[]): number {\n    // TODO: Find length of longest consecutive sequence in O(N)\n    return 0;\n}\n",
            "go": "func longestConsecutiveRun(nums []int) int {\n\t// TODO: Find length of longest consecutive sequence in O(N)\n\treturn 0\n}\n",
            "java": "class Solution {\n    public int longestConsecutiveRun(int[] nums) {\n        // TODO: Find length of longest consecutive sequence in O(N)\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int longestConsecutiveRun(vector<int>& nums) {\n        // TODO: Find length of longest consecutive sequence in O(N)\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "Hash Set", "Arrays"],
        "role_tags": ["swe", "backend", "systems"],
        "canonical_practice_links": _lc_link("longest-consecutive-sequence", "LeetCode 128. Longest Consecutive Sequence", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "longest_consecutive_run", "default": "longestConsecutiveRun"},
            "params": [{"name": "nums", "type": "int[]"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 4. Two Pointers (1/2)
    {
        "problem_id": "dsa_sorted_pair_sum",
        "title": "Sorted Array Pair Target",
        "owned_prompt": (
            "Given a 1-indexed array `numbers` sorted in non-decreasing order and an integer `target`, "
            "find two distinct elements that add up to `target` and return their 1-based indices "
            "`[index1, index2]` (`index1 < index2`).\n\n"
            "Your solution must use `O(1)` extra space."
        ),
        "topic": "Two Pointers",
        "subtopics": ["Two Pointers", "Arrays", "Binary Search"],
        "difficulty": "easy",
        "expected_time_minutes": 15,
        "constraints": [
            "2 <= len(numbers) <= 3 * 10^4",
            "-1000 <= numbers[i] <= 1000",
            "numbers is sorted in non-decreasing order.",
            "Exactly one valid solution exists.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "numbers = [2, 7, 11, 15], target = 9",
                "output": "[1, 2]",
                "explanation": "2 + 7 = 9, so 1-based indices are [1, 2].",
                "args": [[2, 7, 11, 15], 9],
                "expected": [1, 2],
            },
            {
                "id": "ex_2",
                "input": "numbers = [2, 3, 4], target = 6",
                "output": "[1, 3]",
                "explanation": "2 + 4 = 6, so 1-based indices are [1, 3].",
                "args": [[2, 3, 4], 6],
                "expected": [1, 3],
            },
        ],
        "solution_outline": (
            "Place `left = 0` and `right = len(numbers) - 1`. Compute `s = numbers[left] + numbers[right]`. "
            "If `s == target`, return `[left + 1, right + 1]`; if `s < target`, increment `left`; else decrement `right`."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(1)"},
        "edge_cases": [
            "Negative numbers at the start",
            "Two identical values summing to target",
            "Minimum length array (2 elements)",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "numbers = [-1, 0], target = -1", "output": "[1, 2]", "args": [[-1, 0], -1], "expected": [1, 2]},
            {"id": "h2", "input": "numbers = [-5, -2, 0, 3, 8], target = 1", "output": "[2, 4]", "args": [[-5, -2, 0, 3, 8], 1], "expected": [2, 4]},
            {"id": "h3", "input": "numbers = [1, 2, 4, 4, 9], target = 8", "output": "[3, 4]", "args": [[1, 2, 4, 4, 9], 8], "expected": [3, 4]},
            {"id": "h4", "input": "numbers = [5, 25, 75], target = 100", "output": "[2, 3]", "args": [[5, 25, 75], 100], "expected": [2, 3]},
            {"id": "h5", "input": "numbers = [-10, -3, 1, 6, 12], target = 2", "output": "[1, 5]", "args": [[-10, -3, 1, 6, 12], 2], "expected": [1, 5]},
        ],
        "starter_code": {
            "python": "def sorted_pair_sum(numbers: list[int], target: int) -> list[int]:\n    # TODO: Return 1-based [index1, index2] using O(1) space\n    return []\n",
            "javascript": "function sortedPairSum(numbers, target) {\n    // TODO: Return 1-based [index1, index2] using O(1) space\n    return [];\n}\n",
            "typescript": "function sortedPairSum(numbers: number[], target: number): number[] {\n    // TODO: Return 1-based [index1, index2] using O(1) space\n    return [];\n}\n",
            "go": "func sortedPairSum(numbers []int, target int) []int {\n\t// TODO: Return 1-based [index1, index2] using O(1) space\n\treturn []int{}\n}\n",
            "java": "class Solution {\n    public int[] sortedPairSum(int[] numbers, int target) {\n        // TODO: Return 1-based [index1, index2] using O(1) space\n        return new int[]{};\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<int> sortedPairSum(vector<int>& numbers, int target) {\n        // TODO: Return 1-based [index1, index2] using O(1) space\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["Two Pointers", "O(1) Space", "Warmup"],
        "role_tags": ["swe", "backend", "fullstack", "new_grad"],
        "canonical_practice_links": _lc_link("two-sum-ii-input-array-is-sorted", "LeetCode 167. Two Sum II", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "sorted_pair_sum", "default": "sortedPairSum"},
            "params": [{"name": "numbers", "type": "int[]"}, {"name": "target", "type": "int"}],
            "returns": "int[]",
            "compare": "exact",
        },
    },
    # 5. Two Pointers (2/2)
    {
        "problem_id": "dsa_zero_sum_triplets",
        "title": "Unique Zero-Sum Triplets",
        "owned_prompt": (
            "Given an integer array `nums`, return all unique triplets `[nums[i], nums[j], nums[k]]` "
            "such that `i != j`, `i != k`, `j != k`, and `nums[i] + nums[j] + nums[k] == 0`.\n\n"
            "The solution set must not contain duplicate triplets."
        ),
        "topic": "Two Pointers",
        "subtopics": ["Two Pointers", "Sorting", "Arrays"],
        "difficulty": "medium",
        "expected_time_minutes": 25,
        "constraints": [
            "3 <= len(nums) <= 3000",
            "-10^5 <= nums[i] <= 10^5",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "nums = [-1, 0, 1, 2, -1, -4]",
                "output": "[[-1, -1, 2], [-1, 0, 1]]",
                "explanation": "The distinct triplets summing to 0 are [-1, -1, 2] and [-1, 0, 1].",
                "args": [[-1, 0, 1, 2, -1, -4]],
                "expected": [[-1, -1, 2], [-1, 0, 1]],
            },
            {
                "id": "ex_2",
                "input": "nums = [0, 1, 1]",
                "output": "[]",
                "explanation": "No triplet sums to 0.",
                "args": [[0, 1, 1]],
                "expected": [],
            },
        ],
        "solution_outline": (
            "Sort `nums`. For each index `i`, skip duplicate anchors (`nums[i] == nums[i-1]`). "
            "Run two pointers `l = i + 1` and `r = n - 1` looking for `-nums[i]`, skipping duplicate values for `l` and `r`."
        ),
        "complexity_targets": {"time": "O(N^2)", "space": "O(1) auxiliary"},
        "edge_cases": [
            "All zeros `[0, 0, 0, 0]` must yield `[[0, 0, 0]]` once",
            "All positive or all negative elements",
            "Multiple duplicate values on both pointers",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "nums = [0, 0, 0]", "output": "[[0, 0, 0]]", "args": [[0, 0, 0]], "expected": [[0, 0, 0]]},
            {"id": "h2", "input": "nums = [0, 0, 0, 0]", "output": "[[0, 0, 0]]", "args": [[0, 0, 0, 0]], "expected": [[0, 0, 0]]},
            {"id": "h3", "input": "nums = [-2, 0, 1, 1, 2]", "output": "[[-2, 0, 2], [-2, 1, 1]]", "args": [[-2, 0, 1, 1, 2]], "expected": [[-2, 0, 2], [-2, 1, 1]]},
            {"id": "h4", "input": "nums = [1, 2, 3]", "output": "[]", "args": [[1, 2, 3]], "expected": []},
            {"id": "h5", "input": "nums = [-4, -2, -2, -2, 0, 1, 2, 2, 2, 3, 3, 4, 4, 6, 6]", "output": "[[-4, -2, 6], [-4, 0, 4], [-4, 1, 3], [-4, 2, 2], [-2, -2, 4], [-2, 0, 2]]", "args": [[-4, -2, -2, -2, 0, 1, 2, 2, 2, 3, 3, 4, 4, 6, 6]], "expected": [[-4, -2, 6], [-4, 0, 4], [-4, 1, 3], [-4, 2, 2], [-2, -2, 4], [-2, 0, 2]]},
        ],
        "starter_code": {
            "python": "def zero_sum_triplets(nums: list[int]) -> list[list[int]]:\n    # TODO: Return all unique triplets summing to 0\n    return []\n",
            "javascript": "function zeroSumTriplets(nums) {\n    // TODO: Return all unique triplets summing to 0\n    return [];\n}\n",
            "typescript": "function zeroSumTriplets(nums: number[]): number[][] {\n    // TODO: Return all unique triplets summing to 0\n    return [];\n}\n",
            "go": "func zeroSumTriplets(nums []int) [][]int {\n\t// TODO: Return all unique triplets summing to 0\n\treturn [][]int{}\n}\n",
            "java": "import java.util.*;\nclass Solution {\n    public List<List<Integer>> zeroSumTriplets(int[] nums) {\n        // TODO: Return all unique triplets summing to 0\n        return new ArrayList<>();\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<vector<int>> zeroSumTriplets(vector<int>& nums) {\n        // TODO: Return all unique triplets summing to 0\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "Two Pointers", "Sorting"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("3sum", "LeetCode 15. 3Sum", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "zero_sum_triplets", "default": "zeroSumTriplets"},
            "params": [{"name": "nums", "type": "int[]"}],
            "returns": "list_int_list",
            "compare": "unordered_nested_list",
        },
    },
    # 6. Sliding Window (1/2)
    {
        "problem_id": "dsa_unique_char_window",
        "title": "Longest Distinct Character Substring",
        "owned_prompt": (
            "Given a string `s`, find the length of the longest contiguous substring that contains "
            "no repeating characters."
        ),
        "topic": "Sliding Window",
        "subtopics": ["Sliding Window", "Hash Map", "Strings"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "0 <= len(s) <= 5 * 10^4",
            "s consists of English letters, digits, symbols, and spaces.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 's = "abcabcbb"',
                "output": "3",
                "explanation": 'The longest substring without repeats is "abc" with length 3.',
                "args": ["abcabcbb"],
                "expected": 3,
            },
            {
                "id": "ex_2",
                "input": 's = "pwwkew"',
                "output": "3",
                "explanation": '"wke" has length 3 ("pwke" is a subsequence, not a substring).',
                "args": ["pwwkew"],
                "expected": 3,
            },
        ],
        "solution_outline": (
            "Maintain a sliding window `[left, right]` and a hash map `last_seen[ch]` tracking the most recent "
            "index of each character. When `s[right]` was seen at `idx >= left`, jump `left = idx + 1`."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(min(N, Sigma))"},
        "edge_cases": [
            "Empty string returns 0",
            "All identical characters (e.g., 'bbbb') returns 1",
            "Repeats occurring before `left` must not move `left` backward",
        ],
        "hidden_tests": [
            {"id": "h1", "input": 's = ""', "output": "0", "args": [""], "expected": 0},
            {"id": "h2", "input": 's = "bbbbb"', "output": "1", "args": ["bbbbb"], "expected": 1},
            {"id": "h3", "input": 's = "abba"', "output": "2", "args": ["abba"], "expected": 2},
            {"id": "h4", "input": 's = "dvdf"', "output": "3", "args": ["dvdf"], "expected": 3},
            {"id": "h5", "input": 's = "anviaj"', "output": "5", "args": ["anviaj"], "expected": 5},
        ],
        "starter_code": {
            "python": "def longest_unique_substring(s: str) -> int:\n    # TODO: Return length of longest substring without repeating characters\n    return 0\n",
            "javascript": "function longestUniqueSubstring(s) {\n    // TODO: Return length of longest substring without repeating characters\n    return 0;\n}\n",
            "typescript": "function longestUniqueSubstring(s: string): number {\n    // TODO: Return length of longest substring without repeating characters\n    return 0;\n}\n",
            "go": "func longestUniqueSubstring(s string) int {\n\t// TODO: Return length of longest substring without repeating characters\n\treturn 0\n}\n",
            "java": "class Solution {\n    public int longestUniqueSubstring(String s) {\n        // TODO: Return length of longest substring without repeating characters\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int longestUniqueSubstring(string s) {\n        // TODO: Return length of longest substring without repeating characters\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "Sliding Window", "Strings"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("longest-substring-without-repeating-characters", "LeetCode 3. Longest Substring Without Repeating Characters", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "longest_unique_substring", "default": "longestUniqueSubstring"},
            "params": [{"name": "s", "type": "str"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 7. Sliding Window (2/2)
    {
        "problem_id": "dsa_min_covering_window",
        "title": "Minimum Covering Substring Window",
        "owned_prompt": (
            "Given two strings `s` and `t`, return the shortest contiguous substring of `s` such that "
            "every character in `t` (including duplicate multiplicities) is included in the substring.\n\n"
            "If no such substring exists, return the empty string `\"\"`. Test cases guarantee a unique answer when one exists."
        ),
        "topic": "Sliding Window",
        "subtopics": ["Sliding Window", "Hash Map", "Strings"],
        "difficulty": "hard",
        "expected_time_minutes": 35,
        "constraints": [
            "1 <= len(s), len(t) <= 10^5",
            "s and t consist of uppercase and lowercase English letters.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 's = "ADOBECODEBANC", t = "ABC"',
                "output": '"BANC"',
                "explanation": '"BANC" is the shortest window containing A, B, and C.',
                "args": ["ADOBECODEBANC", "ABC"],
                "expected": "BANC",
            },
            {
                "id": "ex_2",
                "input": 's = "a", t = "aa"',
                "output": '""',
                "explanation": "s lacks two 'a' characters.",
                "args": ["a", "aa"],
                "expected": "",
            },
        ],
        "solution_outline": (
            "Count required character frequencies from `t`. Expand `right` until `formed == required` distinct "
            "character quotas are met, then greedily contract `left` while maintaining validity and recording the shortest span."
        ),
        "complexity_targets": {"time": "O(N + M)", "space": "O(Sigma)"},
        "edge_cases": [
            "len(s) < len(t) immediately returns empty string",
            "Repeated characters in `t` (e.g., `t = 'AA'`)",
            "Exact match `s == t`",
        ],
        "hidden_tests": [
            {"id": "h1", "input": 's = "a", t = "a"', "output": '"a"', "args": ["a", "a"], "expected": "a"},
            {"id": "h2", "input": 's = "ab", t = "b"', "output": '"b"', "args": ["ab", "b"], "expected": "b"},
            {"id": "h3", "input": 's = "aaflslflsldkalskaaa", t = "aaa"', "output": '"aaa"', "args": ["aaflslflsldkalskaaa", "aaa"], "expected": "aaa"},
            {"id": "h4", "input": 's = "cabwefgewcwaefgcf", t = "cae"', "output": '"cwae"', "args": ["cabwefgewcwaefgcf", "cae"], "expected": "cwae"},
            {"id": "h5", "input": 's = "abcdef", t = "xyz"', "output": '""', "args": ["abcdef", "xyz"], "expected": ""},
        ],
        "starter_code": {
            "python": "def min_covering_window(s: str, t: str) -> str:\n    # TODO: Return shortest substring of s covering all characters of t\n    return \"\"\n",
            "javascript": "function minCoveringWindow(s, t) {\n    // TODO: Return shortest substring of s covering all characters of t\n    return \"\";\n}\n",
            "typescript": "function minCoveringWindow(s: string, t: string): string {\n    // TODO: Return shortest substring of s covering all characters of t\n    return \"\";\n}\n",
            "go": "func minCoveringWindow(s string, t string) string {\n\t// TODO: Return shortest substring of s covering all characters of t\n\treturn \"\"\n}\n",
            "java": "class Solution {\n    public String minCoveringWindow(String s, String t) {\n        // TODO: Return shortest substring of s covering all characters of t\n        return \"\";\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    string minCoveringWindow(string s, string t) {\n        // TODO: Return shortest substring of s covering all characters of t\n        return \"\";\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "Sliding Window", "Hard"],
        "role_tags": ["swe", "backend", "senior"],
        "canonical_practice_links": _lc_link("minimum-window-substring", "LeetCode 76. Minimum Window Substring", "Hard"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "min_covering_window", "default": "minCoveringWindow"},
            "params": [{"name": "s", "type": "str"}, {"name": "t", "type": "str"}],
            "returns": "str",
            "compare": "exact",
        },
    },
    # 8. Stack (1/2)
    {
        "problem_id": "dsa_balanced_delimiters",
        "title": "Balanced Bracket Validator",
        "owned_prompt": (
            "Given a string `s` containing only the characters `'('`, `')'`, `'{'`, `'}'`, `'['`, and `']'`, "
            "determine whether the bracket sequence is properly nested and balanced."
        ),
        "topic": "Stack",
        "subtopics": ["Stack", "Strings", "Hash Map"],
        "difficulty": "easy",
        "expected_time_minutes": 15,
        "constraints": [
            "1 <= len(s) <= 10^4",
            "s consists only of parentheses/brackets '()[]{}'.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 's = "()[]{}"',
                "output": "true",
                "explanation": "Each opening delimiter is closed in matching order.",
                "args": ["()[]{}"],
                "expected": True,
            },
            {
                "id": "ex_2",
                "input": 's = "([)]"',
                "output": "false",
                "explanation": "Brackets cross instead of nesting properly.",
                "args": ["([)]"],
                "expected": False,
            },
        ],
        "solution_outline": (
            "Push opening brackets onto a stack. On each closing bracket, verify the stack is non-empty "
            "and its top matches the corresponding opener; at the end, the stack must be empty."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(N)"},
        "edge_cases": [
            "Starts with a closing bracket",
            "Odd-length string",
            "Unclosed opening brackets left at the end",
        ],
        "hidden_tests": [
            {"id": "h1", "input": 's = "("', "output": "false", "args": ["("], "expected": False},
            {"id": "h2", "input": 's = "]"', "output": "false", "args": ["]"], "expected": False},
            {"id": "h3", "input": 's = "{[()]}"', "output": "true", "args": ["{[()]}"], "expected": True},
            {"id": "h4", "input": 's = "((()))[]{}"', "output": "true", "args": ["((()))[]{}"], "expected": True},
            {"id": "h5", "input": 's = "((("', "output": "false", "args": ["((("], "expected": False},
        ],
        "starter_code": {
            "python": "def is_balanced_brackets(s: str) -> bool:\n    # TODO: Validate balanced nesting of delimiters\n    return False\n",
            "javascript": "function isBalancedBrackets(s) {\n    // TODO: Validate balanced nesting of delimiters\n    return false;\n}\n",
            "typescript": "function isBalancedBrackets(s: string): boolean {\n    // TODO: Validate balanced nesting of delimiters\n    return false;\n}\n",
            "go": "func isBalancedBrackets(s string) bool {\n\t// TODO: Validate balanced nesting of delimiters\n\treturn false\n}\n",
            "java": "class Solution {\n    public boolean isBalancedBrackets(String s) {\n        // TODO: Validate balanced nesting of delimiters\n        return false;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    bool isBalancedBrackets(string s) {\n        // TODO: Validate balanced nesting of delimiters\n        return false;\n    }\n};\n",
        },
        "company_pattern_tags": ["Stack", "Parsing", "Warmup"],
        "role_tags": ["swe", "backend", "fullstack", "new_grad"],
        "canonical_practice_links": _lc_link("valid-parentheses", "LeetCode 20. Valid Parentheses", "Easy"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "is_balanced_brackets", "default": "isBalancedBrackets"},
            "params": [{"name": "s", "type": "str"}],
            "returns": "bool",
            "compare": "exact",
        },
    },
    # 9. Stack (2/2)
    {
        "problem_id": "dsa_daily_warmer_wait",
        "title": "Next Warmer Day Distance",
        "owned_prompt": (
            "Given an integer array `temperatures` representing daily temperatures, return an array `answer` "
            "such that `answer[i]` is the number of days you must wait after day `i` to reach a strictly warmer "
            "temperature. If no future day is warmer, set `answer[i] = 0`."
        ),
        "topic": "Stack",
        "subtopics": ["Monotonic Stack", "Arrays"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "1 <= len(temperatures) <= 10^5",
            "30 <= temperatures[i] <= 100",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "temperatures = [73, 74, 75, 71, 69, 72, 76, 73]",
                "output": "[1, 1, 4, 2, 1, 1, 0, 0]",
                "explanation": "Day 2 (75) waits 4 days until day 6 (76).",
                "args": [[73, 74, 75, 71, 69, 72, 76, 73]],
                "expected": [1, 1, 4, 2, 1, 1, 0, 0],
            },
            {
                "id": "ex_2",
                "input": "temperatures = [30, 40, 50, 60]",
                "output": "[1, 1, 1, 0]",
                "explanation": "Each day except the last finds a warmer temperature the next day.",
                "args": [[30, 40, 50, 60]],
                "expected": [1, 1, 1, 0],
            },
        ],
        "solution_outline": (
            "Maintain a monotonic decreasing stack of indices. For each day `i`, while the stack is non-empty "
            "and `temperatures[i] > temperatures[stack[-1]]`, pop `prev = stack.pop()` and set `ans[prev] = i - prev`."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(N)"},
        "edge_cases": [
            "Strictly decreasing temperatures return all zeros",
            "Equal consecutive temperatures do NOT count as strictly warmer",
            "Single element returns [0]",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "temperatures = [90]", "output": "[0]", "args": [[90]], "expected": [0]},
            {"id": "h2", "input": "temperatures = [80, 80, 80]", "output": "[0, 0, 0]", "args": [[80, 80, 80]], "expected": [0, 0, 0]},
            {"id": "h3", "input": "temperatures = [85, 75, 65, 55]", "output": "[0, 0, 0, 0]", "args": [[85, 75, 65, 55]], "expected": [0, 0, 0, 0]},
            {"id": "h4", "input": "temperatures = [70, 70, 71]", "output": "[2, 1, 0]", "args": [[70, 70, 71]], "expected": [2, 1, 0]},
            {"id": "h5", "input": "temperatures = [55, 38, 53, 81, 61, 93, 97, 32, 43, 78]", "output": "[3, 1, 1, 2, 1, 1, 0, 1, 1, 0]", "args": [[55, 38, 53, 81, 61, 93, 97, 32, 43, 78]], "expected": [3, 1, 1, 2, 1, 1, 0, 1, 1, 0]},
        ],
        "starter_code": {
            "python": "def warmer_day_distances(temperatures: list[int]) -> list[int]:\n    # TODO: Return days until a warmer temperature for each index\n    return []\n",
            "javascript": "function warmerDayDistances(temperatures) {\n    // TODO: Return days until a warmer temperature for each index\n    return [];\n}\n",
            "typescript": "function warmerDayDistances(temperatures: number[]): number[] {\n    // TODO: Return days until a warmer temperature for each index\n    return [];\n}\n",
            "go": "func warmerDayDistances(temperatures []int) []int {\n\t// TODO: Return days until a warmer temperature for each index\n\treturn []int{}\n}\n",
            "java": "class Solution {\n    public int[] warmerDayDistances(int[] temperatures) {\n        // TODO: Return days until a warmer temperature for each index\n        return new int[]{};\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<int> warmerDayDistances(vector<int>& temperatures) {\n        // TODO: Return days until a warmer temperature for each index\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["Monotonic Stack", "FAANG"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("daily-temperatures", "LeetCode 739. Daily Temperatures", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "warmer_day_distances", "default": "warmerDayDistances"},
            "params": [{"name": "temperatures", "type": "int[]"}],
            "returns": "int[]",
            "compare": "exact",
        },
    },
    # 10. Binary Search (1/2)
    {
        "problem_id": "dsa_rotated_array_search",
        "title": "Rotated Sorted Array Lookup",
        "owned_prompt": (
            "An integer array `nums` sorted in strictly ascending order was rotated at an unknown pivot index. "
            "Given `nums` and an integer `target`, return the 0-based index of `target` if present, or `-1` otherwise.\n\n"
            "Your algorithm must run in `O(log N)` time."
        ),
        "topic": "Binary Search",
        "subtopics": ["Binary Search", "Arrays"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "1 <= len(nums) <= 5000",
            "-10^4 <= nums[i] <= 10^4",
            "All values in nums are unique.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "nums = [4, 5, 6, 7, 0, 1, 2], target = 0",
                "output": "4",
                "explanation": "0 is located at index 4.",
                "args": [[4, 5, 6, 7, 0, 1, 2], 0],
                "expected": 4,
            },
            {
                "id": "ex_2",
                "input": "nums = [4, 5, 6, 7, 0, 1, 2], target = 3",
                "output": "-1",
                "explanation": "3 does not exist in nums.",
                "args": [[4, 5, 6, 7, 0, 1, 2], 3],
                "expected": -1,
            },
        ],
        "solution_outline": (
            "At each binary search step `mid`, at least one half (`[left..mid]` or `[mid..right]`) is sorted. "
            "Identify the sorted half via `nums[left] <= nums[mid]`, check whether `target` lies within its bounds, "
            "and discard the other half."
        ),
        "complexity_targets": {"time": "O(log N)", "space": "O(1)"},
        "edge_cases": [
            "Array rotated by 0 (already fully sorted)",
            "Single-element array (found vs not found)",
            "Two-element rotated array `[3, 1]`",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "nums = [1], target = 0", "output": "-1", "args": [[1], 0], "expected": -1},
            {"id": "h2", "input": "nums = [1], target = 1", "output": "0", "args": [[1], 1], "expected": 0},
            {"id": "h3", "input": "nums = [3, 1], target = 1", "output": "1", "args": [[3, 1], 1], "expected": 1},
            {"id": "h4", "input": "nums = [1, 2, 3, 4, 5], target = 4", "output": "3", "args": [[1, 2, 3, 4, 5], 4], "expected": 3},
            {"id": "h5", "input": "nums = [6, 7, 1, 2, 3, 4, 5], target = 7", "output": "1", "args": [[6, 7, 1, 2, 3, 4, 5], 7], "expected": 1},
        ],
        "starter_code": {
            "python": "def search_rotated(nums: list[int], target: int) -> int:\n    # TODO: Binary search in rotated ascending array\n    return -1\n",
            "javascript": "function searchRotated(nums, target) {\n    // TODO: Binary search in rotated ascending array\n    return -1;\n}\n",
            "typescript": "function searchRotated(nums: number[], target: number): number {\n    // TODO: Binary search in rotated ascending array\n    return -1;\n}\n",
            "go": "func searchRotated(nums []int, target int) int {\n\t// TODO: Binary search in rotated ascending array\n\treturn -1\n}\n",
            "java": "class Solution {\n    public int searchRotated(int[] nums, int target) {\n        // TODO: Binary search in rotated ascending array\n        return -1;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int searchRotated(vector<int>& nums, int target) {\n        // TODO: Binary search in rotated ascending array\n        return -1;\n    }\n};\n",
        },
        "company_pattern_tags": ["Binary Search", "FAANG"],
        "role_tags": ["swe", "backend", "systems"],
        "canonical_practice_links": _lc_link("search-in-rotated-sorted-array", "LeetCode 33. Search in Rotated Sorted Array", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "search_rotated", "default": "searchRotated"},
            "params": [{"name": "nums", "type": "int[]"}, {"name": "target", "type": "int"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 11. Binary Search (2/2)
    {
        "problem_id": "dsa_shipping_capacity_search",
        "title": "Minimum Fleet Shipping Capacity",
        "owned_prompt": (
            "A conveyor belt carries packages with weights given in order by `weights`. Each day, you load "
            "packages in order onto a ship without exceeding its maximum weight capacity. "
            "Return the minimum ship capacity required to ship all packages within `days` days."
        ),
        "topic": "Binary Search",
        "subtopics": ["Binary Search", "Greedy", "Arrays"],
        "difficulty": "medium",
        "expected_time_minutes": 25,
        "constraints": [
            "1 <= days <= len(weights) <= 5 * 10^4",
            "1 <= weights[i] <= 500",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "weights = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], days = 5",
                "output": "15",
                "explanation": "Capacity 15 ships [1..5], [6,7], [8], [9], [10] in 5 days.",
                "args": [[1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 5],
                "expected": 15,
            },
            {
                "id": "ex_2",
                "input": "weights = [3, 2, 2, 4, 1, 4], days = 3",
                "output": "6",
                "explanation": "Capacity 6 ships [3,2], [2,4], [1,4] in 3 days.",
                "args": [[3, 2, 2, 4, 1, 4], 3],
                "expected": 6,
            },
        ],
        "solution_outline": (
            "Binary search the monotonic feasibility space `[max(weights), sum(weights)]`. "
            "For candidate capacity `mid`, greedily pack consecutive weights and check if days needed <= `days`."
        ),
        "complexity_targets": {"time": "O(N log(sum(weights)))", "space": "O(1)"},
        "edge_cases": [
            "days == 1 requires capacity == sum(weights)",
            "days == len(weights) requires capacity == max(weights)",
            "Packages cannot be reordered",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "weights = [1, 2, 3, 1, 1], days = 4", "output": "3", "args": [[1, 2, 3, 1, 1], 4], "expected": 3},
            {"id": "h2", "input": "weights = [10], days = 1", "output": "10", "args": [[10], 1], "expected": 10},
            {"id": "h3", "input": "weights = [5, 5, 5, 5], days = 2", "output": "10", "args": [[5, 5, 5, 5], 2], "expected": 10},
            {"id": "h4", "input": "weights = [5, 5, 5, 5], days = 4", "output": "5", "args": [[5, 5, 5, 5], 4], "expected": 5},
            {"id": "h5", "input": "weights = [1, 2, 3, 4, 5], days = 1", "output": "15", "args": [[1, 2, 3, 4, 5], 1], "expected": 15},
        ],
        "starter_code": {
            "python": "def min_shipping_capacity(weights: list[int], days: int) -> int:\n    # TODO: Binary search minimum feasible ship capacity\n    return 0\n",
            "javascript": "function minShippingCapacity(weights, days) {\n    // TODO: Binary search minimum feasible ship capacity\n    return 0;\n}\n",
            "typescript": "function minShippingCapacity(weights: number[], days: number): number {\n    // TODO: Binary search minimum feasible ship capacity\n    return 0;\n}\n",
            "go": "func minShippingCapacity(weights []int, days int) int {\n\t// TODO: Binary search minimum feasible ship capacity\n\treturn 0\n}\n",
            "java": "class Solution {\n    public int minShippingCapacity(int[] weights, int days) {\n        // TODO: Binary search minimum feasible ship capacity\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int minShippingCapacity(vector<int>& weights, int days) {\n        // TODO: Binary search minimum feasible ship capacity\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["Binary Search", "Logistics", "Amazon"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("capacity-to-ship-packages-within-d-days", "LeetCode 1011. Capacity To Ship Packages Within D Days", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "min_shipping_capacity", "default": "minShippingCapacity"},
            "params": [{"name": "weights", "type": "int[]"}, {"name": "days", "type": "int"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 12. Linked List/Design (1/2)
    {
        "problem_id": "dsa_reverse_linked_list",
        "title": "In-Place Singly Linked List Reversal",
        "owned_prompt": (
            "Given the `head` of a singly linked list (`ListNode` with `.val` and `.next` fields), "
            "reverse the list in-place and return the new head."
        ),
        "topic": "Linked List/Design",
        "subtopics": ["Linked List", "Pointers"],
        "difficulty": "easy",
        "expected_time_minutes": 15,
        "constraints": [
            "0 <= number of nodes <= 5000",
            "-5000 <= Node.val <= 5000",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "head = [1, 2, 3, 4, 5]",
                "output": "[5, 4, 3, 2, 1]",
                "explanation": "Reversing node links yields 5 -> 4 -> 3 -> 2 -> 1.",
                "args": [[1, 2, 3, 4, 5]],
                "expected": [5, 4, 3, 2, 1],
            },
            {
                "id": "ex_2",
                "input": "head = [1, 2]",
                "output": "[2, 1]",
                "explanation": "Two-node list reverses to [2, 1].",
                "args": [[1, 2]],
                "expected": [2, 1],
            },
        ],
        "solution_outline": (
            "Maintain `prev = None` and `curr = head`. At each step save `nxt = curr.next`, "
            "set `curr.next = prev`, advance `prev = curr`, and `curr = nxt`. Return `prev`."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(1)"},
        "edge_cases": [
            "Empty list (`None` / `null`)",
            "Single-node list",
            "Negative or duplicate node values",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "head = []", "output": "[]", "args": [[]], "expected": []},
            {"id": "h2", "input": "head = [42]", "output": "[42]", "args": [[42]], "expected": [42]},
            {"id": "h3", "input": "head = [-1, 0, 1]", "output": "[1, 0, -1]", "args": [[-1, 0, 1]], "expected": [1, 0, -1]},
            {"id": "h4", "input": "head = [9, 9, 8]", "output": "[8, 9, 9]", "args": [[9, 9, 8]], "expected": [8, 9, 9]},
            {"id": "h5", "input": "head = [10, 20, 30, 40]", "output": "[40, 30, 20, 10]", "args": [[10, 20, 30, 40]], "expected": [40, 30, 20, 10]},
        ],
        "starter_code": {
            "python": "# Definition for singly-linked list (provided by runner):\n# class ListNode:\n#     def __init__(self, val=0, next=None):\n#         self.val = val\n#         self.next = next\n\ndef reverse_linked_list(head):\n    # TODO: Reverse the singly linked list and return new head\n    return None\n",
            "javascript": "// Definition for singly-linked list (provided by runner): ListNode(val, next)\nfunction reverseLinkedList(head) {\n    // TODO: Reverse the singly linked list and return new head\n    return null;\n}\n",
            "typescript": "// ListNode { val: number; next: ListNode | null } is provided by runner\nfunction reverseLinkedList(head: ListNode | null): ListNode | null {\n    // TODO: Reverse the singly linked list and return new head\n    return null;\n}\n",
            "go": "// ListNode { Val int; Next *ListNode } is provided by runner\nfunc reverseLinkedList(head *ListNode) *ListNode {\n\t// TODO: Reverse the singly linked list and return new head\n\treturn nil\n}\n",
            "java": "// ListNode { int val; ListNode next; } is provided by runner\nclass Solution {\n    public ListNode reverseLinkedList(ListNode head) {\n        // TODO: Reverse the singly linked list and return new head\n        return null;\n    }\n}\n",
            "cpp": "// struct ListNode { int val; ListNode *next; }; is provided by runner\nclass Solution {\npublic:\n    ListNode* reverseLinkedList(ListNode* head) {\n        // TODO: Reverse the singly linked list and return new head\n        return nullptr;\n    }\n};\n",
        },
        "company_pattern_tags": ["Linked List", "Pointers", "Warmup"],
        "role_tags": ["swe", "backend", "systems", "new_grad"],
        "canonical_practice_links": _lc_link("reverse-linked-list", "LeetCode 206. Reverse Linked List", "Easy"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "reverse_linked_list", "default": "reverseLinkedList"},
            "params": [{"name": "head", "type": "list_node"}],
            "returns": "list_node",
            "compare": "exact",
        },
    },
    # 13. Linked List/Design (2/2)
    {
        "problem_id": "dsa_lru_cache",
        "title": "O(1) Least Recently Used Cache",
        "owned_prompt": (
            "Design an `LRUCache` data structure that enforces Least Recently Used eviction:\n"
            "- `LRUCache(capacity)`: initializes the cache with positive `capacity`.\n"
            "- `get(key)`: returns the value if `key` exists (and marks it most recently used), otherwise `-1`.\n"
            "- `put(key, value)`: inserts or updates `key`. When inserting past `capacity`, evict the least recently used key.\n\n"
            "Both `get` and `put` must run in `O(1)` average time."
        ),
        "topic": "Linked List/Design",
        "subtopics": ["Linked List", "Hash Map", "Design"],
        "difficulty": "medium",
        "expected_time_minutes": 30,
        "constraints": [
            "1 <= capacity <= 3000",
            "0 <= key <= 10^4",
            "0 <= value <= 10^5",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 'ops = ["LRUCache","put","put","get","put","get","put","get","get","get"], args = [[2],[1,1],[2,2],[1],[3,3],[2],[4,4],[1],[3],[4]]',
                "output": "[null, null, null, 1, null, -1, null, -1, 3, 4]",
                "explanation": "Evicts key 2 when key 3 is inserted, then evicts key 1 when key 4 is inserted.",
                "args": [["LRUCache", "put", "put", "get", "put", "get", "put", "get", "get", "get"], [[2], [1, 1], [2, 2], [1], [3, 3], [2], [4, 4], [1], [3], [4]]],
                "expected": [None, None, None, 1, None, -1, None, -1, 3, 4],
            },
            {
                "id": "ex_2",
                "input": 'ops = ["LRUCache","put","get","put","get","get"], args = [[1],[2,1],[2],[3,2],[2],[3]]',
                "output": "[null, null, 1, null, -1, 2]",
                "explanation": "Capacity 1 evicts key 2 as soon as key 3 is inserted.",
                "args": [["LRUCache", "put", "get", "put", "get", "get"], [[1], [2, 1], [2], [3, 2], [2], [3]]],
                "expected": [None, None, 1, None, -1, 2],
            },
        ],
        "solution_outline": (
            "Combine a hash map `key -> Node` with a doubly linked list bounded by sentinel `head` and `tail` nodes. "
            "Move accessed/updated nodes to the MRU end in O(1); evict from the LRU end when size exceeds `capacity`."
        ),
        "complexity_targets": {"time": "O(1) per operation", "space": "O(capacity)"},
        "edge_cases": [
            "Capacity == 1",
            "Updating an existing key via `put` must refresh its recency without evicting another key",
            "`get` on a missing key must not modify cache order",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "capacity=2 update recency on put", "output": "[null,null,null,null,null,20,-1]", "args": [["LRUCache", "put", "put", "put", "put", "get", "get"], [[2], [1, 10], [2, 20], [1, 100], [3, 30], [2], [1]]], "expected": [None, None, None, None, None, -1, 100]},
            {"id": "h2", "input": "capacity=2 get refreshes key", "output": "[null,null,null,1,null,-1,1]", "args": [["LRUCache", "put", "put", "get", "put", "get", "get"], [[2], [1, 1], [2, 2], [1], [3, 3], [2], [1]]], "expected": [None, None, None, 1, None, -1, 1]},
            {"id": "h3", "input": "missing get", "output": "[null,-1]", "args": [["LRUCache", "get"], [[2], [99]]], "expected": [None, -1]},
            {"id": "h4", "input": "overwrite capacity 1", "output": "[null,null,null,5]", "args": [["LRUCache", "put", "put", "get"], [[1], [1, 2], [1, 5], [1]]], "expected": [None, None, None, 5]},
            {"id": "h5", "input": "capacity 3 sequence", "output": "[null,null,null,null,null,20,-1,40]", "args": [["LRUCache", "put", "put", "put", "get", "put", "get", "get"], [[3], [1, 10], [2, 20], [3, 30], [1], [4, 40], [2], [4]]], "expected": [None, None, None, None, 10, None, -1, 40]},
        ],
        "starter_code": {
            "python": "class LRUCache:\n    def __init__(self, capacity: int):\n        # TODO: Initialize O(1) LRU cache\n        pass\n\n    def get(self, key: int) -> int:\n        return -1\n\n    def put(self, key: int, value: int) -> None:\n        pass\n",
            "javascript": "class LRUCache {\n    constructor(capacity) {\n        // TODO: Initialize O(1) LRU cache\n    }\n    get(key) {\n        return -1;\n    }\n    put(key, value) {\n    }\n}\n",
            "typescript": "class LRUCache {\n    constructor(capacity: number) {\n        // TODO: Initialize O(1) LRU cache\n    }\n    get(key: number): number {\n        return -1;\n    }\n    put(key: number, value: number): void {\n    }\n}\n",
            "go": "type LRUCache struct {\n\t// TODO\n}\n\nfunc Constructor(capacity int) LRUCache {\n\treturn LRUCache{}\n}\n\nfunc (c *LRUCache) Get(key int) int {\n\treturn -1\n}\n\nfunc (c *LRUCache) Put(key int, value int) {\n}\n",
            "java": "class LRUCache {\n    public LRUCache(int capacity) {\n        // TODO\n    }\n    public int get(int key) {\n        return -1;\n    }\n    public void put(int key, int value) {\n    }\n}\n",
            "cpp": "class LRUCache {\npublic:\n    LRUCache(int capacity) {\n        // TODO\n    }\n    int get(int key) {\n        return -1;\n    }\n    void put(int key, int value) {\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "Design", "Cache", "Systems"],
        "role_tags": ["swe", "backend", "systems", "senior"],
        "canonical_practice_links": _lc_link("lru-cache", "LeetCode 146. LRU Cache", "Medium"),
        "harness_spec": {
            "mode": "class_ops",
            "class_name": "LRUCache",
            "ctor_params": ["int"],
            "methods": {
                "get": {"params": ["int"], "returns": "int", "py": "get", "default": "get", "go": "Get"},
                "put": {"params": ["int", "int"], "returns": "void", "py": "put", "default": "put", "go": "Put"},
            },
            "compare": "exact",
        },
    },
    # 14. Trees (1/3)
    {
        "problem_id": "dsa_binary_tree_depth",
        "title": "Maximum Binary Tree Depth",
        "owned_prompt": (
            "Given the `root` of a binary tree (`TreeNode` with `.val`, `.left`, `.right`), "
            "return its maximum depth (the number of nodes along the longest path from the root "
            "down to the farthest leaf node)."
        ),
        "topic": "Trees",
        "subtopics": ["Binary Tree", "DFS", "BFS", "Recursion"],
        "difficulty": "easy",
        "expected_time_minutes": 15,
        "constraints": [
            "0 <= number of nodes <= 10^4",
            "-100 <= Node.val <= 100",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "root = [3, 9, 20, null, null, 15, 7]",
                "output": "3",
                "explanation": "Longest path has 3 nodes (3 -> 20 -> 15 or 7).",
                "args": [[3, 9, 20, None, None, 15, 7]],
                "expected": 3,
            },
            {
                "id": "ex_2",
                "input": "root = [1, null, 2]",
                "output": "2",
                "explanation": "Path 1 -> 2 has depth 2.",
                "args": [[1, None, 2]],
                "expected": 2,
            },
        ],
        "solution_outline": (
            "Recursively return `0` for `None` and `1 + max(depth(root.left), depth(root.right))` otherwise, "
            "or perform iterative BFS counting levels."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(H)"},
        "edge_cases": [
            "Empty tree (`None` / `null`) returns 0",
            "Skewed linked-list-like tree",
            "Single-node tree returns 1",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "root = []", "output": "0", "args": [[]], "expected": 0},
            {"id": "h2", "input": "root = [1]", "output": "1", "args": [[1]], "expected": 1},
            {"id": "h3", "input": "root = [1, 2, null, 3, null, 4]", "output": "4", "args": [[1, 2, None, 3, None, 4]], "expected": 4},
            {"id": "h4", "input": "root = [1, 2, 3, 4, 5, 6, 7]", "output": "3", "args": [[1, 2, 3, 4, 5, 6, 7]], "expected": 3},
            {"id": "h5", "input": "root = [0, null, 1, null, 2]", "output": "3", "args": [[0, None, 1, None, 2]], "expected": 3},
        ],
        "starter_code": {
            "python": "# TreeNode(val, left, right) is provided by runner\ndef max_tree_depth(root) -> int:\n    # TODO: Return maximum depth of the binary tree\n    return 0\n",
            "javascript": "// TreeNode(val, left, right) is provided by runner\nfunction maxTreeDepth(root) {\n    // TODO: Return maximum depth of the binary tree\n    return 0;\n}\n",
            "typescript": "// TreeNode { val: number; left: TreeNode | null; right: TreeNode | null } is provided by runner\nfunction maxTreeDepth(root: TreeNode | null): number {\n    // TODO: Return maximum depth of the binary tree\n    return 0;\n}\n",
            "go": "// TreeNode { Val int; Left *TreeNode; Right *TreeNode } is provided by runner\nfunc maxTreeDepth(root *TreeNode) int {\n\t// TODO: Return maximum depth of the binary tree\n\treturn 0\n}\n",
            "java": "// TreeNode { int val; TreeNode left; TreeNode right; } is provided by runner\nclass Solution {\n    public int maxTreeDepth(TreeNode root) {\n        // TODO: Return maximum depth of the binary tree\n        return 0;\n    }\n}\n",
            "cpp": "// struct TreeNode { int val; TreeNode *left; TreeNode *right; }; is provided by runner\nclass Solution {\npublic:\n    int maxTreeDepth(TreeNode* root) {\n        // TODO: Return maximum depth of the binary tree\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["Trees", "DFS", "Warmup"],
        "role_tags": ["swe", "backend", "fullstack", "new_grad"],
        "canonical_practice_links": _lc_link("maximum-depth-of-binary-tree", "LeetCode 104. Maximum Depth of Binary Tree", "Easy"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "max_tree_depth", "default": "maxTreeDepth"},
            "params": [{"name": "root", "type": "tree_node"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 15. Trees (2/3)
    {
        "problem_id": "dsa_level_order_batches",
        "title": "Binary Tree Level-Order Batches",
        "owned_prompt": (
            "Given the `root` of a binary tree, return its node values grouped level by level from top to bottom, "
            "left to right within each level."
        ),
        "topic": "Trees",
        "subtopics": ["Binary Tree", "BFS", "Queue"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "0 <= number of nodes <= 2000",
            "-1000 <= Node.val <= 1000",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "root = [3, 9, 20, null, null, 15, 7]",
                "output": "[[3], [9, 20], [15, 7]]",
                "explanation": "Three depth levels from root to leaves.",
                "args": [[3, 9, 20, None, None, 15, 7]],
                "expected": [[3], [9, 20], [15, 7]],
            },
            {
                "id": "ex_2",
                "input": "root = [1]",
                "output": "[[1]]",
                "explanation": "Single node yields one level.",
                "args": [[1]],
                "expected": [[1]],
            },
        ],
        "solution_outline": (
            "Use a FIFO queue initialized with `root`. In each outer iteration, snapshot `level_size = len(queue)`, "
            "pop exactly `level_size` nodes, record their values, and enqueue non-null children."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(N)"},
        "edge_cases": [
            "Empty tree returns `[]`",
            "Unbalanced tree with missing left or right subtrees",
            "Negative node values",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "root = []", "output": "[]", "args": [[]], "expected": []},
            {"id": "h2", "input": "root = [1, 2, null, 3]", "output": "[[1], [2], [3]]", "args": [[1, 2, None, 3]], "expected": [[1], [2], [3]]},
            {"id": "h3", "input": "root = [1, null, 2, null, 3]", "output": "[[1], [2], [3]]", "args": [[1, None, 2, None, 3]], "expected": [[1], [2], [3]]},
            {"id": "h4", "input": "root = [-10, 5, 15, 2, null, null, 20]", "output": "[[-10], [5, 15], [2, 20]]", "args": [[-10, 5, 15, 2, None, None, 20]], "expected": [[-10], [5, 15], [2, 20]]},
            {"id": "h5", "input": "root = [1, 2, 3, 4, 5, 6, 7]", "output": "[[1], [2, 3], [4, 5, 6, 7]]", "args": [[1, 2, 3, 4, 5, 6, 7]], "expected": [[1], [2, 3], [4, 5, 6, 7]]},
        ],
        "starter_code": {
            "python": "# TreeNode(val, left, right) is provided by runner\ndef level_order_batches(root) -> list[list[int]]:\n    # TODO: Return level-by-level traversal of binary tree\n    return []\n",
            "javascript": "// TreeNode(val, left, right) is provided by runner\nfunction levelOrderBatches(root) {\n    // TODO: Return level-by-level traversal of binary tree\n    return [];\n}\n",
            "typescript": "// TreeNode { val: number; left: TreeNode | null; right: TreeNode | null } is provided by runner\nfunction levelOrderBatches(root: TreeNode | null): number[][] {\n    // TODO: Return level-by-level traversal of binary tree\n    return [];\n}\n",
            "go": "// TreeNode { Val int; Left *TreeNode; Right *TreeNode } is provided by runner\nfunc levelOrderBatches(root *TreeNode) [][]int {\n\t// TODO: Return level-by-level traversal of binary tree\n\treturn [][]int{}\n}\n",
            "java": "// TreeNode { int val; TreeNode left; TreeNode right; } is provided by runner\nimport java.util.*;\nclass Solution {\n    public List<List<Integer>> levelOrderBatches(TreeNode root) {\n        // TODO: Return level-by-level traversal of binary tree\n        return new ArrayList<>();\n    }\n}\n",
            "cpp": "// struct TreeNode { int val; TreeNode *left; TreeNode *right; }; is provided by runner\nclass Solution {\npublic:\n    vector<vector<int>> levelOrderBatches(TreeNode* root) {\n        // TODO: Return level-by-level traversal of binary tree\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["Trees", "BFS", "FAANG"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("binary-tree-level-order-traversal", "LeetCode 102. Binary Tree Level Order Traversal", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "level_order_batches", "default": "levelOrderBatches"},
            "params": [{"name": "root", "type": "tree_node"}],
            "returns": "list_int_list",
            "compare": "exact",
        },
    },
    # 16. Trees (3/3)
    {
        "problem_id": "dsa_validate_bst",
        "title": "Binary Search Tree Invariant Check",
        "owned_prompt": (
            "Given the `root` of a binary tree, determine whether it is a valid Binary Search Tree (BST).\n\n"
            "Every node in a node's left subtree must have a value strictly less than the node's value, "
            "and every node in its right subtree must have a value strictly greater than the node's value."
        ),
        "topic": "Trees",
        "subtopics": ["Binary Tree", "DFS", "Recursion"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "1 <= number of nodes <= 10^4",
            "-2^31 <= Node.val <= 2^31 - 1",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "root = [2, 1, 3]",
                "output": "true",
                "explanation": "Left child 1 < 2 and right child 3 > 2.",
                "args": [[2, 1, 3]],
                "expected": True,
            },
            {
                "id": "ex_2",
                "input": "root = [5, 1, 4, null, null, 3, 6]",
                "output": "false",
                "explanation": "Right child 4 is less than root 5.",
                "args": [[5, 1, 4, None, None, 3, 6]],
                "expected": False,
            },
        ],
        "solution_outline": (
            "Carry `(low, high)` exclusive bounds down DFS: root starts with `(-inf, +inf)`, left child inherits "
            "`(low, node.val)`, right child inherits `(node.val, high)`. Fail if `not (low < node.val < high)`."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(H)"},
        "edge_cases": [
            "Deep descendant violating an ancestor bound (e.g., [5, 4, 6, null, null, 3, 7])",
            "Equal duplicate node values must return False",
            "32-bit int boundary values (use 64-bit / unbounded sentinel)",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "root = [5, 4, 6, null, null, 3, 7]", "output": "false", "args": [[5, 4, 6, None, None, 3, 7]], "expected": False},
            {"id": "h2", "input": "root = [2, 2, 2]", "output": "false", "args": [[2, 2, 2]], "expected": False},
            {"id": "h3", "input": "root = [1]", "output": "true", "args": [[1]], "expected": True},
            {"id": "h4", "input": "root = [10, 5, 15, 2, 7, 12, 20]", "output": "true", "args": [[10, 5, 15, 2, 7, 12, 20]], "expected": True},
            {"id": "h5", "input": "root = [-2147483648, null, 2147483647]", "output": "true", "args": [[-2147483648, None, 2147483647]], "expected": True},
        ],
        "starter_code": {
            "python": "# TreeNode(val, left, right) is provided by runner\ndef is_valid_bst(root) -> bool:\n    # TODO: Verify strict BST ordering bounds\n    return False\n",
            "javascript": "// TreeNode(val, left, right) is provided by runner\nfunction isValidBST(root) {\n    // TODO: Verify strict BST ordering bounds\n    return false;\n}\n",
            "typescript": "// TreeNode { val: number; left: TreeNode | null; right: TreeNode | null } is provided by runner\nfunction isValidBST(root: TreeNode | null): boolean {\n    // TODO: Verify strict BST ordering bounds\n    return false;\n}\n",
            "go": "// TreeNode { Val int; Left *TreeNode; Right *TreeNode } is provided by runner\nfunc isValidBST(root *TreeNode) bool {\n\t// TODO: Verify strict BST ordering bounds\n\treturn false\n}\n",
            "java": "// TreeNode { int val; TreeNode left; TreeNode right; } is provided by runner\nclass Solution {\n    public boolean isValidBST(TreeNode root) {\n        // TODO: Verify strict BST ordering bounds\n        return false;\n    }\n}\n",
            "cpp": "// struct TreeNode { int val; TreeNode *left; TreeNode *right; }; is provided by runner\nclass Solution {\npublic:\n    bool isValidBST(TreeNode* root) {\n        // TODO: Verify strict BST ordering bounds\n        return false;\n    }\n};\n",
        },
        "company_pattern_tags": ["Trees", "DFS", "FAANG"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("validate-binary-search-tree", "LeetCode 98. Validate Binary Search Tree", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "is_valid_bst", "default": "isValidBST"},
            "params": [{"name": "root", "type": "tree_node"}],
            "returns": "bool",
            "compare": "exact",
        },
    },
    # 17. Graphs (1/3)
    {
        "problem_id": "dsa_connected_land_clusters",
        "title": "Grid Connected Land Clusters",
        "owned_prompt": (
            "Given an `m x n` 2D integer grid where `1` represents land and `0` represents water, "
            "return the total number of separate land clusters (islands). Cells connect horizontally "
            "or vertically (not diagonally)."
        ),
        "topic": "Graphs",
        "subtopics": ["BFS", "DFS", "Matrix", "Connected Components"],
        "difficulty": "medium",
        "expected_time_minutes": 25,
        "constraints": [
            "1 <= m, n <= 300",
            "grid[r][c] is 0 or 1.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "grid = [[1,1,1,1,0],[1,1,0,1,0],[1,1,0,0,0],[0,0,0,0,0]]",
                "output": "1",
                "explanation": "All land cells form a single connected component.",
                "args": [[[1, 1, 1, 1, 0], [1, 1, 0, 1, 0], [1, 1, 0, 0, 0], [0, 0, 0, 0, 0]]],
                "expected": 1,
            },
            {
                "id": "ex_2",
                "input": "grid = [[1,1,0,0,0],[1,1,0,0,0],[0,0,1,0,0],[0,0,0,1,1]]",
                "output": "3",
                "explanation": "Three distinct land clusters exist.",
                "args": [[[1, 1, 0, 0, 0], [1, 1, 0, 0, 0], [0, 0, 1, 0, 0], [0, 0, 0, 1, 1]]],
                "expected": 3,
            },
        ],
        "solution_outline": (
            "Scan every cell `(r, c)`. Whenever `grid[r][c] == 1`, increment `clusters` and run iterative BFS "
            "or DFS to mark all 4-directionally reachable land cells as visited (`0`)."
        ),
        "complexity_targets": {"time": "O(M * N)", "space": "O(M * N)"},
        "edge_cases": [
            "All water grid returns 0",
            "All land grid returns 1",
            "Diagonal land cells are separate islands",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "grid = [[0,0],[0,0]]", "output": "0", "args": [[[0, 0], [0, 0]]], "expected": 0},
            {"id": "h2", "input": "grid = [[1]]", "output": "1", "args": [[[1]]], "expected": 1},
            {"id": "h3", "input": "grid = [[1,0],[0,1]]", "output": "2", "args": [[[1, 0], [0, 1]]], "expected": 2},
            {"id": "h4", "input": "grid = [[1,0,1,0,1]]", "output": "3", "args": [[[1, 0, 1, 0, 1]]], "expected": 3},
            {"id": "h5", "input": "grid = [[1,1,1],[0,1,0],[1,1,1]]", "output": "1", "args": [[[1, 1, 1], [0, 1, 0], [1, 1, 1]]], "expected": 1},
        ],
        "starter_code": {
            "python": "def count_land_clusters(grid: list[list[int]]) -> int:\n    # TODO: Count 4-directionally connected islands of 1s\n    return 0\n",
            "javascript": "function countLandClusters(grid) {\n    // TODO: Count 4-directionally connected islands of 1s\n    return 0;\n}\n",
            "typescript": "function countLandClusters(grid: number[][]): number {\n    // TODO: Count 4-directionally connected islands of 1s\n    return 0;\n}\n",
            "go": "func countLandClusters(grid [][]int) int {\n\t// TODO: Count 4-directionally connected islands of 1s\n\treturn 0\n}\n",
            "java": "class Solution {\n    public int countLandClusters(int[][] grid) {\n        // TODO: Count 4-directionally connected islands of 1s\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int countLandClusters(vector<vector<int>>& grid) {\n        // TODO: Count 4-directionally connected islands of 1s\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["FAANG", "BFS", "DFS", "Graphs"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("number-of-islands", "LeetCode 200. Number of Islands", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "count_land_clusters", "default": "countLandClusters"},
            "params": [{"name": "grid", "type": "int[][]"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 18. Graphs (2/3)
    {
        "problem_id": "dsa_course_dependency_order",
        "title": "Prerequisite Topological Schedule",
        "owned_prompt": (
            "There are `num_courses` courses labeled `0` through `num_courses - 1`. You are given a list of "
            "prerequisite pairs `[course, prereq]` meaning `prereq` must be completed before `course`.\n\n"
            "Return any valid ordering of all courses that satisfies every prerequisite, or return an empty list `[]` "
            "if a cycle makes completion impossible."
        ),
        "topic": "Graphs",
        "subtopics": ["Topological Sort", "BFS", "Graphs"],
        "difficulty": "medium",
        "expected_time_minutes": 25,
        "constraints": [
            "1 <= num_courses <= 2000",
            "0 <= len(prerequisites) <= 5000",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "num_courses = 2, prerequisites = [[1, 0]]",
                "output": "[0, 1]",
                "explanation": "Course 0 must come before course 1.",
                "args": [2, [[1, 0]]],
                "expected": [0, 1],
            },
            {
                "id": "ex_2",
                "input": "num_courses = 4, prerequisites = [[1, 0], [2, 0], [3, 1], [3, 2]]",
                "output": "[0, 1, 2, 3]",
                "explanation": "0 precedes 1 and 2, which both precede 3.",
                "args": [4, [[1, 0], [2, 0], [3, 1], [3, 2]]],
                "expected": [0, 1, 2, 3],
            },
        ],
        "solution_outline": (
            "Build directed adjacency list `prereq -> course` and in-degree array. Seed a queue with all nodes having "
            "in-degree 0 (Kahn's algorithm), pop nodes into `order`, decrement neighbors' in-degrees, and check `len(order) == num_courses`."
        ),
        "complexity_targets": {"time": "O(V + E)", "space": "O(V + E)"},
        "edge_cases": [
            "Cycle of 2 or more courses returns `[]`",
            "No prerequisites returns any permutation `[0..num_courses-1]`",
            "Disconnected components",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "num_courses = 1, prerequisites = []", "output": "[0]", "args": [1, []], "expected": [0]},
            {"id": "h2", "input": "num_courses = 2, prerequisites = [[1,0],[0,1]]", "output": "[]", "args": [2, [[1, 0], [0, 1]]], "expected": []},
            {"id": "h3", "input": "num_courses = 3, prerequisites = [[1,0],[2,1]]", "output": "[0, 1, 2]", "args": [3, [[1, 0], [2, 1]]], "expected": [0, 1, 2]},
            {"id": "h4", "input": "num_courses = 3, prerequisites = [[0,1],[1,2],[2,0]]", "output": "[]", "args": [3, [[0, 1], [1, 2], [2, 0]]], "expected": []},
            {"id": "h5", "input": "num_courses = 5, prerequisites = [[1,0],[2,1],[3,1],[4,2],[4,3]]", "output": "[0, 1, 2, 3, 4]", "args": [5, [[1, 0], [2, 1], [3, 1], [4, 2], [4, 3]]], "expected": [0, 1, 2, 3, 4]},
        ],
        "starter_code": {
            "python": "def find_course_order(num_courses: int, prerequisites: list[list[int]]) -> list[int]:\n    # TODO: Return a valid topological course ordering or [] if cyclic\n    return []\n",
            "javascript": "function findCourseOrder(numCourses, prerequisites) {\n    // TODO: Return a valid topological course ordering or [] if cyclic\n    return [];\n}\n",
            "typescript": "function findCourseOrder(numCourses: number, prerequisites: number[][]): number[] {\n    // TODO: Return a valid topological course ordering or [] if cyclic\n    return [];\n}\n",
            "go": "func findCourseOrder(numCourses int, prerequisites [][]int) []int {\n\t// TODO: Return a valid topological course ordering or [] if cyclic\n\treturn []int{}\n}\n",
            "java": "class Solution {\n    public int[] findCourseOrder(int numCourses, int[][] prerequisites) {\n        // TODO: Return a valid topological course ordering or empty array if cyclic\n        return new int[]{};\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<int> findCourseOrder(int numCourses, vector<vector<int>>& prerequisites) {\n        // TODO: Return a valid topological course ordering or {} if cyclic\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["Topological Sort", "Graphs", "FAANG"],
        "role_tags": ["swe", "backend", "systems"],
        "canonical_practice_links": _lc_link("course-schedule-ii", "LeetCode 210. Course Schedule II", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "find_course_order", "default": "findCourseOrder"},
            "params": [{"name": "num_courses", "type": "int"}, {"name": "prerequisites", "type": "int[][]"}],
            "returns": "int[]",
            "compare": "valid_topo_order",
        },
    },
    # 19. Graphs (3/3)
    {
        "problem_id": "dsa_word_mutation_hops",
        "title": "Shortest Dictionary Word Transformation",
        "owned_prompt": (
            "Given `begin_word`, `end_word`, and a dictionary `word_list`, return the number of words in the "
            "shortest transformation sequence from `begin_word` to `end_word` where each step changes exactly one "
            "character and every intermediate word (plus `end_word`) must exist in `word_list`.\n\n"
            "Return `0` if no valid transformation sequence exists."
        ),
        "topic": "Graphs",
        "subtopics": ["BFS", "Strings", "Shortest Path"],
        "difficulty": "hard",
        "expected_time_minutes": 35,
        "constraints": [
            "1 <= len(begin_word) <= 10",
            "1 <= len(word_list) <= 5000",
            "All words have the same length and lowercase letters.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 'begin_word = "hit", end_word = "cog", word_list = ["hot","dot","dog","lot","log","cog"]',
                "output": "5",
                "explanation": "hit -> hot -> dot -> dog -> cog uses 5 words.",
                "args": ["hit", "cog", ["hot", "dot", "dog", "lot", "log", "cog"]],
                "expected": 5,
            },
            {
                "id": "ex_2",
                "input": 'begin_word = "hit", end_word = "cog", word_list = ["hot","dot","dog","lot","log"]',
                "output": "0",
                "explanation": "end_word 'cog' is absent from word_list.",
                "args": ["hit", "cog", ["hot", "dot", "dog", "lot", "log"]],
                "expected": 0,
            },
        ],
        "solution_outline": (
            "Model words as nodes in an unweighted graph where edges connect words differing by 1 letter. "
            "Run BFS (or bidirectional BFS) from `begin_word` using wildcard pattern buckets like `h*t` to find neighbors."
        ),
        "complexity_targets": {"time": "O(N * L^2)", "space": "O(N * L)"},
        "edge_cases": [
            "`end_word` not in `word_list` returns 0",
            "Direct 1-character hop returns 2",
            "Disconnected dictionary returns 0",
        ],
        "hidden_tests": [
            {"id": "h1", "input": 'begin="a", end="c", list=["a","b","c"]', "output": "2", "args": ["a", "c", ["a", "b", "c"]], "expected": 2},
            {"id": "h2", "input": 'begin="hot", end="dog", list=["hot","dog"]', "output": "0", "args": ["hot", "dog", ["hot", "dog"]], "expected": 0},
            {"id": "h3", "input": 'begin="red", end="tax", list=["ted","tex","red","tax","tad","den","rex","pee"]', "output": "4", "args": ["red", "tax", ["ted", "tex", "red", "tax", "tad", "den", "rex", "pee"]], "expected": 4},
            {"id": "h4", "input": 'begin="lost", end="cost", list=["most","fist","lost","cost","fish"]', "output": "2", "args": ["lost", "cost", ["most", "fist", "lost", "cost", "fish"]], "expected": 2},
            {"id": "h5", "input": 'begin="game", end="thee", list=["fame","fume","flee","thee","tame","time"]', "output": "0", "args": ["game", "thee", ["fame", "fume", "flee", "thee", "tame", "time"]], "expected": 0},
        ],
        "starter_code": {
            "python": "def shortest_word_ladder(begin_word: str, end_word: str, word_list: list[str]) -> int:\n    # TODO: Return length of shortest transformation sequence or 0\n    return 0\n",
            "javascript": "function shortestWordLadder(beginWord, endWord, wordList) {\n    // TODO: Return length of shortest transformation sequence or 0\n    return 0;\n}\n",
            "typescript": "function shortestWordLadder(beginWord: string, endWord: string, wordList: string[]): number {\n    // TODO: Return length of shortest transformation sequence or 0\n    return 0;\n}\n",
            "go": "func shortestWordLadder(beginWord string, endWord string, wordList []string) int {\n\t// TODO: Return length of shortest transformation sequence or 0\n\treturn 0\n}\n",
            "java": "import java.util.*;\nclass Solution {\n    public int shortestWordLadder(String beginWord, String endWord, List<String> wordList) {\n        // TODO: Return length of shortest transformation sequence or 0\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int shortestWordLadder(string beginWord, string endWord, vector<string>& wordList) {\n        // TODO: Return length of shortest transformation sequence or 0\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["BFS", "Graphs", "Hard", "FAANG"],
        "role_tags": ["swe", "backend", "senior"],
        "canonical_practice_links": _lc_link("word-ladder", "LeetCode 127. Word Ladder", "Hard"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "shortest_word_ladder", "default": "shortestWordLadder"},
            "params": [{"name": "begin_word", "type": "str"}, {"name": "end_word", "type": "str"}, {"name": "word_list", "type": "list_str"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 20. Dynamic Programming (1/3)
    {
        "problem_id": "dsa_staircase_ways",
        "title": "Distinct Staircase Step Combinations",
        "owned_prompt": (
            "You are climbing a staircase of `n` steps. Each move lets you climb either `1` or `2` steps.\n\n"
            "Return the number of distinct ways you can reach the top."
        ),
        "topic": "Dynamic Programming",
        "subtopics": ["DP", "Memoization", "Warmup"],
        "difficulty": "easy",
        "expected_time_minutes": 15,
        "constraints": ["1 <= n <= 45"],
        "examples": [
            {
                "id": "ex_1",
                "input": "n = 2",
                "output": "2",
                "explanation": "1+1 or 2.",
                "args": [2],
                "expected": 2,
            },
            {
                "id": "ex_2",
                "input": "n = 3",
                "output": "3",
                "explanation": "1+1+1, 1+2, or 2+1.",
                "args": [3],
                "expected": 3,
            },
        ],
        "solution_outline": (
            "Use bottom-up DP (`dp[i] = dp[i-1] + dp[i-2]`) compressed to two rolling variables in `O(1)` space."
        ),
        "complexity_targets": {"time": "O(N)", "space": "O(1)"},
        "edge_cases": ["n == 1", "n == 2", "Large n up to 45 without recursive exponential blowup"],
        "hidden_tests": [
            {"id": "h1", "input": "n = 1", "output": "1", "args": [1], "expected": 1},
            {"id": "h2", "input": "n = 4", "output": "5", "args": [4], "expected": 5},
            {"id": "h3", "input": "n = 5", "output": "8", "args": [5], "expected": 8},
            {"id": "h4", "input": "n = 10", "output": "89", "args": [10], "expected": 89},
            {"id": "h5", "input": "n = 40", "output": "165580141", "args": [40], "expected": 165580141},
        ],
        "starter_code": {
            "python": "def climb_stairs(n: int) -> int:\n    # TODO: Return number of distinct ways to climb n steps\n    return 0\n",
            "javascript": "function climbStairs(n) {\n    // TODO: Return number of distinct ways to climb n steps\n    return 0;\n}\n",
            "typescript": "function climbStairs(n: number): number {\n    // TODO: Return number of distinct ways to climb n steps\n    return 0;\n}\n",
            "go": "func climbStairs(n int) int {\n\t// TODO: Return number of distinct ways to climb n steps\n\treturn 0\n}\n",
            "java": "class Solution {\n    public int climbStairs(int n) {\n        // TODO: Return number of distinct ways to climb n steps\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int climbStairs(int n) {\n        // TODO: Return number of distinct ways to climb n steps\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["DP", "Warmup"],
        "role_tags": ["swe", "backend", "fullstack", "new_grad"],
        "canonical_practice_links": _lc_link("climbing-stairs", "LeetCode 70. Climbing Stairs", "Easy"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "climb_stairs", "default": "climbStairs"},
            "params": [{"name": "n", "type": "int"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 21. Dynamic Programming (2/3)
    {
        "problem_id": "dsa_min_coin_change",
        "title": "Minimum Coin Denominations Sum",
        "owned_prompt": (
            "Given integer coin denominations `coins` and a target `amount`, return the fewest number of coins "
            "needed to make up `amount` assuming an unlimited supply of each coin. Return `-1` if `amount` cannot be formed."
        ),
        "topic": "Dynamic Programming",
        "subtopics": ["DP", "BFS", "Arrays"],
        "difficulty": "medium",
        "expected_time_minutes": 25,
        "constraints": [
            "1 <= len(coins) <= 12",
            "1 <= coins[i] <= 2^31 - 1",
            "0 <= amount <= 10^4",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "coins = [1, 2, 5], amount = 11",
                "output": "3",
                "explanation": "11 = 5 + 5 + 1.",
                "args": [[1, 2, 5], 11],
                "expected": 3,
            },
            {
                "id": "ex_2",
                "input": "coins = [2], amount = 3",
                "output": "-1",
                "explanation": "Cannot form 3 using only 2s.",
                "args": [[2], 3],
                "expected": -1,
            },
        ],
        "solution_outline": (
            "Initialize `dp = [amount + 1] * (amount + 1)` with `dp[0] = 0`. For each sub-amount `a` from 1 to `amount` "
            "and each coin `c <= a`, update `dp[a] = min(dp[a], dp[a - c] + 1)`."
        ),
        "complexity_targets": {"time": "O(amount * len(coins))", "space": "O(amount)"},
        "edge_cases": [
            "amount == 0 returns 0",
            "Greedy fails on inputs like coins = [1, 3, 4], amount = 6 (optimal is 3+3 = 2, greedy gives 4+1+1 = 3)",
            "Unreachable amount returns -1",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "coins = [1], amount = 0", "output": "0", "args": [[1], 0], "expected": 0},
            {"id": "h2", "input": "coins = [1, 3, 4], amount = 6", "output": "2", "args": [[1, 3, 4], 6], "expected": 2},
            {"id": "h3", "input": "coins = [2, 5, 10, 1], amount = 27", "output": "4", "args": [[2, 5, 10, 1], 27], "expected": 4},
            {"id": "h4", "input": "coins = [186, 419, 83, 408], amount = 6249", "output": "20", "args": [[186, 419, 83, 408], 6249], "expected": 20},
            {"id": "h5", "input": "coins = [5, 10], amount = 3", "output": "-1", "args": [[5, 10], 3], "expected": -1},
        ],
        "starter_code": {
            "python": "def min_coin_change(coins: list[int], amount: int) -> int:\n    # TODO: Return minimum coins to form amount, or -1 if impossible\n    return -1\n",
            "javascript": "function minCoinChange(coins, amount) {\n    // TODO: Return minimum coins to form amount, or -1 if impossible\n    return -1;\n}\n",
            "typescript": "function minCoinChange(coins: number[], amount: number): number {\n    // TODO: Return minimum coins to form amount, or -1 if impossible\n    return -1;\n}\n",
            "go": "func minCoinChange(coins []int, amount int) int {\n\t// TODO: Return minimum coins to form amount, or -1 if impossible\n\treturn -1\n}\n",
            "java": "class Solution {\n    public int minCoinChange(int[] coins, int amount) {\n        // TODO: Return minimum coins to form amount, or -1 if impossible\n        return -1;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int minCoinChange(vector<int>& coins, int amount) {\n        // TODO: Return minimum coins to form amount, or -1 if impossible\n        return -1;\n    }\n};\n",
        },
        "company_pattern_tags": ["DP", "FAANG"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("coin-change", "LeetCode 322. Coin Change", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "min_coin_change", "default": "minCoinChange"},
            "params": [{"name": "coins", "type": "int[]"}, {"name": "amount", "type": "int"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 22. Dynamic Programming (3/3)
    {
        "problem_id": "dsa_edit_distance",
        "title": "Minimum String Edit Distance",
        "owned_prompt": (
            "Given two strings `word1` and `word2`, return the minimum number of single-character edits "
            "(insert, delete, or replace) required to transform `word1` into `word2`."
        ),
        "topic": "Dynamic Programming",
        "subtopics": ["DP", "Strings"],
        "difficulty": "hard",
        "expected_time_minutes": 30,
        "constraints": [
            "0 <= len(word1), len(word2) <= 500",
            "word1 and word2 consist of lowercase English letters.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 'word1 = "horse", word2 = "ros"',
                "output": "3",
                "explanation": "horse -> rorse -> rose -> ros.",
                "args": ["horse", "ros"],
                "expected": 3,
            },
            {
                "id": "ex_2",
                "input": 'word1 = "intention", word2 = "execution"',
                "output": "5",
                "explanation": "5 single-character edits transform intention into execution.",
                "args": ["intention", "execution"],
                "expected": 5,
            },
        ],
        "solution_outline": (
            "Use 2D DP where `dp[i][j]` is the edit distance between `word1[:i]` and `word2[:j]`. "
            "If `word1[i-1] == word2[j-1]`, `dp[i][j] = dp[i-1][j-1]`; else `1 + min(dp[i-1][j], dp[i][j-1], dp[i-1][j-1])`."
        ),
        "complexity_targets": {"time": "O(M * N)", "space": "O(min(M, N))"},
        "edge_cases": [
            "One or both strings empty",
            "Identical strings return 0",
            "Strings of completely disjoint characters",
        ],
        "hidden_tests": [
            {"id": "h1", "input": 'word1 = "", word2 = ""', "output": "0", "args": ["", ""], "expected": 0},
            {"id": "h2", "input": 'word1 = "", word2 = "abc"', "output": "3", "args": ["", "abc"], "expected": 3},
            {"id": "h3", "input": 'word1 = "same", word2 = "same"', "output": "0", "args": ["same", "same"], "expected": 0},
            {"id": "h4", "input": 'word1 = "kitten", word2 = "sitting"', "output": "3", "args": ["kitten", "sitting"], "expected": 3},
            {"id": "h5", "input": 'word1 = "plasma", word2 = "altruism"', "output": "6", "args": ["plasma", "altruism"], "expected": 6},
        ],
        "starter_code": {
            "python": "def min_edit_distance(word1: str, word2: str) -> int:\n    # TODO: Return Levenshtein edit distance between word1 and word2\n    return 0\n",
            "javascript": "function minEditDistance(word1, word2) {\n    // TODO: Return Levenshtein edit distance between word1 and word2\n    return 0;\n}\n",
            "typescript": "function minEditDistance(word1: string, word2: string): number {\n    // TODO: Return Levenshtein edit distance between word1 and word2\n    return 0;\n}\n",
            "go": "func minEditDistance(word1 string, word2 string) int {\n\t// TODO: Return Levenshtein edit distance between word1 and word2\n\treturn 0\n}\n",
            "java": "class Solution {\n    public int minEditDistance(String word1, String word2) {\n        // TODO: Return Levenshtein edit distance between word1 and word2\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int minEditDistance(string word1, string word2) {\n        // TODO: Return Levenshtein edit distance between word1 and word2\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["DP", "Strings", "Hard"],
        "role_tags": ["swe", "backend", "ml", "senior"],
        "canonical_practice_links": _lc_link("edit-distance", "LeetCode 72. Edit Distance", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "min_edit_distance", "default": "minEditDistance"},
            "params": [{"name": "word1", "type": "str"}, {"name": "word2", "type": "str"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 23. Intervals (1/2)
    {
        "problem_id": "dsa_merge_intervals",
        "title": "Merge Overlapping Time Intervals",
        "owned_prompt": (
            "Given an array of intervals where `intervals[i] = [start_i, end_i]`, merge all overlapping "
            "intervals and return the sorted array of non-overlapping intervals covering the same ranges."
        ),
        "topic": "Intervals",
        "subtopics": ["Intervals", "Sorting", "Greedy"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "1 <= len(intervals) <= 10^4",
            "0 <= start_i <= end_i <= 10^4",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "intervals = [[1,3],[2,6],[8,10],[15,18]]",
                "output": "[[1,6],[8,10],[15,18]]",
                "explanation": "[1,3] and [2,6] overlap and merge into [1,6].",
                "args": [[[1, 3], [2, 6], [8, 10], [15, 18]]],
                "expected": [[1, 6], [8, 10], [15, 18]],
            },
            {
                "id": "ex_2",
                "input": "intervals = [[1,4],[4,5]]",
                "output": "[[1,5]]",
                "explanation": "Touching endpoints [1,4] and [4,5] are considered overlapping.",
                "args": [[[1, 4], [4, 5]]],
                "expected": [[1, 5]],
            },
        ],
        "solution_outline": (
            "Sort intervals by `start` ascending. Iterate and merge into the last output interval whenever "
            "`curr[0] <= merged[-1][1]` by updating `merged[-1][1] = max(merged[-1][1], curr[1])`."
        ),
        "complexity_targets": {"time": "O(N log N)", "space": "O(N)"},
        "edge_cases": [
            "Unsorted input order",
            "Interval completely nested inside an earlier wider interval (`[[1,10],[2,3]]`)",
            "Touching boundaries (`[1,4],[4,5]`)",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "intervals = [[1,4],[0,4]]", "output": "[[0,4]]", "args": [[[1, 4], [0, 4]]], "expected": [[0, 4]]},
            {"id": "h2", "input": "intervals = [[1,4],[2,3]]", "output": "[[1,4]]", "args": [[[1, 4], [2, 3]]], "expected": [[1, 4]]},
            {"id": "h3", "input": "intervals = [[5,7]]", "output": "[[5,7]]", "args": [[[5, 7]]], "expected": [[5, 7]]},
            {"id": "h4", "input": "intervals = [[6,8],[1,9],[2,4],[4,7]]", "output": "[[1,9]]", "args": [[[6, 8], [1, 9], [2, 4], [4, 7]]], "expected": [[1, 9]]},
            {"id": "h5", "input": "intervals = [[2,3],[4,5],[6,7],[8,9],[1,10]]", "output": "[[1,10]]", "args": [[[2, 3], [4, 5], [6, 7], [8, 9], [1, 10]]], "expected": [[1, 10]]},
        ],
        "starter_code": {
            "python": "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:\n    # TODO: Merge all overlapping intervals\n    return []\n",
            "javascript": "function mergeIntervals(intervals) {\n    // TODO: Merge all overlapping intervals\n    return [];\n}\n",
            "typescript": "function mergeIntervals(intervals: number[][]): number[][] {\n    // TODO: Merge all overlapping intervals\n    return [];\n}\n",
            "go": "func mergeIntervals(intervals [][]int) [][]int {\n\t// TODO: Merge all overlapping intervals\n\treturn [][]int{}\n}\n",
            "java": "class Solution {\n    public int[][] mergeIntervals(int[][] intervals) {\n        // TODO: Merge all overlapping intervals\n        return new int[][]{};\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<vector<int>> mergeIntervals(vector<vector<int>>& intervals) {\n        // TODO: Merge all overlapping intervals\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["Intervals", "Sorting", "FAANG"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("merge-intervals", "LeetCode 56. Merge Intervals", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "merge_intervals", "default": "mergeIntervals"},
            "params": [{"name": "intervals", "type": "int[][]"}],
            "returns": "int[][]",
            "compare": "exact",
        },
    },
    # 24. Intervals (2/2)
    {
        "problem_id": "dsa_min_interval_removals",
        "title": "Minimum Overlapping Interval Removals",
        "owned_prompt": (
            "Given an array of intervals `intervals` where `intervals[i] = [start_i, end_i]`, return the "
            "minimum number of intervals you must remove so that the remaining intervals are non-overlapping.\n\n"
            "Note: intervals touching only at an endpoint (such as `[1, 2]` and `[2, 3]`) are non-overlapping."
        ),
        "topic": "Intervals",
        "subtopics": ["Intervals", "Greedy", "Sorting"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "1 <= len(intervals) <= 10^5",
            "-5 * 10^4 <= start_i < end_i <= 5 * 10^4",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "intervals = [[1,2],[2,3],[3,4],[1,3]]",
                "output": "1",
                "explanation": "Removing [1,3] leaves three non-overlapping intervals.",
                "args": [[[1, 2], [2, 3], [3, 4], [1, 3]]],
                "expected": 1,
            },
            {
                "id": "ex_2",
                "input": "intervals = [[1,2],[1,2],[1,2]]",
                "output": "2",
                "explanation": "Two duplicates must be removed.",
                "args": [[[1, 2], [1, 2], [1, 2]]],
                "expected": 2,
            },
        ],
        "solution_outline": (
            "Sort intervals by `end` ascending (activity selection greedy). Keep the first interval's `end` as `prev_end`; "
            "whenever a subsequent interval has `start < prev_end`, increment `removals`, otherwise update `prev_end = end`."
        ),
        "complexity_targets": {"time": "O(N log N)", "space": "O(1) auxiliary"},
        "edge_cases": [
            "Touching endpoints do NOT require removal",
            "Negative interval endpoints",
            "Identical intervals",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "intervals = [[1,2],[2,3]]", "output": "0", "args": [[[1, 2], [2, 3]]], "expected": 0},
            {"id": "h2", "input": "intervals = [[1,100],[11,22],[1,11],[2,12]]", "output": "2", "args": [[[1, 100], [11, 22], [1, 11], [2, 12]]], "expected": 2},
            {"id": "h3", "input": "intervals = [[-52,31],[-73,-26],[82,97],[-65,-11],[-62,-49],[95,99],[58,95],[-31,49],[66,98],[-63,2],[30,47],[-40,-26]]", "output": "7", "args": [[[-52, 31], [-73, -26], [82, 97], [-65, -11], [-62, -49], [95, 99], [58, 95], [-31, 49], [66, 98], [-63, 2], [30, 47], [-40, -26]]], "expected": 7},
            {"id": "h4", "input": "intervals = [[0,1]]", "output": "0", "args": [[[0, 1]]], "expected": 0},
            {"id": "h5", "input": "intervals = [[1,5],[2,3],[3,4],[4,5]]", "output": "1", "args": [[[1, 5], [2, 3], [3, 4], [4, 5]]], "expected": 1},
        ],
        "starter_code": {
            "python": "def erase_overlap_intervals(intervals: list[list[int]]) -> int:\n    # TODO: Return minimum removals to eliminate overlaps\n    return 0\n",
            "javascript": "function eraseOverlapIntervals(intervals) {\n    // TODO: Return minimum removals to eliminate overlaps\n    return 0;\n}\n",
            "typescript": "function eraseOverlapIntervals(intervals: number[][]): number {\n    // TODO: Return minimum removals to eliminate overlaps\n    return 0;\n}\n",
            "go": "func eraseOverlapIntervals(intervals [][]int) int {\n\t// TODO: Return minimum removals to eliminate overlaps\n\treturn 0\n}\n",
            "java": "class Solution {\n    public int eraseOverlapIntervals(int[][] intervals) {\n        // TODO: Return minimum removals to eliminate overlaps\n        return 0;\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    int eraseOverlapIntervals(vector<vector<int>>& intervals) {\n        // TODO: Return minimum removals to eliminate overlaps\n        return 0;\n    }\n};\n",
        },
        "company_pattern_tags": ["Intervals", "Greedy", "Scheduling"],
        "role_tags": ["swe", "backend", "fullstack"],
        "canonical_practice_links": _lc_link("non-overlapping-intervals", "LeetCode 435. Non-overlapping Intervals", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "erase_overlap_intervals", "default": "eraseOverlapIntervals"},
            "params": [{"name": "intervals", "type": "int[][]"}],
            "returns": "int",
            "compare": "exact",
        },
    },
    # 25. Heaps/Priority Queue (1/2)
    {
        "problem_id": "dsa_top_k_frequent",
        "title": "Top K Frequent Elements",
        "owned_prompt": (
            "Given an integer array `nums` and an integer `k`, return the `k` most frequent elements in any order.\n\n"
            "You may assume the answer is unique for the given `k`."
        ),
        "topic": "Heaps/Priority Queue",
        "subtopics": ["Heap", "Hash Map", "Sorting"],
        "difficulty": "medium",
        "expected_time_minutes": 20,
        "constraints": [
            "1 <= len(nums) <= 10^5",
            "-10^4 <= nums[i] <= 10^4",
            "1 <= k <= number of unique elements",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": "nums = [1, 1, 1, 2, 2, 3], k = 2",
                "output": "[1, 2]",
                "explanation": "1 appears 3 times and 2 appears 2 times.",
                "args": [[1, 1, 1, 2, 2, 3], 2],
                "expected": [1, 2],
            },
            {
                "id": "ex_2",
                "input": "nums = [1], k = 1",
                "output": "[1]",
                "explanation": "Only one element.",
                "args": [[1], 1],
                "expected": [1],
            },
        ],
        "solution_outline": (
            "Build a frequency map, then either maintain a size-k min-heap (`O(N log k)`) or bucket elements by "
            "frequency from `N` down to `1` (`O(N)`)."
        ),
        "complexity_targets": {"time": "O(N log k) or O(N)", "space": "O(N)"},
        "edge_cases": [
            "Negative integers",
            "k equals number of distinct elements",
            "Single distinct element repeated",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "nums = [-1, -1], k = 1", "output": "[-1]", "args": [[-1, -1], 1], "expected": [-1]},
            {"id": "h2", "input": "nums = [4, 1, -1, 2, -1, 2, 3], k = 2", "output": "[-1, 2]", "args": [[4, 1, -1, 2, -1, 2, 3], 2], "expected": [-1, 2]},
            {"id": "h3", "input": "nums = [5, 3, 1, 1, 1, 3, 73, 1], k = 2", "output": "[1, 3]", "args": [[5, 3, 1, 1, 1, 3, 73, 1], 2], "expected": [1, 3]},
            {"id": "h4", "input": "nums = [10, 20, 30], k = 3", "output": "[10, 20, 30]", "args": [[10, 20, 30], 3], "expected": [10, 20, 30]},
            {"id": "h5", "input": "nums = [7, 7, 8, 8, 8, 9, 9, 9, 9], k = 1", "output": "[9]", "args": [[7, 7, 8, 8, 8, 9, 9, 9, 9], 1], "expected": [9]},
        ],
        "starter_code": {
            "python": "def top_k_frequent(nums: list[int], k: int) -> list[int]:\n    # TODO: Return the k most frequent integers\n    return []\n",
            "javascript": "function topKFrequent(nums, k) {\n    // TODO: Return the k most frequent integers\n    return [];\n}\n",
            "typescript": "function topKFrequent(nums: number[], k: number): number[] {\n    // TODO: Return the k most frequent integers\n    return [];\n}\n",
            "go": "func topKFrequent(nums []int, k int) []int {\n\t// TODO: Return the k most frequent integers\n\treturn []int{}\n}\n",
            "java": "class Solution {\n    public int[] topKFrequent(int[] nums, int k) {\n        // TODO: Return the k most frequent integers\n        return new int[]{};\n    }\n}\n",
            "cpp": "class Solution {\npublic:\n    vector<int> topKFrequent(vector<int>& nums, int k) {\n        // TODO: Return the k most frequent integers\n        return {};\n    }\n};\n",
        },
        "company_pattern_tags": ["Heap", "Hash Map", "FAANG"],
        "role_tags": ["swe", "backend", "ml", "data"],
        "canonical_practice_links": _lc_link("top-k-frequent-elements", "LeetCode 347. Top K Frequent Elements", "Medium"),
        "harness_spec": {
            "mode": "function",
            "entrypoint": {"python": "top_k_frequent", "default": "topKFrequent"},
            "params": [{"name": "nums", "type": "int[]"}, {"name": "k", "type": "int"}],
            "returns": "int[]",
            "compare": "unordered_list",
        },
    },
    # 26. Heaps/Priority Queue (2/2)
    {
        "problem_id": "dsa_running_stream_median",
        "title": "Running Data Stream Median",
        "owned_prompt": (
            "Design a `MedianFinder` class that maintains a dynamic stream of integers:\n"
            "- `add_num(num)` / `addNum(num)`: inserts integer `num` into the stream.\n"
            "- `find_median()` / `findMedian()`: returns the median of all inserted integers as a floating-point number."
        ),
        "topic": "Heaps/Priority Queue",
        "subtopics": ["Heap", "Design", "Streaming"],
        "difficulty": "hard",
        "expected_time_minutes": 35,
        "constraints": [
            "-10^5 <= num <= 10^5",
            "At least one element is present before calling find_median.",
            "At most 5 * 10^4 calls total.",
        ],
        "examples": [
            {
                "id": "ex_1",
                "input": 'ops = ["MedianFinder","addNum","addNum","findMedian","addNum","findMedian"], args = [[],[1],[2],[],[3],[]]',
                "output": "[null, null, null, 1.5, null, 2.0]",
                "explanation": "After [1, 2] median is 1.5; after [1, 2, 3] median is 2.0.",
                "args": [["MedianFinder", "addNum", "addNum", "findMedian", "addNum", "findMedian"], [[], [1], [2], [], [3], []]],
                "expected": [None, None, None, 1.5, None, 2.0],
            },
            {
                "id": "ex_2",
                "input": 'ops = ["MedianFinder","addNum","findMedian","addNum","findMedian"], args = [[],[-1],[],[-2],[]]',
                "output": "[null, null, -1.0, null, -1.5]",
                "explanation": "Handles negative integers cleanly.",
                "args": [["MedianFinder", "addNum", "findMedian", "addNum", "findMedian"], [[], [-1], [], [-2], []]],
                "expected": [None, None, -1.0, None, -1.5],
            },
        ],
        "solution_outline": (
            "Maintain a max-heap `low` for the smaller half and a min-heap `high` for the larger half, "
            "keeping `len(low) >= len(high)` and `len(low) - len(high) <= 1`. "
            "Median is `low[0]` if odd count, else `(low[0] + high[0]) / 2.0`."
        ),
        "complexity_targets": {"time": "O(log N) add, O(1) find", "space": "O(N)"},
        "edge_cases": [
            "Negative values",
            "Duplicate values",
            "Single-element stream",
        ],
        "hidden_tests": [
            {"id": "h1", "input": "stream [5]", "output": "[null,null,5.0]", "args": [["MedianFinder", "addNum", "findMedian"], [[], [5], []]], "expected": [None, None, 5.0]},
            {"id": "h2", "input": "stream [6,10,2,6]", "output": "[null,null,6.0,null,8.0,null,6.0,null,6.0]", "args": [["MedianFinder", "addNum", "findMedian", "addNum", "findMedian", "addNum", "findMedian", "addNum", "findMedian"], [[], [6], [], [10], [], [2], [], [6], []]], "expected": [None, None, 6.0, None, 8.0, None, 6.0, None, 6.0]},
            {"id": "h3", "input": "descending [-1,-2,-3,-4,-5]", "output": "[null,null,-1.0,null,-1.5,null,-2.0,null,-2.5,null,-3.0]", "args": [["MedianFinder", "addNum", "findMedian", "addNum", "findMedian", "addNum", "findMedian", "addNum", "findMedian", "addNum", "findMedian"], [[], [-1], [], [-2], [], [-3], [], [-4], [], [-5], []]], "expected": [None, None, -1.0, None, -1.5, None, -2.0, None, -2.5, None, -3.0]},
            {"id": "h4", "input": "duplicates [0,0,0,0]", "output": "[null,null,null,0.0,null,null,0.0]", "args": [["MedianFinder", "addNum", "addNum", "findMedian", "addNum", "addNum", "findMedian"], [[], [0], [0], [], [0], [0], []]], "expected": [None, None, None, 0.0, None, None, 0.0]},
            {"id": "h5", "input": "mixed [12,4,5,3,8,7]", "output": "[null,null,null,null,null,null,null,6.0]", "args": [["MedianFinder", "addNum", "addNum", "addNum", "addNum", "addNum", "addNum", "findMedian"], [[], [12], [4], [5], [3], [8], [7], []]], "expected": [None, None, None, None, None, None, None, 6.0]},
        ],
        "starter_code": {
            "python": "class MedianFinder:\n    def __init__(self):\n        # TODO: Initialize two heaps\n        pass\n\n    def add_num(self, num: int) -> None:\n        pass\n\n    def find_median(self) -> float:\n        return 0.0\n",
            "javascript": "class MedianFinder {\n    constructor() {\n        // TODO: Initialize two heaps\n    }\n    addNum(num) {\n    }\n    findMedian() {\n        return 0.0;\n    }\n}\n",
            "typescript": "class MedianFinder {\n    constructor() {\n        // TODO: Initialize two heaps\n    }\n    addNum(num: number): void {\n    }\n    findMedian(): number {\n        return 0.0;\n    }\n}\n",
            "go": "type MedianFinder struct {\n\t// TODO\n}\n\nfunc Constructor() MedianFinder {\n\treturn MedianFinder{}\n}\n\nfunc (m *MedianFinder) AddNum(num int) {\n}\n\nfunc (m *MedianFinder) FindMedian() float64 {\n\treturn 0.0\n}\n",
            "java": "class MedianFinder {\n    public MedianFinder() {\n        // TODO\n    }\n    public void addNum(int num) {\n    }\n    public double findMedian() {\n        return 0.0;\n    }\n}\n",
            "cpp": "class MedianFinder {\npublic:\n    MedianFinder() {\n        // TODO\n    }\n    void addNum(int num) {\n    }\n    double findMedian() {\n        return 0.0;\n    }\n};\n",
        },
        "company_pattern_tags": ["Heap", "Design", "Streaming", "Hard", "FAANG"],
        "role_tags": ["swe", "backend", "data", "senior"],
        "canonical_practice_links": _lc_link("find-median-from-data-stream", "LeetCode 295. Find Median from Data Stream", "Hard"),
        "harness_spec": {
            "mode": "class_ops",
            "class_name": "MedianFinder",
            "ctor_params": [],
            "methods": {
                "addNum": {"params": ["int"], "returns": "void", "py": "add_num", "default": "addNum", "go": "AddNum"},
                "findMedian": {"params": [], "returns": "float", "py": "find_median", "default": "findMedian", "go": "FindMedian"},
            },
            "compare": "float_tol",
        },
    },
]

# Precompute deterministic embeddings on module load
for _prob in DSA_CATALOG_PROBLEMS:
    _prob["embedding"] = compute_problem_embedding(_prob)

_CATALOG_BY_ID: Dict[str, Dict[str, Any]] = {
    p["problem_id"]: p for p in DSA_CATALOG_PROBLEMS
}


# ── Catalog Lookup, Seeding & Recommendation Functions ───────────────────────

def get_catalog_definition(problem_id: str) -> Optional[Dict[str, Any]]:
    """Return an isolated deep copy of the in-memory problem definition, if present."""
    prob = _CATALOG_BY_ID.get(problem_id)
    return copy.deepcopy(prob) if prob else None


def get_harness_spec(problem_id: str) -> Optional[Dict[str, Any]]:
    """Return the runner harness specification for a catalog problem."""
    prob = _CATALOG_BY_ID.get(problem_id)
    if not prob:
        return None
    return copy.deepcopy(prob.get("harness_spec"))


def _extract_lc_title(label: str, fallback: str = "") -> str:
    cleaned = re.sub(r"\s*\(Post-evaluation practice only\)\s*$", "", label or "", flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"^LeetCode\s+\d+\.\s*", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned or fallback


def _ensure_practice_links_metadata(problem: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure canonical_practice_links and source_links include parsed problem_number and slug."""
    links = problem.get("canonical_practice_links")
    if not links and problem.get("problem_id") in _CATALOG_BY_ID:
        links = copy.deepcopy(_CATALOG_BY_ID[problem["problem_id"]].get("canonical_practice_links", []))
        problem["canonical_practice_links"] = links
    for link_list_key in ("canonical_practice_links", "source_links"):
        link_list = problem.get(link_list_key)
        if isinstance(link_list, list):
            for lnk in link_list:
                if not isinstance(lnk, dict):
                    continue
                if lnk.get("problem_number") is None:
                    lnk["problem_number"] = _extract_lc_number(lnk.get("attribution_label", ""))
                if not lnk.get("slug") and lnk.get("canonical_url"):
                    lnk["slug"] = _extract_lc_slug(lnk["canonical_url"])
    return problem


def get_catalog_leetcode_entries() -> List[Dict[str, Any]]:
    """Return canonical LeetCode-only problem metadata for all 26 curated catalog problems."""
    entries: List[Dict[str, Any]] = []
    for prob in DSA_CATALOG_PROBLEMS:
        links = prob.get("canonical_practice_links") or []
        if not links:
            continue
        lnk = links[0]
        slug = lnk.get("slug") or _extract_lc_slug(lnk.get("canonical_url", ""))
        if not slug:
            continue
        num = lnk.get("problem_number") or _extract_lc_number(lnk.get("attribution_label", ""))
        lc_title = _extract_lc_title(lnk.get("attribution_label", ""), fallback=prob.get("title", slug))
        diff = str(lnk.get("difficulty") or prob.get("difficulty", "medium")).strip().capitalize()
        if diff not in ("Easy", "Medium", "Hard"):
            diff = "Medium"
        entries.append(
            {
                "problem_id": prob["problem_id"],
                "problem_number": num,
                "title": lc_title,
                "catalog_title": prob.get("title", lc_title),
                "slug": slug,
                "url": f"https://leetcode.com/problems/{slug}/",
                "difficulty": diff,
                "topic": prob.get("topic", "Algorithms & Data Structures"),
                "subtopics": list(prob.get("subtopics") or []),
                "company_pattern_tags": list(prob.get("company_pattern_tags") or []),
                "role_tags": list(prob.get("role_tags") or []),
                "source_basis": "catalog",
                "verified_via": "catalog",
            }
        )
    return entries


def _strip_hidden_and_internal(problem: Dict[str, Any], include_hidden_tests: bool = False) -> Dict[str, Any]:
    out = copy.deepcopy(problem)
    if not include_hidden_tests:
        out["hidden_tests"] = []
    return _ensure_practice_links_metadata(out)


def seed_dsa_catalog(conn: Optional[sqlite3.Connection] = None) -> Dict[str, int]:
    """
    Idempotently initialize interview tables and upsert all 26 curated DSA
    problems plus their post-evaluation-only canonical practice links into SQLite.
    """
    interview_db.init_interview_tables(conn)
    problems_seeded = 0
    links_seeded = 0

    for prob in DSA_CATALOG_PROBLEMS:
        payload = {
            "problem_id": prob["problem_id"],
            "owned_prompt": prob["owned_prompt"],
            "title": prob["title"],
            "topic": prob["topic"],
            "subtopics": prob["subtopics"],
            "difficulty": prob["difficulty"],
            "expected_time_minutes": prob["expected_time_minutes"],
            "constraints": prob["constraints"],
            "examples": prob["examples"],
            "solution_outline": prob["solution_outline"],
            "complexity_targets": prob["complexity_targets"],
            "edge_cases": prob["edge_cases"],
            "hidden_tests": prob["hidden_tests"],
            "starter_code": prob["starter_code"],
            "embedding": prob["embedding"],
            "company_pattern_tags": prob["company_pattern_tags"],
            "role_tags": prob["role_tags"],
            "is_verified": True,
        }
        interview_db.upsert_catalog_problem(payload, conn=conn)
        problems_seeded += 1

        for idx, link in enumerate(prob.get("canonical_practice_links", [])):
            interview_db.upsert_question_source_link(
                {
                    "id": f"lnk_{prob['problem_id']}_{idx}",
                    "problem_id": prob["problem_id"],
                    "destination_name": link.get("destination_name", "LeetCode"),
                    "canonical_url": link["canonical_url"],
                    "difficulty": link.get("difficulty", prob["difficulty"].capitalize()),
                    "attribution_label": link.get("attribution_label", "Post-evaluation practice only"),
                    "curator_approved": bool(link.get("curator_approved", True)),
                },
                conn=conn,
            )
            links_seeded += 1

    return {"problems_seeded": problems_seeded, "links_seeded": links_seeded}


def _normalize_difficulty_selector(diff: str) -> str:
    d = diff.strip().lower()
    if d == "realistic":
        return "medium"
    if d == "stretch":
        return "hard"
    return d


_ROLE_TOPIC_HINTS: Dict[str, List[str]] = {
    "backend": ["Linked List/Design", "Heaps/Priority Queue", "Graphs", "Intervals", "Arrays & Hashing"],
    "systems": ["Linked List/Design", "Graphs", "Heaps/Priority Queue", "Binary Search"],
    "distributed": ["Linked List/Design", "Graphs", "Heaps/Priority Queue", "Intervals"],
    "infra": ["Graphs", "Intervals", "Linked List/Design", "Heaps/Priority Queue"],
    "platform": ["Linked List/Design", "Intervals", "Graphs", "Arrays & Hashing"],
    "frontend": ["Trees", "Stack", "Sliding Window", "Two Pointers", "Arrays & Hashing"],
    "ui": ["Trees", "Stack", "Sliding Window", "Arrays & Hashing"],
    "fullstack": ["Arrays & Hashing", "Trees", "Graphs", "Linked List/Design"],
    "ml": ["Dynamic Programming", "Graphs", "Heaps/Priority Queue", "Binary Search"],
    "ai": ["Dynamic Programming", "Graphs", "Trees", "Binary Search"],
    "data": ["Heaps/Priority Queue", "Arrays & Hashing", "Graphs", "Intervals"],
}


def get_problem_for_interview(
    problem_id_or_difficulty_or_tags: Optional[Union[str, Sequence[str], Dict[str, Any]]] = None,
    *,
    difficulty: Optional[str] = None,
    topic: Optional[str] = None,
    role_title: Optional[str] = None,
    competencies: Optional[Sequence[str]] = None,
    role_tags: Optional[Sequence[str]] = None,
    company_pattern_tags: Optional[Sequence[str]] = None,
    exclude_ids: Optional[Iterable[str]] = None,
    include_hidden_tests: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """
    Select a curated HireMe DSA problem for an interview session.

    Accepts a `problem_id`, a difficulty string (`easy`/`medium`/`hard`/
    `realistic`/`stretch`), a topic string, a list of tag strings, or a filter dict.
    Supports filtering/ranking by `role_title`, `competencies`, `role_tags`,
    `company_pattern_tags`, and `exclude_ids`.
    Prefers seeded SQLite catalog entries and falls back to the in-memory catalog.
    """
    excluded = {str(x).strip() for x in (exclude_ids or []) if str(x).strip()}
    target_diff = _normalize_difficulty_selector(difficulty) if difficulty else None
    target_topic = topic.strip().lower() if topic else None
    effective_role_title = role_title
    tags_set: set[str] = set()
    if role_tags:
        tags_set.update(t.strip().lower() for t in role_tags if str(t).strip())
    if company_pattern_tags:
        tags_set.update(t.strip().lower() for t in company_pattern_tags if str(t).strip())
    if competencies:
        for comp in competencies:
            c_str = str(comp).strip().lower()
            if c_str:
                tags_set.add(c_str)
                cleaned = re.sub(r"[_/]+", " ", c_str)
                tags_set.add(cleaned)
                for tok in re.split(r"[\s,&_-]+", c_str):
                    if len(tok) >= 2:
                        tags_set.add(tok)

    selector = problem_id_or_difficulty_or_tags
    if isinstance(selector, dict):
        if selector.get("exclude_ids"):
            excluded.update(str(x).strip() for x in (selector.get("exclude_ids") or []) if str(x).strip())
        if selector.get("role_title") and not effective_role_title:
            effective_role_title = str(selector["role_title"])
        if selector.get("competencies"):
            for comp in selector.get("competencies") or []:
                c_str = str(comp).strip().lower()
                if c_str:
                    tags_set.add(c_str)
                    tags_set.add(re.sub(r"[_/]+", " ", c_str))
        if selector.get("problem_id"):
            selector = selector["problem_id"]
        else:
            if selector.get("difficulty") and not target_diff:
                target_diff = _normalize_difficulty_selector(str(selector["difficulty"]))
            if selector.get("topic") and not target_topic:
                target_topic = str(selector["topic"]).strip().lower()
            for key in ("tags", "role_tags", "company_pattern_tags"):
                for item in selector.get(key, []) or []:
                    tags_set.add(str(item).strip().lower())
            selector = None

    role_boost_topics: set[str] = set()
    if effective_role_title:
        r_tokens = [tok for tok in re.split(r"[^a-z0-9]+", effective_role_title.lower()) if tok]
        for tok in r_tokens:
            if tok in ("junior", "entry", "intern", "grad") and not target_diff:
                target_diff = "easy"
            elif tok in ("senior", "staff", "principal", "lead"):
                tags_set.add(tok)
            if tok in ("backend", "frontend", "fullstack", "systems", "ml", "ai", "data"):
                tags_set.add(tok)
            for hinted_topic in _ROLE_TOPIC_HINTS.get(tok, []):
                role_boost_topics.add(hinted_topic.lower())

    if isinstance(selector, str):
        s_clean = selector.strip()
        s_lower = s_clean.lower()
        # 1. Exact problem_id match (DB first, then in-memory), respecting exclude_ids
        if s_clean in _CATALOG_BY_ID:
            if s_clean not in excluded:
                db_prob = None
                try:
                    db_prob = interview_db.get_catalog_problem(
                        s_clean, include_hidden_tests=include_hidden_tests, conn=conn
                    )
                except Exception:
                    db_prob = None
                if db_prob:
                    return _ensure_practice_links_metadata(db_prob)
                return _strip_hidden_and_internal(_CATALOG_BY_ID[s_clean], include_hidden_tests=include_hidden_tests)
            else:
                # If requested ID is excluded, fall back to selecting a similar problem
                base = _CATALOG_BY_ID[s_clean]
                if not target_topic:
                    target_topic = base["topic"].lower()
                if not target_diff:
                    target_diff = base["difficulty"].lower()
        else:
            # 2. Difficulty keyword
            if s_lower in ("easy", "medium", "hard", "realistic", "stretch"):
                target_diff = _normalize_difficulty_selector(s_lower)
            else:
                # 3. Topic or tag match
                known_topics = {p["topic"].lower() for p in DSA_CATALOG_PROBLEMS}
                if s_lower in known_topics:
                    target_topic = s_lower
                else:
                    tags_set.add(s_lower)
    elif isinstance(selector, (list, tuple, set)):
        for item in selector:
            tags_set.add(str(item).strip().lower())

    candidates = [p for p in DSA_CATALOG_PROBLEMS if p["problem_id"] not in excluded]
    if not candidates:
        candidates = list(DSA_CATALOG_PROBLEMS)

    def _score_candidate(prob: Dict[str, Any]) -> Tuple[float, int, str]:
        score = 0.0
        if target_diff:
            p_diff = prob["difficulty"].lower()
            if p_diff == target_diff:
                score += 4.0
            elif abs(_DIFFICULTY_ORDER.get(p_diff, 1) - _DIFFICULTY_ORDER.get(target_diff, 1)) == 1:
                score += 1.0
        if target_topic and prob["topic"].lower() == target_topic:
            score += 5.0
        if role_boost_topics and prob["topic"].lower() in role_boost_topics:
            score += 1.5
        if tags_set:
            prob_tokens = {
                prob["topic"].lower(),
                *(s.lower() for s in prob.get("subtopics", [])),
                *(t.lower() for t in prob.get("company_pattern_tags", [])),
                *(r.lower() for r in prob.get("role_tags", [])),
            }
            overlap = len(tags_set & prob_tokens)
            score += overlap * 2.5
            # Partial substring match for flexible tag / competency queries
            blob = " ".join(prob_tokens)
            score += sum(0.8 for t in tags_set if t not in prob_tokens and t in blob)
        # Prefer medium difficulty slightly as default realistic pick when no difficulty given
        tie_diff = 0 if prob["difficulty"] == "medium" else 1
        return (-score, tie_diff, prob["problem_id"])

    best = min(candidates, key=_score_candidate)
    return _strip_hidden_and_internal(best, include_hidden_tests=include_hidden_tests)


def recommend_similar_problems(
    problem_id: str,
    completed_ids: Optional[Iterable[str]] = None,
    weak_topics: Optional[Iterable[str]] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Recommend 4 next practice problems using deterministic topic/embedding cosine
    similarity + weak-topic reranking fallback:
      - 1 easier problem (same pattern preferred)
      - 2 same-level problems
      - 1 stretch (harder) problem

    Excludes `problem_id` and any IDs in `completed_ids`.
    """
    source = _CATALOG_BY_ID.get(problem_id)
    if source is None:
        # Try DB lookup as fallback if a custom problem exists in DB
        try:
            source = interview_db.get_catalog_problem(problem_id, include_hidden_tests=False, conn=conn)
        except Exception:
            source = None
    if source is None:
        source = DSA_CATALOG_PROBLEMS[0]

    excluded = {problem_id}
    if completed_ids:
        excluded.update(completed_ids)

    weak_set = {w.strip().lower() for w in (weak_topics or []) if str(w).strip()}
    source_emb = source.get("embedding") or compute_problem_embedding(source)
    source_topic = str(source.get("topic", ""))
    source_subtopics = {s.lower() for s in source.get("subtopics", [])}
    source_company_tags = {c.lower() for c in source.get("company_pattern_tags", [])}
    source_diff_rank = _DIFFICULTY_ORDER.get(str(source.get("difficulty", "medium")).lower(), 1)
    related_topics = set(_RELATED_TOPICS.get(source_topic, []))

    pool = [p for p in DSA_CATALOG_PROBLEMS if p["problem_id"] not in excluded]

    scored_pool: List[Tuple[float, Dict[str, Any]]] = []
    for cand in pool:
        cand_emb = cand.get("embedding") or compute_problem_embedding(cand)
        sim = _cosine_similarity(source_emb, cand_emb)

        bonus = 0.0
        if cand["topic"] == source_topic:
            bonus += 0.40
        elif cand["topic"] in related_topics:
            bonus += 0.15

        cand_sub = {s.lower() for s in cand.get("subtopics", [])}
        bonus += 0.12 * len(source_subtopics & cand_sub)

        cand_tags = {c.lower() for c in cand.get("company_pattern_tags", [])}
        bonus += 0.04 * len(source_company_tags & cand_tags)

        if weak_set:
            cand_weak_tokens = {cand["topic"].lower(), *cand_sub}
            if weak_set & cand_weak_tokens:
                bonus += 0.20

        total_score = round(sim + bonus, 6)
        scored_pool.append((total_score, cand))

    # Sort deterministically by descending total_score, then problem_id
    scored_pool.sort(key=lambda item: (-item[0], item[1]["problem_id"]))

    picked_ids: set[str] = set()

    def _pick_first(predicate, fallback_sort_key=None) -> Optional[Tuple[float, Dict[str, Any]]]:
        matches = [(s, p) for s, p in scored_pool if p["problem_id"] not in picked_ids and predicate(p)]
        if not matches:
            return None
        if fallback_sort_key is not None:
            matches.sort(key=fallback_sort_key)
        score, chosen = matches[0]
        picked_ids.add(chosen["problem_id"])
        return score, chosen

    def _format_rec(entry: Optional[Tuple[float, Dict[str, Any]]], slot: str) -> Optional[Dict[str, Any]]:
        if entry is None:
            return None
        score, prob = entry
        rec = _strip_hidden_and_internal(prob, include_hidden_tests=False)
        rec["similarity_score"] = score
        rec["recommendation_slot"] = slot
        return rec

    # 1. Easier (same pattern first, then any strictly easier, then easiest unpicked)
    easier_entry = _pick_first(
        lambda p: _DIFFICULTY_ORDER[p["difficulty"]] < source_diff_rank and p["topic"] == source_topic
    )
    if easier_entry is None:
        easier_entry = _pick_first(
            lambda p: _DIFFICULTY_ORDER[p["difficulty"]] < source_diff_rank
        )
    if easier_entry is None:
        # Source is already easy; pick easiest / shortest unpicked same-pattern or overall easy warmup
        easier_entry = _pick_first(
            lambda p: p["difficulty"] == "easy",
            fallback_sort_key=lambda item: (-item[0], item[1]["expected_time_minutes"], item[1]["problem_id"]),
        )
    if easier_entry is None:
        easier_entry = _pick_first(
            lambda _p: True,
            fallback_sort_key=lambda item: (_DIFFICULTY_ORDER[item[1]["difficulty"]], -item[0], item[1]["problem_id"]),
        )

    # 2. Stretch (harder, same/related pattern preferred; if source is hard, pick another hard)
    stretch_entry = _pick_first(
        lambda p: _DIFFICULTY_ORDER[p["difficulty"]] > source_diff_rank and p["topic"] == source_topic
    )
    if stretch_entry is None:
        stretch_entry = _pick_first(
            lambda p: _DIFFICULTY_ORDER[p["difficulty"]] > source_diff_rank
        )
    if stretch_entry is None:
        stretch_entry = _pick_first(
            lambda p: p["difficulty"] == "hard",
        )
    if stretch_entry is None:
        stretch_entry = _pick_first(
            lambda _p: True,
            fallback_sort_key=lambda item: (-_DIFFICULTY_ORDER[item[1]["difficulty"]], -item[0], item[1]["problem_id"]),
        )

    # 3. Two same-level problems (fallback to closest difficulty if fewer than 2 remain)
    same_entries: List[Tuple[float, Dict[str, Any]]] = []
    for _ in range(2):
        entry = _pick_first(lambda p: _DIFFICULTY_ORDER[p["difficulty"]] == source_diff_rank)
        if entry is None:
            entry = _pick_first(
                lambda _p: True,
                fallback_sort_key=lambda item: (
                    abs(_DIFFICULTY_ORDER[item[1]["difficulty"]] - source_diff_rank),
                    -item[0],
                    item[1]["problem_id"],
                ),
            )
        if entry is not None:
            same_entries.append(entry)

    easier_rec = _format_rec(easier_entry, "easier")
    same_recs = [r for r in (_format_rec(e, "same_level") for e in same_entries) if r is not None]
    stretch_rec = _format_rec(stretch_entry, "stretch")

    ordered: List[Dict[str, Any]] = []
    if easier_rec:
        ordered.append(easier_rec)
    ordered.extend(same_recs)
    if stretch_rec:
        ordered.append(stretch_rec)

    return {
        "source_problem_id": source["problem_id"],
        "easier": easier_rec,
        "same_level": same_recs,
        "stretch": stretch_rec,
        "recommendations": ordered,
    }


__all__ = [
    "DSA_CATALOG_PROBLEMS",
    "compute_problem_embedding",
    "get_catalog_definition",
    "get_catalog_leetcode_entries",
    "get_harness_spec",
    "get_problem_for_interview",
    "recommend_similar_problems",
    "seed_dsa_catalog",
]
