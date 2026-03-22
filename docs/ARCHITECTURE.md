# Architecture

`realmpast-memory` is a layered memory engine for agents. The design goal is not to remember everything equally. The goal is to remember the right thing in the right layer at the right cost.

## Layers

### 1. Profile memory

Profile memory holds stable, high-value facts such as:

- name
- preferred name
- location
- response style
- tooling
- active project
- stable preferences

These facts are compact and versioned. Only the newest active fact for a subject/attribute pair is treated as current truth.

### 2. Working memory

Working memory is for short-lived context:

- the task we are currently trying to finish
- temporary constraints
- near-term deadlines
- active reminders

Every working-memory item has an expiry time. This prevents prompt-shaped clutter from becoming permanent memory by accident.

### 3. Episodic memory

Every session and message is stored in SQLite. When the agent needs to recall past discussion, it searches the episodic store instead of injecting entire histories into the prompt.

The reference implementation uses FTS5 when available and falls back to SQL `LIKE` search otherwise.

### 4. Procedural memory

Skills are stored separately from user/profile memory. This is where the agent remembers how to do things rather than facts about the user.

Examples:

- release runbook
- deployment checklist
- migration procedure
- debugging workflow

### 5. Temporal evidence graph

Facts are not deleted when they become stale. Instead:

- the old fact is marked inactive
- the new fact becomes active
- the transition is preserved as evidence

This makes it possible to answer:

- what is true now?
- what used to be true?
- when did it change?

## Retrieval strategy

Every query is planned across layers:

1. Search active working memory.
2. Search active profile facts.
3. Search procedural skills if the query looks like a workflow question.
4. Search episodic history for supporting evidence.
5. Search inactive facts for conflicts or historical context if the query is temporal.

The result is an evidence packet, not just a single opaque answer.

## Why this matters

Vector-only recall is often weak on updates and temporal corrections. Prompt-only recall is expensive and unstable. `realmpast-memory` aims for a more production-friendly middle path:

- stable hot memory
- on-demand cold recall
- explicit temporal conflict handling
- evidence attached to retrieval

## Current limitations

This repo is a strong MVP, not the final frontier system. Right now it uses heuristic extraction and lightweight retrieval scoring. That is deliberate.

The engine is built so that stronger writers and retrievers can be plugged in later without changing the layered design.

