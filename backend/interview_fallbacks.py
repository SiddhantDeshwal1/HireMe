"""
HireMe AI Interview Fallback Engine
===================================
Instant (<100ms) deterministic fallback interview plan & question generator.
Ensures session initialization completes in <10 seconds without NVIDIA NIM or external research.
Generates structured QuestionCards, rubrics, time limits, follow-up rules, and DSA problem catalogs
across all 8 interview types:
  1. full_mock
  2. technical_screening
  3. dsa
  4. system_design
  5. behavioral
  6. hiring_manager
  7. hr_screening
  8. sales_case
"""
from __future__ import annotations

import re
import time
import uuid
from typing import Any, Dict, List, Optional

try:
    from models.interview import (
        InterviewMode,
        InterviewPlan,
        InterviewSection,
        InterviewState,
        QuestionCard,
    )
except ImportError:
    from backend.models.interview import (
        InterviewMode,
        InterviewPlan,
        InterviewSection,
        InterviewState,
        QuestionCard,
    )


# =============================================================================
# DSA Problem Catalog
# =============================================================================

FALLBACK_DSA_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "dsa_lru_cache",
        "title": "LRU Cache Design",
        "difficulty": "Medium",
        "category": "Data Structures & Hash Tables",
        "statement": (
            "Design a data structure that follows the constraints of a Least Recently Used (LRU) cache.\n"
            "Implement the LRUCache class:\n"
            "- LRUCache(int capacity) Initialize the LRU cache with positive size capacity.\n"
            "- int get(int key) Return the value of the key if the key exists, otherwise return -1.\n"
            "- void put(int key, int value) Update the value of the key if that key exists. "
            "Otherwise, add the key-value pair to the cache. If the number of keys exceeds the capacity from this operation, "
            "evict the least recently used key.\n\n"
            "Both get and put must operate in O(1) average time complexity."
        ),
        "constraints": [
            "1 <= capacity <= 3000",
            "0 <= key <= 10^4",
            "0 <= value <= 10^5",
            "At most 2 * 10^5 calls will be made to get and put."
        ],
        "examples": [
            {
                "input": '["LRUCache", "put", "put", "get", "put", "get", "put", "get", "get", "get"]\n[[2], [1, 1], [2, 2], [1], [3, 3], [2], [4, 4], [1], [3], [4]]',
                "output": "[null, null, null, 1, null, -1, null, -1, 3, 4]"
            }
        ],
        "starter_code": (
            "class Node:\n"
            "    def __init__(self, key=0, val=0):\n"
            "        self.key = key\n"
            "        self.val = val\n"
            "        self.prev = None\n"
            "        self.next = None\n\n"
            "class LRUCache:\n"
            "    def __init__(self, capacity: int):\n"
            "        self.capacity = capacity\n"
            "        # TODO: Initialize hash map and doubly linked list\n"
            "        pass\n\n"
            "    def get(self, key: int) -> int:\n"
            "        # TODO: Return value and mark as most recently used\n"
            "        return -1\n\n"
            "    def put(self, key: int, value: int) -> None:\n"
            "        # TODO: Insert or update, evicting LRU if at capacity\n"
            "        pass\n"
        ),
        "hints": [
            "Hint 1: To achieve O(1) lookups, you need a Hash Map. To maintain ordering of usage in O(1) updates/removals, what linked structure allows O(1) node deletion and insertion?",
            "Hint 2: Combine a Hash Map with a Doubly Linked List with dummy head and tail sentinel nodes. The map points keys directly to Node pointers.",
            "Hint 3: On get(key): move node to head (most recent). On put(key, val): if exists, update val and move to head. If new and full, remove tail.prev from both linked list and map, then prepend new node."
        ],
        "rubric": {
            "poor": "Uses a single list or dict with linear scan O(N) eviction; cannot explain why O(1) requires linked pointers.",
            "adequate": "Designs Hash Map + Doubly Linked List. May have minor off-by-one or pointer bugs with sentinel nodes.",
            "strong": "Cleanly implements Doubly Linked List with sentinel head/tail nodes. All operations O(1). Explains memory overhead and concurrency considerations.",
            "exceptional": "Flawless code with zero sentinel pointer bugs. Discusses Python OrderedDict internals, thread-safety with locks, and distributed cache eviction policies."
        }
    },
    {
        "id": "dsa_merge_intervals",
        "title": "Merge Overlapping Intervals",
        "difficulty": "Medium",
        "category": "Arrays & Sorting",
        "statement": (
            "Given an array of intervals where intervals[i] = [start_i, end_i], merge all overlapping intervals, "
            "and return an array of the non-overlapping intervals that cover all the intervals in the input."
        ),
        "constraints": [
            "1 <= intervals.length <= 10^4",
            "intervals[i].length == 2",
            "0 <= start_i <= end_i <= 10^4"
        ],
        "examples": [
            {
                "input": "intervals = [[1,3],[2,6],[8,10],[15,18]]",
                "output": "[[1,6],[8,10],[15,18]]"
            },
            {
                "input": "intervals = [[1,4],[4,5]]",
                "output": "[[1,5]]"
            }
        ],
        "starter_code": (
            "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:\n"
            "    # TODO: Sort intervals and merge overlapping spans\n"
            "    return []\n"
        ),
        "hints": [
            "Hint 1: If intervals are unordered, finding overlaps requires pairwise comparisons O(N^2). How can sorting the intervals simplify overlap detection?",
            "Hint 2: Sort intervals by their start time. Once sorted, any overlapping intervals must be adjacent in the sorted order.",
            "Hint 3: Iterate through sorted intervals: if the current interval's start <= previous merged interval's end, merge them by setting prev.end = max(prev.end, curr.end). Otherwise append as new interval."
        ],
        "rubric": {
            "poor": "Attempting pairwise comparison without sorting O(N^2) or fails on boundary conditions where start == end.",
            "adequate": "Sorts by start time O(N log N). Correctly updates previous interval's end time.",
            "strong": "Clean in-place or single-pass merged array with optimal O(N log N) time and O(N) space. Handles empty, single-element, and completely nested intervals.",
            "exceptional": "Immediate optimal implementation with comprehensive edge test cases (e.g. [[1,4],[2,3]], identical starts). Discusses streaming intervals with interval trees."
        }
    },
    {
        "id": "dsa_two_sum_sorted",
        "title": "Two Sum II - Input Array Is Sorted",
        "difficulty": "Easy-Medium",
        "category": "Two Pointers",
        "statement": (
            "Given a 1-indexed array of integers numbers that is already sorted in non-decreasing order, "
            "find two numbers such that they add up to a specific target number.\n"
            "Return the indices of the two numbers, index1 and index2, added by one as an integer array [index1, index2] of length 2.\n"
            "Your solution must use only O(1) additional memory."
        ),
        "constraints": [
            "2 <= numbers.length <= 3 * 10^4",
            "-1000 <= numbers[i] <= 1000",
            "numbers is sorted in non-decreasing order.",
            "Exactly one valid solution exists."
        ],
        "examples": [
            {
                "input": "numbers = [2,7,11,15], target = 9",
                "output": "[1,2]"
            }
        ],
        "starter_code": (
            "def two_sum(numbers: list[int], target: int) -> list[int]:\n"
            "    # TODO: Two-pointer scan using O(1) extra space\n"
            "    return []\n"
        ),
        "hints": [
            "Hint 1: Since the array is already sorted, can you use two pointers at opposite ends of the array?",
            "Hint 2: Calculate sum = numbers[left] + numbers[right]. If sum == target, you're done. If sum < target, how do you increase it? If sum > target, how do you decrease it?",
            "Hint 3: If sum < target, increment left. If sum > target, decrement right. Time complexity is O(N) and space complexity is O(1)."
        ],
        "rubric": {
            "poor": "Uses Hash Map requiring O(N) extra space despite problem constraint of O(1) space, or O(N^2) nested loop.",
            "adequate": "Implements two pointer technique in O(N) time and O(1) space. Remembers 1-based indexing.",
            "strong": "Crisp two-pointer implementation, explains proof of convergence and edge cases (negative values, duplicates).",
            "exceptional": "Notes how binary search can optimize when target is far beyond array boundary. Discusses 3Sum / KSum generalizations."
        }
    },
    {
        "id": "dsa_number_of_islands",
        "title": "Number of Connected Grid Components (Islands)",
        "difficulty": "Medium",
        "category": "Graphs & BFS/DFS",
        "statement": (
            "Given an m x n 2D binary grid grid which represents a map of '1's (land) and '0's (water), "
            "return the number of islands.\n"
            "An island is surrounded by water and is formed by connecting adjacent lands horizontally or vertically. "
            "You may assume all four edges of the grid are all surrounded by water."
        ),
        "constraints": [
            "m == grid.length",
            "n == grid[i].length",
            "1 <= m, n <= 300",
            "grid[i][j] is '0' or '1'."
        ],
        "examples": [
            {
                "input": 'grid = [["1","1","0","0","0"],["1","1","0","0","0"],["0","0","1","0","0"],["0","0","0","1","1"]]',
                "output": "3"
            }
        ],
        "starter_code": (
            "def num_islands(grid: list[list[str]]) -> int:\n"
            "    # TODO: Traverse grid and traverse connected land components\n"
            "    return 0\n"
        ),
        "hints": [
            "Hint 1: When you find an unvisited '1', that marks a new island. How can you explore all connected land cells so you don't count them again?",
            "Hint 2: Use Breadth-First Search (BFS) with a queue or Depth-First Search (DFS) with recursion to mark all adjacent 4-directional cells as visited or '0'.",
            "Hint 3: Maintain bounds checks (0 <= r < m and 0 <= c < n). Time complexity is O(M * N) since each cell is visited a constant number of times."
        ],
        "rubric": {
            "poor": "Fails to mark visited cells leading to infinite loop or stack overflow; misses boundary checking.",
            "adequate": "Working DFS/BFS traversal that flips '1' to '0' or uses a visited set. Correct island count.",
            "strong": "Optimal O(M*N) time and space. Explains recursion stack depth risks and provides clean iterative BFS with collections.deque.",
            "exceptional": "Discusses tradeoffs between BFS vs DFS (stack vs queue memory for wide grids), Union-Find (Disjoint Set) alternative, and distributed partitioning."
        }
    }
]


