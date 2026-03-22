# realmpast-memory

`realmpast-memory` is a reference implementation for a frontier-style agent memory system that treats memory as layers, not as one giant prompt or one giant vector store.

The core bet is simple:

- Keep hot memory tiny and curated.
- Keep working memory short-lived and task-shaped.
- Keep real history in an episodic store with evidence.
- Keep procedural knowledge in a separate skill layer.
- Resolve contradictions over time instead of blindly appending facts forever.

This repo is meant to be the start of an open-source journey around agent memory that actually works in practice.

## Why this exists

Most agent memory systems fail in one of two ways:

- They stuff too much into the prompt and destroy stability, latency, and caching.
- They rely too heavily on semantic retrieval and miss temporal updates, corrections, and stale facts.

`realmpast-memory` takes a different route:

- `Profile memory`: compact durable facts the agent should always know.
- `Working memory`: active short-term goals, focus items, and temporary constraints with TTL.
- `Episodic memory`: searchable session/message history stored in SQLite.
- `Procedural memory`: reusable skills and workflows.
- `Temporal evidence graph`: facts are versioned over time so the newest truth can supersede older truth while preserving provenance.

## What is implemented

- SQLite-backed storage with no external services.
- Fact extraction from plain-text chat sessions.
- Automatic supersession of stale facts.
- FTS5-backed episodic search with a fallback path when FTS is unavailable.
- Working memory with expiry.
- Skill storage and retrieval.
- Query planning that builds an evidence packet across layers.
- A CLI demo and a small test suite.

## Architecture

The project combines the strongest ideas from recent memory discussions into one practical engine:

1. Stable hot memory
Only the highest-value durable facts stay active in profile memory.

2. Working memory
Short-lived task state lives separately and expires automatically.

3. Temporal corrections
If a user says "I prefer light mode" and later says "Actually I switched to dark mode", the older fact is retained as evidence but no longer treated as active truth.

4. Episodic search
Past conversations are searched only when needed instead of being injected every turn.

5. Procedural recall
The agent can store and retrieve workflows as skills.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the deeper design.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m realmpast_memory demo
```

You can also ingest your own session JSON:

```bash
realmpast-memory ingest --db demo.db --session examples/session_one.json
realmpast-memory ingest --db demo.db --session examples/session_two.json
realmpast-memory add-skill --db demo.db --name deploy --file examples/deploy_skill.md --tag release --tag runbook
realmpast-memory ask --db demo.db --question "What does the user prefer now?"
realmpast-memory ask --db demo.db --question "How do I deploy the service?"
```

## Session format

Input files can be either:

- a JSON object with `session_id` and `messages`
- or a raw JSON array of messages

Each message supports:

```json
{
  "role": "user",
  "content": "Actually I switched to dark mode in VS Code.",
  "created_at": "2026-03-21T10:30:00Z"
}
```

## Example Python usage

```python
from realmpast_memory import MemoryEngine, Message

engine = MemoryEngine(":memory:")

engine.ingest_session(
    session_id="s1",
    messages=[
        Message(role="user", content="My name is Maya."),
        Message(role="user", content="I prefer light mode in VS Code."),
        Message(role="user", content="I work on a Rust API.")
    ],
)

engine.ingest_session(
    session_id="s2",
    messages=[
        Message(role="user", content="Actually I switched to dark mode in VS Code.")
    ],
)

engine.set_working_memory("current_goal", "Ship the memory engine README", ttl_hours=6)
engine.add_skill("release", "Tag the repo, publish notes, and push the package.", tags=["release", "ops"])

packet = engine.build_memory_packet("What theme does the user prefer now?")
print(packet.to_dict())
```

## Repo vision

This first version is intentionally local-first and dependency-light. The next waves can add:

- better extraction via pluggable LLM writers
- graph-based entity linking
- benchmark adapters for LongMemEval-style evaluation
- MCP adapters
- conflict-aware multi-agent retrieval
- memory compaction policies

## Testing

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT
