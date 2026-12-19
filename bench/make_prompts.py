"""Generate the fixed, versioned prompt set used by every benchmark run.

The prompts are synthetic but realistic short chat requests built from templates with a fixed
seed, so the file is identical on every machine. Commit the output; never edit it in place.
Bump the version (v2, v3, ...) if the set must change, so old results stay comparable.

Usage: python bench/make_prompts.py --version v1 --n 64
"""
import argparse
import json
import random
from pathlib import Path

TASKS = [
    "Explain {topic} to a first-year university student in a short paragraph.",
    "Give three practical tips about {topic}.",
    "Write a short email to a colleague summarizing what you know about {topic}.",
    "What are the main pros and cons of {topic}? Answer in a few bullet points.",
    "Describe a common misconception about {topic} and correct it.",
    "Write a haiku and then a one-sentence explanation about {topic}.",
    "Compare {topic} with {topic2} in a short paragraph.",
    "Create a short quiz with two questions about {topic}, with answers.",
]
TOPICS = [
    "photosynthesis", "compound interest", "the TCP handshake", "black holes", "vaccines",
    "the French Revolution", "binary search", "climate feedback loops", "sourdough baking",
    "electric cars", "the immune system", "public key cryptography", "supply and demand",
    "plate tectonics", "sleep hygiene", "the Roman Empire", "garbage collection in programming",
    "renewable energy storage", "the water cycle", "inflation", "machine translation",
    "the Pythagorean theorem", "coral reefs", "time management", "DNS", "the printing press",
    "recursion", "volcanoes", "budgeting for students", "neural networks",
]


def build(n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        tpl = rng.choice(TASKS)
        topic, topic2 = rng.sample(TOPICS, 2)
        out.append({"id": i, "prompt": tpl.format(topic=topic, topic2=topic2)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1")
    ap.add_argument("--n", type=int, default=64)
    ap.add_argument("--seed", type=int, default=20261218)
    a = ap.parse_args()
    path = Path(__file__).parent / "prompts" / f"{a.version}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in build(a.n, a.seed):
            f.write(json.dumps(row) + "\n")
    print(f"wrote {a.n} prompts to {path}")


if __name__ == "__main__":
    main()