# =============================================================================
# Helper: Check Role Category
# =============================================================================

NON_TECHNICAL_KEYWORDS = [
    "sales", "account executive", "account manager", "business development", "bdr", "sdr",
    "recruiter", "talent acquisition", "human resources", "hr generalist", "marketing",
    "customer success", "communications", "pr specialist"
]


def is_non_technical_role(role_title: str) -> bool:
    title_lower = role_title.lower()
    return any(keyword in title_lower for keyword in NON_TECHNICAL_KEYWORDS)


# =============================================================================
# Deterministic Fallback Question Bank
# =============================================================================

def build_introduction_question(role_title: str, company_name: str) -> QuestionCard:
    return QuestionCard(
        id=f"intro_{uuid.uuid4().hex[:6]}",
        section="introduction",
        title="Candidate Introduction & Background",
        question_text=(
            f"Welcome! Thank you for taking the time to speak with us today for the {role_title} role at {company_name}. "
            "To kick things off, could you give me a brief overview of your background, the core technologies or domains "
            "you've worked in recently, and what excites you about this opportunity?"
        ),
        context=f"Opening conversation for {role_title} at {company_name}.",
        expected_key_points=[
            "Clear chronological or impactful summary of career highlights",
            "Relevant experience directly mapped to the target role",
            "Clear articulation of motivation and fit for the company"
        ],
        rubric={
            "poor": "Disorganized, rambles past 4 minutes or offers only 1-sentence answer without substance.",
            "adequate": "Summarizes past 1-2 roles, mentions relevant skills, polite delivery.",
            "strong": "Structured 2-3 minute elevator pitch highlighting tangible impacts, key technologies, and compelling motivation.",
            "exceptional": "Tailors narrative precisely to the specific challenges of this role and company; charismatic and articulate."
        },
        time_limit_seconds=180,
        max_follow_ups=2,
        hints=[
            "Keep your overview structured: 1) where you started, 2) your recent major impact, 3) why this role is the natural next step.",
            "Aim for roughly 90 to 180 seconds in duration.",
            "Highlight a specific technical achievement or project with measurable business metrics."
        ],
        follow_up_rules=[
            "If candidate speaks for under 30 seconds, ask them to expand on their most impactful recent project.",
            "If candidate exceeds 3 minutes, gently steer into resume discussion."
        ]
    )


