import argparse
import json
from pathlib import Path
from typing import Iterable, List, Tuple

from .engine import MemoryEngine
from .models import Message


def load_session(path: Path) -> Tuple[str, List[Message]]:
    payload = json.loads(path.read_text())
    if isinstance(payload, dict):
        session_id = payload.get("session_id") or path.stem
        raw_messages = payload.get("messages", [])
    else:
        session_id = path.stem
        raw_messages = payload
    messages = [
        Message(
            role=item["role"],
            content=item["content"],
            created_at=item.get("created_at"),
        )
        for item in raw_messages
    ]
    return session_id, messages


def print_packet(engine: MemoryEngine, question: str) -> None:
    packet = engine.build_memory_packet(question)
    print(json.dumps(packet.to_dict(), indent=2))


def command_demo(_: argparse.Namespace) -> int:
    engine = MemoryEngine(":memory:")
    try:
        engine.ingest_session(
            "session-one",
            [
                Message("user", "My name is Maya.", "2026-03-20T09:00:00Z"),
                Message("user", "I prefer light mode in VS Code.", "2026-03-20T09:01:00Z"),
                Message("user", "I work on a Rust API for payments.", "2026-03-20T09:02:00Z"),
                Message("assistant", "I can help track that.", "2026-03-20T09:03:00Z"),
            ],
        )
        engine.ingest_session(
            "session-two",
            [
                Message("user", "Actually I switched to dark mode in VS Code.", "2026-03-21T11:00:00Z"),
                Message("user", "Call me May.", "2026-03-21T11:02:00Z"),
            ],
        )
        engine.set_working_memory("current_goal", "Ship the first open-source memory engine", ttl_hours=6)
        engine.add_skill(
            "release",
            "1. Run tests.\n2. Write release notes.\n3. Tag the repo.\n4. Push main and publish.",
            tags=["release", "ops"],
        )

        for question in (
            "What theme does the user prefer now?",
            "What used to be true about the theme?",
            "How do I release this project?",
        ):
            print("=" * 72)
            print(question)
            print("=" * 72)
            print(engine.answer(question))
            print()
    finally:
        engine.close()
    return 0


def command_ingest(args: argparse.Namespace) -> int:
    engine = MemoryEngine(args.db)
    try:
        session_id, messages = load_session(Path(args.session))
        engine.ingest_session(session_id, messages)
    finally:
        engine.close()
    print(f"Ingested {args.session} into {args.db}")
    return 0


def command_ask(args: argparse.Namespace) -> int:
    engine = MemoryEngine(args.db)
    try:
        print_packet(engine, args.question)
    finally:
        engine.close()
    return 0


def command_add_skill(args: argparse.Namespace) -> int:
    engine = MemoryEngine(args.db)
    try:
        content = Path(args.file).read_text()
        engine.add_skill(args.name, content, tags=args.tag)
    finally:
        engine.close()
    print(f"Stored skill '{args.name}' in {args.db}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Layered evidence memory for agents.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo_parser = subparsers.add_parser("demo", help="Run the built-in demo.")
    demo_parser.set_defaults(func=command_demo)

    ingest_parser = subparsers.add_parser("ingest", help="Ingest a session JSON file.")
    ingest_parser.add_argument("--db", default="realmpast-memory.db", help="SQLite database path.")
    ingest_parser.add_argument("--session", required=True, help="Path to a session JSON file.")
    ingest_parser.set_defaults(func=command_ingest)

    ask_parser = subparsers.add_parser("ask", help="Ask the engine for a memory packet.")
    ask_parser.add_argument("--db", default="realmpast-memory.db", help="SQLite database path.")
    ask_parser.add_argument("--question", required=True, help="Question to retrieve against memory.")
    ask_parser.set_defaults(func=command_ask)

    skill_parser = subparsers.add_parser("add-skill", help="Store a procedural skill.")
    skill_parser.add_argument("--db", default="realmpast-memory.db", help="SQLite database path.")
    skill_parser.add_argument("--name", required=True, help="Skill name.")
    skill_parser.add_argument("--file", required=True, help="Path to markdown or text skill content.")
    skill_parser.add_argument("--tag", action="append", default=[], help="Skill tag.")
    skill_parser.set_defaults(func=command_add_skill)

    return parser


def main(argv: Iterable[str] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    return args.func(args)