def build_resume_discussion_question(role_title: str, candidate_skills: Optional[List[str]] = None) -> QuestionCard:
    skill_mention = f" utilizing {candidate_skills[0]}" if candidate_skills and len(candidate_skills) > 0 else ""
    return QuestionCard(
        id=f"resume_{uuid.uuid4().hex[:6]}",
        section="resume_discussion",
        title="Deep-Dive Into Past Impactful Project",
        question_text=(
            f"Looking at your background as a {role_title}, could you walk me through the most technically complex or impactful "
            f"system or project you led or contributed heavily to{skill_mention}? Specifically, what was the business problem, "
            "what architectural tradeoffs did you make, and what was the quantifiable outcome?"
        ),
        context="Evaluation of past engineering decisions, ownership, and measurable business impact.",
        expected_key_points=[
            "Specific context and business problem definition",
            "Architecture and technical choices (languages, databases, protocols, tradeoffs)",
            "Challenges faced (scale, latency, edge cases, cross-functional roadblocks) and how they were overcome",
            "Quantifiable metrics or business impact (e.g. latency reduced by 40%, revenue grew $2M, 99.99% uptime)"
        ],
        rubric={
            "poor": "Vague about personal contribution ('we did this'); cannot explain why particular architectures were chosen.",
            "adequate": "Explains system components and personal contributions; provides high-level metrics.",
            "strong": "Crisply details architecture, trade-offs rejected, unforeseen bottlenecks resolved, and verifiable business impact.",
            "exceptional": "Demonstrates deep mastery: discusses failure modes, operational monitoring, post-launch iterations, and leadership."
        },
        time_limit_seconds=300,
        max_follow_ups=2,
        hints=[
            "Use the STAR method: Situation, Task, Action, and measurable Result.",
            "Emphasize the 'why' behind architectural choices, not just the 'what'."
        ],
        follow_up_rules=[
            "If candidate does not mention tradeoffs, ask: 'What alternative designs or technologies did you consider, and why did you reject them?'",
            "If candidate does not mention metrics, ask: 'How did you measure success or reliability in production?'"
        ]
    )


def build_behavioral_question() -> QuestionCard:
    return QuestionCard(
        id=f"behav_{uuid.uuid4().hex[:6]}",
        section="behavioral",
        title="Disagree and Commit / Cross-functional Conflict",
        question_text=(
            "Can you tell me about a time when you had a significant technical disagreement or difference of opinion "
            "with a teammate, lead, or product stakeholder? What was the disagreement about, how did you handle the situation, "
            "and what was the ultimate resolution?"
        ),
        context="Behavioral assessment on communication, empathy, influence without authority, and engineering alignment.",
        expected_key_points=[
            "Objective statement of the disagreement without blaming others",
            "Data-driven or user-centric arguments rather than purely emotional debates",
            "Active listening and understanding the other party's constraints",
            "Constructive resolution or willingness to disagree and commit to keep momentum"
        ],
        rubric={
            "poor": "Defensive, blames colleagues, demonstrates inability to compromise or accept feedback.",
            "adequate": "Describes a minor conflict resolved through basic compromise; polite.",
            "strong": "Demonstrates mature stakeholder management, used objective data/benchmarks to resolve disagreement, maintains high team trust.",
            "exceptional": "Inspiring example of constructive debate leading to a superior technical outcome, followed by total team alignment."
        },
        time_limit_seconds=240,
        max_follow_ups=2,
        hints=[
            "Focus on how you used data or prototypes to de-risk the decision.",
            "Highlight the relationship after the conflict—mutual respect is crucial."
        ],
        follow_up_rules=[
            "If candidate claims they never have disagreements, prompt with: 'How about a time when requirements were ambiguous or conflicting?'",
            "Follow up on learnings: 'Looking back, would you handle that interaction differently today?'"
        ]
    )


def build_role_technical_question(role_title: str, is_sys_design: bool = False) -> QuestionCard:
    if is_sys_design:
        return QuestionCard(
            id=f"sysdes_{uuid.uuid4().hex[:6]}",
            section="role_technical",
            title="Distributed System Design: High-Throughput URL Shortener",
            question_text=(
                "Let's design a globally distributed URL shortening service (like Bitly / TinyURL).\n"
                "Assume the service handles 100 million new URLs generated per month and a 100:1 read-to-write ratio.\n"
                "Please walk me through your design: functional and non-functional requirements, API contracts, "
                "data storage model, unique key generation strategy, caching layers, and high-availability considerations."
            ),
            context="System Design interview covering scale, availability, database partitioning, and low-latency reads.",
            expected_key_points=[
                "Back-of-the-envelope capacity estimations (QPS, storage over 5-10 years)",
                "RESTful or RPC API design (shorten, redirect 301 vs 302)",
                "Key generation strategies (Base62 encoding, pre-generated keys / range coordinator, MD5/SHA256 truncation)",
                "Data tier (NoSQL key-value vs Relational with sharding by hash)",
                "Caching tier (Redis LRU cache for 80/20 hot URL distribution)",
                "High availability, CDN integration, and geo-distributed DNS routing"
            ],
            rubric={
                "poor": "Draws a single monolithic server with local MySQL; cannot calculate QPS or address single points of failure.",
                "adequate": "Calculates basic QPS, proposes SQL + Redis cache, chooses Base62 encoding, identifies DB bottleneck.",
                "strong": "Calculates read/write throughput and storage requirements, designs dedicated key-generation service, addresses cache stampede and partition keys.",
                "exceptional": "Thorough end-to-end design addressing 301 permanent vs 302 temporary redirect analytics tradeoffs, multi-region database replication, rate limiting, and failure modes."
            },
            time_limit_seconds=600,
            max_follow_ups=2,
            hints=[
                "Start by estimating the read and write QPS to determine if a single database instance can sustain the load.",
                "Consider the difference between generating keys on-the-fly versus an offline Key Generation Service (KGS) with ZooKeeper token leasing.",
                "Think about what HTTP status code (301 vs 302) you would return and how that impacts caching vs telemetry."
            ],
            follow_up_rules=[
                "If candidate doesn't mention cache eviction, ask: 'What happens when popular URLs experience a sudden surge in traffic?'",
                "If candidate proposes auto-increment IDs, ask: 'How will that work across multiple database shards without collision?'"
            ]
        )

    # General technical screening question
    return QuestionCard(
        id=f"tech_{uuid.uuid4().hex[:6]}",
        section="role_technical",
        title=f"Core Engineering Principles & Concurrency for {role_title}",
        question_text=(
            f"As a {role_title}, how do you ensure safety, consistency, and idempotency when designing an API endpoint "
            "that processes state-changing requests (such as payments, order creation, or resource provisioning) "
            "in an asynchronous or distributed environment with potential network retries?"
        ),
        context="Evaluation of distributed systems fundamentals, idempotency keys, transactions, and race conditions.",
        expected_key_points=[
            "Concept of Idempotency Keys stored in Redis or Database with unique constraints",
            "Handling concurrent duplicate requests (optimistic locking, distributed locks, database row locks)",
            "Outbox pattern or two-phase commits for reliable event emission",
            "Deadlock prevention, timeouts, exponential backoff, and circuit breakers"
        ],
        rubric={
            "poor": "Suggests checking if record exists before inserting without locks or unique constraints, creating race conditions.",
            "adequate": "Explains idempotency keys and database unique indexes; mentions retry status codes.",
            "strong": "Designs robust idempotency check using atomic DB/Redis locks, describes client retry semantics with exponential backoff and jitter.",
            "exceptional": "Covers transactional outbox pattern, state machine transitions, handling in-flight pending states, and idempotency cache expiration."
        },
        time_limit_seconds=300,
        max_follow_ups=2,
        hints=[
            "Consider what happens if two identical requests hit two different server nodes at the exact same millisecond.",
            "Think about unique database constraints versus distributed locks."
        ],
        follow_up_rules=[
            "Ask: 'What if the initial processing succeeds but the network drops before the 200 OK reaches the client?'"
        ]
    )


def build_coding_or_case_question(role_title: str) -> QuestionCard:
    if is_non_technical_role(role_title):
        # Case Study / Role-Play for Non-Technical
        return QuestionCard(
            id=f"case_{uuid.uuid4().hex[:6]}",
            section="coding_or_case",
            title="Enterprise Sales Discovery & Objection Handling Case",
            question_text=(
                "Let's conduct a 15-minute mock client scenario.\n"
                "Scenario: You are speaking with the VP of Engineering at a mid-market fintech company. "
                "They are experiencing high developer turnover and slow hiring velocity, but they are skeptical of adopting "
                "our AI-driven platform because they previously had a bad experience with automated tooling.\n\n"
                "Please lead a discovery conversation: uncover their specific pain points, handle their security and quality objections, "
                "and propose a low-friction pilot."
            ),
            context="Role-play simulation assessing consultative discovery, empathy, objection de-escalation, and closing.",
            expected_key_points=[
                "Open-ended qualification questions (MEDDPICC / BANT principles)",
                "Active listening, validating concerns without being defensive",
                "Positioning value propositions tailored specifically to their turnover pain point",
                "Clear call-to-action (structured 14-day proof of concept with measurable success criteria)"
            ],
            rubric={
                "poor": "Pitch-slaps the prospect immediately with product features; argues against customer objections.",
                "adequate": "Asks basic discovery questions, explains product benefits, suggests a demo.",
                "strong": "Masterful consultative discovery, effectively diagnoses underlying root causes, reframes objections around security and control.",
                "exceptional": "Command of the conversation, creates urgency around cost of inaction, aligns VP on clear mutual evaluation plan."
            },
            time_limit_seconds=900,
            max_follow_ups=2,
            hints=[
                "Do not start by pitching features. Start by asking 2-3 diagnosing questions about their current pipeline bottleneck.",
                "Acknowledge their bad past experience with empathy before explaining why this platform is architecturally different."
            ],
            follow_up_rules=[
                "Act as the skeptical VP: 'We tried an AI tool last year and our senior devs hated it because it created extra noise. Why should we risk team morale again?'"
            ]
        )

    # Technical DSA Problem from Catalog (default to LRU Cache or Merge Intervals)
    dsa_meta = FALLBACK_DSA_CATALOG[0]  # LRU Cache
    return QuestionCard(
        id=f"code_{uuid.uuid4().hex[:6]}",
        section="coding_or_case",
        title=f"Live Coding: {dsa_meta['title']}",
        question_text=dsa_meta["statement"],
        context=f"Live algorithm and data structures evaluation ({dsa_meta['category']}, {dsa_meta['difficulty']}).",
        expected_key_points=[
            "Clarifying constraints and edge cases upfront",
            "Discussing brute force vs optimal approach before coding",
            "Choosing the right data structure (Hash Map + Doubly Linked List)",
            "Writing clean, modular, bug-free code",
            "Analyzing time and space complexity (O(1) requirement for all ops)"
        ],
        rubric=dsa_meta["rubric"],
        time_limit_seconds=1200,
        max_follow_ups=2,
        hints=dsa_meta["hints"],
        follow_up_rules=[
            "If candidate uses a naive Python list or dict, ask: 'What is the time complexity of removing an item from the middle of a list?'",
            "Once code is implemented, ask: 'How would you make this LRU Cache thread-safe for a multi-threaded application?'"
        ],
        dsa_problem=dsa_meta
    )


def build_candidate_questions() -> QuestionCard:
    return QuestionCard(
        id=f"candq_{uuid.uuid4().hex[:6]}",
        section="candidate_questions",
        title="Candidate Questions & Wrap-Up",
        question_text=(
            "That concludes our technical and behavioral topics for today! "
            "We have about 5 minutes left, and I'd love to answer any questions you have for me "
            "about the team, our tech stack, our culture, or upcoming challenges."
        ),
        context="Evaluating candidate curiosity, diligence, and reverse-interview depth.",
        expected_key_points=[
            "Thoughtful, specific questions about engineering culture, deployment frequency, or team structure",
            "Questions that demonstrate prior research about the company or product",
            "Professional closing remarks"
        ],
        rubric={
            "poor": "Has zero questions or asks solely about vacation policy in the first technical round.",
            "adequate": "Asks standard questions: 'What does a typical day look like?'",
            "strong": "Asks insightful questions about tech debt management, deployment cadence, or team decision making.",
            "exceptional": "Asks strategic questions regarding engineering vision, recent architecture pivots, or how the team measures success."
        },
        time_limit_seconds=300,
        max_follow_ups=2,
        hints=[
            "Ask about things that genuinely matter to your day-to-day work, like deployment practices or on-call rotations.",
            "Avoid asking questions that could be answered with a 5-second Google search."
        ],
        follow_up_rules=[
            "Provide realistic, positive yet candid responses to the candidate's questions about culture and architecture."
        ]
    )


# =============================================================================
# Main Generator: Deterministic Fallback Plan
# =============================================================================

def generate_fallback_plan(
    session_id: str,
    mode: str | InterviewMode,
    role_title: str = "Software Engineer",
    company_name: str = "Tech Corp",
    candidate_skills: Optional[List[str]] = None,
    experience_level: str = "mid",
) -> InterviewPlan:
    """
    Generates a full structured InterviewPlan with QuestionCards for any of the 8 interview types.
    Executes deterministically in < 10ms.
    """
    mode_str = mode.value if isinstance(mode, InterviewMode) else str(mode)
    plan_id = f"plan_fb_{uuid.uuid4().hex[:8]}"
    skills = candidate_skills or ["Python", "System Design", "Cloud Infrastructure"]

    intro_q = build_introduction_question(role_title, company_name)
    resume_q = build_resume_discussion_question(role_title, skills)
    behav_q = build_behavioral_question()
    coding_q = build_coding_or_case_question(role_title)
    cand_q = build_candidate_questions()

    sections: List[InterviewSection] = []

    # 1. FULL MOCK
    if mode_str == InterviewMode.FULL_MOCK.value:
        total_duration = 55
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=5, questions=[intro_q]),
            InterviewSection(name=InterviewState.RESUME_DISCUSSION.value, title="Resume & Background Deep-Dive", duration_minutes=10, questions=[resume_q]),
            InterviewSection(name=InterviewState.BEHAVIORAL.value, title="Behavioral & Leadership", duration_minutes=10, questions=[behav_q]),
            InterviewSection(name=InterviewState.ROLE_TECHNICAL.value, title="Technical Deep-Dive", duration_minutes=10, questions=[build_role_technical_question(role_title, is_sys_design=False)]),
            InterviewSection(name=InterviewState.CODING_OR_CASE.value, title="Coding / Case Exercise", duration_minutes=15, questions=[coding_q]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    # 2. TECHNICAL SCREENING
    elif mode_str == InterviewMode.TECHNICAL_SCREENING.value:
        total_duration = 35
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=3, questions=[intro_q]),
            InterviewSection(name=InterviewState.RESUME_DISCUSSION.value, title="Technical Background", duration_minutes=7, questions=[resume_q]),
            InterviewSection(name=InterviewState.ROLE_TECHNICAL.value, title="Technical Fundamentals", duration_minutes=20, questions=[build_role_technical_question(role_title, is_sys_design=False)]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    # 3. DSA (Data Structures & Algorithms)
    elif mode_str == InterviewMode.DSA.value:
        total_duration = 45
        # Select DSA problem based on experience level
        dsa_problem = FALLBACK_DSA_CATALOG[0] if experience_level != "senior" else FALLBACK_DSA_CATALOG[3]
        dsa_q = QuestionCard(
            id=f"code_{uuid.uuid4().hex[:6]}",
            section="coding_or_case",
            title=f"DSA Challenge: {dsa_problem['title']}",
            question_text=dsa_problem["statement"],
            context=f"Data Structures & Algorithms assessment ({dsa_problem['difficulty']}).",
            expected_key_points=[
                "Discuss approach and time/space complexity before coding",
                "Write clear and structured solution",
                "Test against sample inputs and edge cases"
            ],
            rubric=dsa_problem["rubric"],
            time_limit_seconds=1800,
            max_follow_ups=2,
            hints=dsa_problem["hints"],
            follow_up_rules=[
                "If silent for over 2 minutes, suggest writing out a small example by hand.",
                "Ask for Big-O time and space complexity analysis after implementation."
            ],
            dsa_problem=dsa_problem
        )
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=3, questions=[intro_q]),
            InterviewSection(name=InterviewState.CODING_OR_CASE.value, title="Coding Challenge", duration_minutes=37, questions=[dsa_q]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    # 4. SYSTEM DESIGN
    elif mode_str == InterviewMode.SYSTEM_DESIGN.value:
        total_duration = 45
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=3, questions=[intro_q]),
            InterviewSection(name=InterviewState.ROLE_TECHNICAL.value, title="System Architecture & Scalability", duration_minutes=37, questions=[build_role_technical_question(role_title, is_sys_design=True)]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    # 5. BEHAVIORAL
    elif mode_str == InterviewMode.BEHAVIORAL.value:
        total_duration = 30
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=3, questions=[intro_q]),
            InterviewSection(name=InterviewState.RESUME_DISCUSSION.value, title="Past Experience", duration_minutes=7, questions=[resume_q]),
            InterviewSection(name=InterviewState.BEHAVIORAL.value, title="Behavioral & STAR Questions", duration_minutes=15, questions=[behav_q]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    # 6. HIRING MANAGER
    elif mode_str == InterviewMode.HIRING_MANAGER.value:
        total_duration = 45
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=5, questions=[intro_q]),
            InterviewSection(name=InterviewState.RESUME_DISCUSSION.value, title="Career Trajectory & Impact", duration_minutes=10, questions=[resume_q]),
            InterviewSection(name=InterviewState.BEHAVIORAL.value, title="Leadership & Culture Fit", duration_minutes=15, questions=[behav_q]),
            InterviewSection(name=InterviewState.ROLE_TECHNICAL.value, title="Technical Roadmap & Vision", duration_minutes=10, questions=[build_role_technical_question(role_title, is_sys_design=False)]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    # 7. HR SCREENING
    elif mode_str == InterviewMode.HR_SCREENING.value:
        total_duration = 25
        hr_specific_q = QuestionCard(
            id=f"hr_{uuid.uuid4().hex[:6]}",
            section="behavioral",
            title="Logistics, Compensation & Motivation",
            question_text=(
                f"What drew you to apply for {company_name}, and what are your current expectations regarding work environment "
                "(remote/hybrid/onsite), target compensation range, and availability to start?"
            ),
            context="Recruiter qualification and alignment screen.",
            expected_key_points=[
                "Genuine motivation for joining",
                "Clear salary expectation or openness to market rate",
                "Notice period and work setup preference"
            ],
            rubric={
                "poor": "Completely unaware of what the company does; refuses to discuss requirements.",
                "adequate": "States preferences and reasonable motivation.",
                "strong": "Articulate alignment with company mission, realistic and well-researched comp expectations.",
                "exceptional": "Inspiring fit and clarity of career goals."
            },
            time_limit_seconds=180,
            max_follow_ups=2,
            hints=["Be transparent about your timeline and expectations."],
            follow_up_rules=["If salary range is vague, confirm if they have a target base salary in mind."]
        )
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=5, questions=[intro_q]),
            InterviewSection(name=InterviewState.RESUME_DISCUSSION.value, title="Background Overview", duration_minutes=10, questions=[resume_q]),
            InterviewSection(name=InterviewState.BEHAVIORAL.value, title="HR Alignment", duration_minutes=5, questions=[hr_specific_q]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Q&A", duration_minutes=5, questions=[cand_q]),
        ]

    # 8. SALES CASE
    elif mode_str == InterviewMode.SALES_CASE.value:
        total_duration = 45
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=5, questions=[intro_q]),
            InterviewSection(name=InterviewState.RESUME_DISCUSSION.value, title="Sales Track Record", duration_minutes=10, questions=[resume_q]),
            InterviewSection(name=InterviewState.CODING_OR_CASE.value, title="Sales Case & Role-Play", duration_minutes=25, questions=[coding_q]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    else:
        # Default fallback to technical screening
        total_duration = 30
        sections = [
            InterviewSection(name=InterviewState.INTRODUCTION.value, title="Introduction", duration_minutes=5, questions=[intro_q]),
            InterviewSection(name=InterviewState.ROLE_TECHNICAL.value, title="Technical Discussion", duration_minutes=20, questions=[build_role_technical_question(role_title, is_sys_design=False)]),
            InterviewSection(name=InterviewState.CANDIDATE_QUESTIONS.value, title="Candidate Questions", duration_minutes=5, questions=[cand_q]),
        ]

    return InterviewPlan(
        plan_id=plan_id,
        session_id=session_id,
        mode=mode_str,
        role_title=role_title,
        company_name=company_name,
        total_duration_minutes=total_duration,
        sections=sections,
        metadata={
            "generated_by": "deterministic_fallback_engine",
            "generation_time_ms": 0.5,
            "is_fallback": True,
            "experience_level": experience_level,
        }
    )
