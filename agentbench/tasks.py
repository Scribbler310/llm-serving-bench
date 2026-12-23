"""The 20 agent tasks (Set 2).

Each task starts from one of the small codebases in repos/. `start` edits turn it into the starting
point (for a bug, they put the bug in), `solution` edits turn the starting point into a reference
solution. `hidden` is a test file the model never sees; it is copied in only for scoring. For a
"tests" task the model writes the tests, and scoring runs them against the correct code and against
`mutants`, broken versions they have to catch.

An edit is (file, old text, new text). The old text must occur exactly once; an empty old text
creates the file.
"""

from dataclasses import dataclass

Edit = tuple[str, str, str]


@dataclass(frozen=True)
class Task:
    id: str
    repo: str
    kind: str  # bug, feature, refactor or tests
    prompt: str
    solution: tuple[Edit, ...]
    hidden: str = ""
    start: tuple[Edit, ...] = ()
    mutants: tuple[tuple[Edit, ...], ...] = ()
    test_file: str = ""  # for "tests" tasks: the file the model has to write


def bug(id, repo, prompt, edits, hidden):
    """A bug task: `edits` put the bug in, and undoing them is the reference solution."""
    undo = tuple((f, new, old) for f, old, new in reversed(edits))
    return Task(id, repo, "bug", prompt, undo, hidden, tuple(edits))


TASKS = [
    # ------------------------------------------------------------------ bugs (8)
    bug(
        "ledger-subaccount",
        "ledger",
        "The balance of `income:tax` is wrong in our books: it also contains the entries of the unrelated account "
        "`income:taxable`. Find the cause and fix it. An account must still include its own sub-accounts.",
        [("book.py", 'account.startswith(parent + ":")', "account.startswith(parent)")],
        """
from datetime import date
from book import Ledger
from report import monthly

D = date(2026, 5, 1)


def book():
    b = Ledger()
    b.post(D, {"income:tax": -100, "income:taxable": -900, "assets": 1000})
    b.post(D, {"income:tax:state": -50, "assets:cash": 50})
    return b


def test_sibling_is_not_included():
    assert book().balance("income:tax") == -150


def test_sub_accounts_still_count():
    assert book().balance("income") == -1050
    assert book().balance("assets") == 1050


def test_reports_agree():
    assert monthly(book(), "income:tax") == [("2026-05", -150, -150)]
""",
    ),
    bug(
        "ledger-new-year",
        "ledger",
        "The monthly report never finishes for a ledger whose entries run from November 2025 to February 2026. "
        "It works for entries within one year. Find the cause and fix it.",
        [
            (
                "report.py",
                "return date(day.year + day.month // 12, day.month % 12 + 1, 1)",
                "return date(day.year, day.month % 12 + 1, 1)",
            )
        ],
        """
from datetime import date
from book import Ledger
from report import monthly, next_month


def test_next_month():
    assert next_month(date(2025, 12, 1)) == date(2026, 1, 1)
    assert next_month(date(2025, 11, 1)) == date(2025, 12, 1)
    assert next_month(date(2026, 1, 1)) == date(2026, 2, 1)


def test_over_new_year():
    b = Ledger()
    b.post(date(2025, 11, 30), {"a": 10, "b": -10})
    b.post(date(2025, 12, 31), {"a": 5, "b": -5})
    b.post(date(2026, 2, 1), {"a": 1, "b": -1})
    assert monthly(b, "a") == [("2025-11", 10, 10), ("2025-12", 5, 15), ("2026-01", 0, 15), ("2026-02", 1, 16)]
""",
    ),
    bug(
        "jobs-skip-chain",
        "jobs",
        "When `build` fails, `test` (which needs `build`) is skipped as it should be, but `deploy` (which needs `test`) "
        "still runs. Nothing that depends on a failed job, directly or through other jobs, may run. Fix it.",
        [("runner.py", 'results[need].status != "ok"', 'results[need].status == "failed"')],
        """
from clock import FakeClock
from runner import Runner


def fail():
    raise RuntimeError("no")


def test_whole_chain_is_skipped():
    ran = []
    deps = {"build": [], "test": ["build"], "deploy": ["test"], "notify": ["deploy"], "docs": []}
    actions = {j: (lambda j=j: ran.append(j)) for j in deps}
    actions["build"] = fail
    results = Runner(deps, actions, clock=FakeClock()).run()
    assert ran == ["docs"]
    assert {j: r.status for j, r in results.items()} == {
        "build": "failed", "test": "skipped", "deploy": "skipped", "notify": "skipped", "docs": "ok"}
    assert results["deploy"].attempts == 0


def test_one_bad_need_is_enough():
    deps = {"a": [], "b": [], "c": ["a", "b"]}
    results = Runner(deps, {"a": lambda: None, "b": fail, "c": lambda: None}, clock=FakeClock()).run()
    assert results["c"].status == "skipped"
""",
    ),
    bug(
        "search-stale-text",
        "search",
        "After we update a document by calling `index.add` again with the same id and a new text, searches for words "
        "that were only in the old text still find it. Adding an existing id is documented to replace the document. Fix it.",
        [
            (
                "index.py",
                "        if doc in self._docs:\n            self.remove(doc)\n        self._docs[doc] = text\n",
                "        self._docs[doc] = text\n",
            )
        ],
        """
from engine import search
from index import Index


def index():
    i = Index()
    i.add("a", "green apple pie")
    i.add("b", "apple tree")
    return i


def test_old_words_are_gone():
    i = index()
    i.add("a", "cherry pie")
    assert search(i, "green") == []
    assert search(i, "apple") == ["b"]
    assert search(i, "cherry pie") == ["a"]
    assert len(i) == 2


def test_no_leftovers_in_phrases():
    i = index()
    i.add("a", "pie green")
    assert search(i, '"green apple"') == []
    assert search(i, '"pie green"') == ["a"]
    assert i.positions("pie") == {"a": [0]}


def test_remove_after_update():
    i = index()
    i.add("a", "cherry")
    i.remove("a")
    assert search(i, "cherry") == [] and search(i, "pie") == []
""",
    ),
    bug(
        "search-not-phrase",
        "search",
        "Excluding a phrase does not work. The query `house -\"old town\"` should return every document with `house` "
        "except those with the exact phrase \"old town\". Instead it only returns documents that contain `town`. Fix it.",
        [
            (
                "query.py",
                "    for minus, quoted, word in re.findall(r'(-?)(?:\"([^\"]*)\"|(\\S+))', text):\n",
                "    for quoted, minus, word in re.findall(r'\"([^\"]*)\"|(-?)([^\\s\"]+)', text):\n",
            )
        ],
        """
from engine import search
from index import Index
from query import parse


def index():
    i = Index()
    i.add("a", "house near the old town")
    i.add("b", "old house outside town")
    i.add("c", "new house")
    i.add("d", "old town hall")
    return i


def test_phrase_is_excluded():
    assert set(search(index(), 'house -"old town"')) == {"b", "c"}


def test_other_queries_still_work():
    i = index()
    assert search(i, '"old town" -house') == ["d"]
    assert set(search(i, "house -old")) == {"c"}
    assert search(i, '"old town" house') == ["a"]
    assert set(search(i, '"new house" OR hall')) == {"c", "d"}


def test_parse():
    q = parse('a1 -"b1 c1" -d1 "e1 f1"')
    assert q.must == [[("a1",)], [("e1", "f1")]]
    assert q.must_not == [("b1", "c1"), ("d1",)]
""",
    ),
    bug(
        "shop-ship-twice",
        "shop",
        "After an order ships, too few units are available: shipping an order of 5 lowers the availability by 10. "
        "Find the cause and fix it.",
        [("stock.py", "in self._held.pop(order_id).items():", "in self._held[order_id].items():")],
        """
from orders import Shop
from stock import Stock


def shop():
    return Shop(Stock({"tea": 20, "cup": 4}), {"tea": [(1, 500)], "cup": [(1, 800)]})


def test_available_after_shipping():
    s = shop()
    s.place("o1", {"tea": 5, "cup": 1})
    assert s.stock.available("tea") == 15
    s.ship("o1")
    assert (s.stock.available("tea"), s.stock.on_hand["tea"]) == (15, 15)
    assert (s.stock.available("cup"), s.stock.on_hand["cup"]) == (3, 3)


def test_other_orders_stay_held():
    s = shop()
    s.place("o1", {"tea": 5})
    s.place("o2", {"tea": 10})
    s.ship("o1")
    assert s.stock.available("tea") == 5
    s.cancel("o2")
    assert s.stock.available("tea") == 15
""",
    ),
    bug(
        "shop-half-hold",
        "shop",
        "When an order is refused because one product is out of stock, the other products of that order stay blocked and "
        "nobody can buy them. A refused order must not hold anything. Fix it.",
        [
            (
                "stock.py",
                "        for sku, qty in lines.items():\n            if qty > self.available(sku):\n"
                "                raise OutOfStock(sku)\n        held = self._held.setdefault(order_id, {})\n"
                "        for sku, qty in lines.items():\n            held[sku] = held.get(sku, 0) + qty\n",
                "        held = self._held.setdefault(order_id, {})\n        for sku, qty in lines.items():\n"
                "            if qty > self.available(sku):\n                raise OutOfStock(sku)\n"
                "            held[sku] = held.get(sku, 0) + qty\n",
            )
        ],
        """
import pytest
from orders import Shop
from stock import OutOfStock, Stock

PRICES = {"tea": [(1, 500)], "cup": [(1, 800)]}


def test_refused_order_holds_nothing():
    s = Shop(Stock({"tea": 20, "cup": 1}), PRICES)
    with pytest.raises(OutOfStock):
        s.place("o1", {"tea": 5, "cup": 2})
    assert s.stock.available("tea") == 20
    assert s.stock.available("cup") == 1
    assert "o1" not in s.orders


def test_earlier_hold_of_the_same_order_survives():
    stock = Stock({"tea": 5, "cup": 1})
    stock.hold("o1", {"tea": 2})
    with pytest.raises(OutOfStock):
        stock.hold("o1", {"tea": 1, "cup": 9})
    assert stock.available("tea") == 3
    stock.hold("o1", {"tea": 1})
    assert stock.available("tea") == 2
""",
    ),
    bug(
        "web-wrong-405",
        "web",
        "We have the routes `GET /users/me` and `POST /users/{name}`. `POST /users/me` answers 405, but the second route "
        "should handle it. 405 is only right when no route that fits the path accepts the method. Fix it.",
        [
            (
                "router.py",
                "            if route.method == request.method:\n                return route.handler(request, **params)\n"
                "            allowed.add(route.method)\n",
                "            allowed |= {r.method for r in self.routes if r.rank == route.rank and r.match(request.path) is not None}\n"
                "            if route.method == request.method:\n                return route.handler(request, **params)\n"
                "            if request.method not in allowed:\n                break\n",
            )
        ],
        """
from messages import Request, Response
from router import Router


def ok(name):
    return lambda request, **params: Response(200, (name, params))


def router():
    r = Router()
    r.add("GET", "/users/me", ok("me"))
    r.add("POST", "/users/{name}", ok("post"))
    r.add("DELETE", "/users/{id:int}", ok("delete"))
    r.add("GET", "/users/{name}", ok("get"))
    return r


def test_less_specific_route_answers():
    r = router()
    assert r.handle(Request.make("POST", "/users/me")).body == ("post", {"name": "me"})
    assert r.handle(Request.make("GET", "/users/7")).body == ("get", {"name": "7"})


def test_specific_route_still_wins():
    assert router().handle(Request.make("GET", "/users/me")).body == ("me", {})


def test_405_lists_every_method():
    answer = router().handle(Request.make("PATCH", "/users/7"))
    assert (answer.status, answer.headers["Allow"]) == (405, "DELETE, GET, POST")
    answer = router().handle(Request.make("DELETE", "/users/me"))
    assert (answer.status, answer.headers["Allow"]) == (405, "GET, POST")
""",
    ),
    # -------------------------------------------------------------- features (6)
    Task(
        "ledger-void",
        "ledger",
        "feature",
        """Add a way to cancel a transaction.

- `Ledger.post` returns the number of the transaction: 1 for the first, then 2, 3 and so on.
- `Entry` gets a new last field `txn` (int, default 0) with that number.
- `Ledger.void(txn, day)` posts a new transaction on `day` that reverses every entry of `txn`, with the memo `void 3` (for transaction 3), and returns the new number.
- `void` raises `KeyError` for a number that does not exist, and `ValueError` when the transaction was already voided or is itself a void.
- `store.save` and `store.load` keep all of this: after a load, numbering continues where it stopped, and voided transactions still cannot be voided again. Files saved before this change have no `txn` column and must still load, with 0 as the number of every entry. After loading such a file, new transactions start at 1.""",
        (
            ("book.py", '    memo: str = ""\n', '    memo: str = ""\n    txn: int = 0\n'),
            (
                "book.py",
                "        self._entries.extend(Entry(day, a, c, memo) for a, c in moves.items() if c)\n",
                "        self._last += 1\n"
                "        self._entries.extend(Entry(day, a, c, memo, self._last) for a, c in moves.items() if c)\n"
                "        return self._last\n\n"
                "    def void(self, txn, day):\n"
                "        entries = [e for e in self._entries if e.txn == txn and txn > 0]\n"
                "        if not entries:\n            raise KeyError(txn)\n"
                "        if txn in self._voids or txn in self._voids.values():\n"
                '            raise ValueError(f"transaction {txn} is a void or already voided")\n'
                "        moves = {}\n        for e in entries:\n            moves[e.account] = moves.get(e.account, 0) - e.cents\n"
                '        number = self.post(day, moves, f"void {txn}")\n'
                "        self._voids[txn] = number\n        return number\n",
            ),
            ("book.py", "        self._entries = []\n", "        self._entries = []\n        self._last = 0\n        self._voids = {}  # voided number -> number of the void\n"),
            ("store.py", '"cents", "memo"]', '"cents", "memo", "txn", "voids"]'),
            ("store.py", "        for e in ledger.entries():\n", "        voids = {new: old for old, new in ledger._voids.items()}\n        for e in ledger.entries():\n"),
            ("store.py", "e.cents, e.memo])", 'e.cents, e.memo, e.txn, voids.get(e.txn, "")])'),
            (
                "store.py",
                '            ledger._entries.append(Entry(date.fromisoformat(row["day"]), row["account"], int(row["cents"]), row["memo"]))\n',
                '            txn = int(row.get("txn") or 0)\n'
                '            ledger._entries.append(Entry(date.fromisoformat(row["day"]), row["account"], int(row["cents"]), row["memo"], txn))\n'
                "            ledger._last = max(ledger._last, txn)\n"
                '            if row.get("voids"):\n                ledger._voids[int(row["voids"])] = txn\n',
            ),
        ),
        """
from datetime import date
import pytest
from book import Entry, Ledger
from store import load, save

D = date(2026, 1, 2)


def book():
    b = Ledger()
    assert b.post(D, {"a": 5, "b": -5}, "one") == 1
    assert b.post(D, {"a": 7, "c": -7}, "two") == 2
    return b


def test_numbers():
    assert [e.txn for e in book().entries()] == [1, 1, 2, 2]
    assert Entry(D, "a", 1).txn == 0


def test_void():
    b = book()
    assert b.void(1, date(2026, 2, 1)) == 3
    assert (b.balance("a"), b.balance("b"), b.balance("c")) == (7, 0, -7)
    assert b.balance("a", on=D) == 12
    assert {(e.day, e.memo, e.txn) for e in b.entries(start=date(2026, 2, 1))} == {(date(2026, 2, 1), "void 1", 3)}


def test_refusals():
    b = book()
    new = b.void(1, D)
    for txn in (1, new):
        with pytest.raises(ValueError):
            b.void(txn, D)
    for txn in (0, 9):
        with pytest.raises(KeyError):
            b.void(txn, D)
    assert len(b.entries()) == 6


def test_store(tmp_path):
    b = book()
    b.void(2, D)
    save(b, tmp_path / "b.csv")
    again = load(tmp_path / "b.csv")
    assert again.entries() == b.entries()
    with pytest.raises(ValueError):
        again.void(2, D)
    with pytest.raises(ValueError):
        again.void(3, D)
    assert again.post(D, {"a": 1, "b": -1}) == 4
    assert again.void(1, D) == 5


def test_old_file(tmp_path):
    path = tmp_path / "old.csv"
    path.write_text("day,account,cents,memo\\n2026-01-02,a,5,x\\n2026-01-02,b,-5,x\\n", encoding="utf-8")
    b = load(path)
    assert b.entries() == [Entry(D, "a", 5, "x"), Entry(D, "b", -5, "x")]
    with pytest.raises(KeyError):
        b.void(0, D)
    assert b.post(D, {"a": 1, "b": -1}) == 1
""",
    ),
    Task(
        "jobs-only",
        "jobs",
        "feature",
        """`Runner.run` should be able to run a part of the jobs: `run(only=["deploy"])` runs the named jobs and everything they need, directly or indirectly, and nothing else. Jobs that do not run are not in the results.

- `only` takes any iterable of job names. Without it (or with None) every job runs, as today. An empty list runs nothing and returns {}.
- A name that is not a job raises `KeyError` before anything runs.
- A cycle or an unknown need elsewhere in the graph still raises, also when the chosen jobs do not touch it.""",
        (
            (
                "runner.py",
                '    def run(self):\n        """Run every job once its needs are ok. Returns {job: Result} in run order."""\n        results = {}\n        for job in order(self.deps):\n',
                '    def run(self, only=None):\n        """Run every job once its needs are ok. Returns {job: Result} in run order.\n\n'
                '        `only` limits the run to the named jobs and everything they need.\n        """\n        results = {}\n'
                "        jobs = order(self.deps)\n        if only is not None:\n            wanted, todo = set(), list(only)\n"
                "            while todo:\n                job = todo.pop()\n                if job not in self.deps:\n                    raise KeyError(job)\n"
                "                if job not in wanted:\n                    wanted.add(job)\n                    todo.extend(self.deps[job])\n"
                "            jobs = [job for job in jobs if job in wanted]\n        for job in jobs:\n",
            ),
        ),
        """
import pytest
from clock import FakeClock
from graph import CycleError
from runner import Runner

DEPS = {"build": [], "lint": [], "test": ["build"], "deploy": ["test"], "docs": ["build"]}


def run(only, deps=DEPS):
    ran = []
    r = Runner(deps, {j: (lambda j=j: ran.append(j)) for j in deps}, clock=FakeClock())
    results = r.run() if only == "all" else r.run(only=only)
    assert list(results) == ran
    return ran


def test_named_jobs_and_their_needs():
    assert run(["deploy"]) == ["build", "test", "deploy"]
    assert run(["docs", "lint"]) == ["build", "docs", "lint"]
    assert run(j for j in ["lint"]) == ["lint"]


def test_everything_and_nothing():
    assert len(run("all")) == len(run(None)) == 5
    assert run([]) == []


def test_errors_before_anything_runs():
    ran = []
    r = Runner(DEPS, {j: (lambda j=j: ran.append(j)) for j in DEPS}, clock=FakeClock())
    with pytest.raises(KeyError):
        r.run(only=["lint", "nope"])
    assert ran == []
    with pytest.raises(CycleError):
        run(["build"], {"build": [], "x": ["y"], "y": ["x"]})
    with pytest.raises(KeyError):
        run(["build"], {"build": [], "x": ["gone"]})
""",
    ),
    Task(
        "jobs-resume",
        "jobs",
        "feature",
        """Let a run continue after a failure without repeating finished work: `run(state=path)`.

- After every job that ends `ok`, its name is saved in the JSON file at `path`, so nothing is lost if the program is killed later in the run. The file holds `{"done": [...]}` with the names in the order they finished.
- When the file exists at the start of a run, jobs listed in it are not run again. Their result has the new status `cached`, with 0 attempts, and jobs that need them may run.
- When every job of the run ended `ok` or `cached`, the file is deleted, so the next run starts from the beginning.
- Names in the file that are no longer jobs are ignored.
- Without `state` nothing is read or written.
- `text_report` and `markdown_report` count cached jobs. Only when there is at least one, `, 2 cached` (for 2) follows the skipped count, for example `3 ok, 0 failed, 0 skipped, 2 cached in 4.0s`. A cached job is never the slowest.""",
        (
            ("runner.py", "from dataclasses import dataclass\n", "import json\nimport os\nfrom dataclasses import dataclass\n"),
            ("runner.py", "# ok, failed or skipped", "# ok, failed, skipped or cached"),
            (
                "runner.py",
                '    def run(self):\n        """Run every job once its needs are ok. Returns {job: Result} in run order."""\n        results = {}\n        for job in order(self.deps):\n'
                '            if any(results[need].status != "ok" for need in self.deps[job]):\n                results[job] = Result("skipped")\n'
                "            else:\n                results[job] = self._attempt(job)\n        return results\n",
                '    def run(self, state=None):\n        """Run every job once its needs are ok. Returns {job: Result} in run order.\n\n'
                '        `state` is a file that remembers finished jobs until a whole run succeeds.\n        """\n        results = {}\n'
                "        done = self._load(state)\n        for job in order(self.deps):\n            if job in done:\n"
                '                results[job] = Result("cached")\n'
                '            elif any(results[need].status not in ("ok", "cached") for need in self.deps[job]):\n'
                '                results[job] = Result("skipped")\n            else:\n                results[job] = self._attempt(job)\n'
                '                if state is not None and results[job].status == "ok":\n                    done.append(job)\n'
                '                    with open(state, "w", encoding="utf-8") as f:\n                        json.dump({"done": done}, f)\n'
                '        if state is not None and os.path.exists(state) and all(r.status in ("ok", "cached") for r in results.values()):\n'
                "            os.remove(state)\n        return results\n\n"
                "    def _load(self, state):\n        if state is None or not os.path.exists(state):\n            return []\n"
                '        with open(state, encoding="utf-8") as f:\n            return [job for job in json.load(f)["done"] if job in self.deps]\n',
            ),
            (
                "report.py",
                "def text_report(results):\n    counts = {\"ok\": 0, \"failed\": 0, \"skipped\": 0}\n    total = 0.0\n    slowest = None\n    for job, r in results.items():\n        counts[r.status] += 1\n        total += r.seconds\n        if r.status != \"skipped\" and",
                "def text_report(results):\n    counts = {\"ok\": 0, \"failed\": 0, \"skipped\": 0, \"cached\": 0}\n    total = 0.0\n    slowest = None\n    for job, r in results.items():\n        counts[r.status] += 1\n        total += r.seconds\n        if r.status not in (\"skipped\", \"cached\") and",
            ),
            (
                "report.py",
                "def markdown_report(results):\n    counts = {\"ok\": 0, \"failed\": 0, \"skipped\": 0}\n    total = 0.0\n    slowest = None\n    for job, r in results.items():\n        counts[r.status] += 1\n        total += r.seconds\n        if r.status != \"skipped\" and",
                "def markdown_report(results):\n    counts = {\"ok\": 0, \"failed\": 0, \"skipped\": 0, \"cached\": 0}\n    total = 0.0\n    slowest = None\n    for job, r in results.items():\n        counts[r.status] += 1\n        total += r.seconds\n        if r.status not in (\"skipped\", \"cached\") and",
            ),
            (
                "report.py",
                "    lines.append(f\"{counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} skipped in {total:.1f}s\")\n",
                "    cached = f\", {counts['cached']} cached\" if counts[\"cached\"] else \"\"\n"
                "    lines.append(f\"{counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} skipped{cached} in {total:.1f}s\")\n",
            ),
            (
                "report.py",
                "    lines.append(f\"**{counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} skipped** in {total:.1f}s\")\n",
                "    cached = f\", {counts['cached']} cached\" if counts[\"cached\"] else \"\"\n"
                "    lines.append(f\"**{counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} skipped{cached}** in {total:.1f}s\")\n",
            ),
        ),
        """
import json
import pytest
from clock import FakeClock
from report import markdown_report, text_report
from runner import Result, Runner

DEPS = {"a": [], "b": ["a"], "c": ["b"], "d": []}


def runner(ran, broken=()):
    def action(job):
        def go():
            ran.append(job)
            if job in broken:
                raise RuntimeError("x")
        return go
    return Runner(DEPS, {j: action(j) for j in DEPS}, clock=FakeClock())


def test_resume(tmp_path):
    path = tmp_path / "s.json"
    first, second = [], []
    r1 = runner(first, broken={"b"}).run(state=path)
    assert first == ["a", "b", "d"]
    assert r1["c"].status == "skipped"
    assert json.loads(path.read_text()) == {"done": ["a", "d"]}
    r2 = runner(second).run(state=path)
    assert second == ["b", "c"]
    assert {j: (r.status, r.attempts) for j, r in r2.items()} == {
        "a": ("cached", 0), "b": ("ok", 1), "c": ("ok", 1), "d": ("cached", 0)}
    assert not path.exists()


def test_saved_after_every_job(tmp_path):
    path = tmp_path / "s.json"
    seen = []

    def look():
        seen.append(json.loads(path.read_text())["done"] if path.exists() else [])

    def killed():
        look()
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        Runner(DEPS, {"a": look, "b": look, "c": killed, "d": look}, clock=FakeClock()).run(state=path)
    assert seen == [[], ["a"], ["a", "b"]]
    assert json.loads(path.read_text()) == {"done": ["a", "b"]}


def test_unknown_names_and_no_state(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"done": ["gone", "a"]}))
    ran = []
    assert runner(ran).run(state=path)["a"].status == "cached"
    assert ran == ["b", "c", "d"]
    ran = []
    runner(ran).run()
    assert ran == ["a", "b", "c", "d"]
    assert list(tmp_path.iterdir()) == []


def test_reports():
    results = {"a": Result("cached"), "b": Result("ok", 1, 2.0)}
    assert text_report(results).endswith("1 ok, 0 failed, 0 skipped, 1 cached in 2.0s\\nslowest: b")
    assert "1 ok, 0 failed, 0 skipped, 1 cached" in markdown_report(results)
    assert "slowest" not in text_report({"a": Result("cached")}).lower()
    assert "slowest" not in markdown_report({"a": Result("cached")}).lower()
    assert "cached" not in text_report({"b": Result("ok", 1, 2.0)})
""",
    ),
    Task(
        "search-prefix",
        "search",
        "feature",
        """Support prefix search: `gard*` finds every document with a word that starts with `gard`.

- It works on the indexed words. The part before the `*` is lower-cased but not stemmed, so `boxes*` finds nothing when only `box` is indexed.
- A prefix can be excluded (`-gard*`) and be one side of an `OR`.
- A prefix needs at least 2 letters or digits. `*`, `g*` and words with a `*` elsewhere are read as they are today. Inside quotes a `*` has no meaning, as today.
- A document counts once in the ranking weight of a prefix, however many different words match; its count is the number of all matching words in it.""",
        (
            (
                "query.py",
                "        phrase = tuple(tokens(quoted or word))\n",
                '        prefix = re.fullmatch(r"([a-z0-9]{2,})\\*", word.lower())\n'
                "        phrase = Prefix(prefix[1]) if prefix else tuple(tokens(quoted or word))\n",
            ),
            ("query.py", "@dataclass\nclass Query:", "class Prefix(str):\n    \"\"\"Stands in for a phrase: any word that starts with it.\"\"\"\n\n\n@dataclass\nclass Query:"),
            ("engine.py", "from query import parse\n", "from query import Prefix, parse\n"),
            (
                "engine.py",
                "    first, *rest = phrase\n    found = {}\n",
                "    found = {}\n    if isinstance(phrase, Prefix):\n        for word in index.words(phrase):\n"
                "            for doc, positions in index.positions(word).items():\n                found[doc] = found.get(doc, 0) + len(positions)\n"
                "        return found\n    first, *rest = phrase\n",
            ),
            (
                "index.py",
                "    def add(self, doc, text):\n",
                '    def words(self, prefix):\n        return [w for w in self._postings if w.startswith(prefix)]\n\n    def add(self, doc, text):\n',
            ),
        ),
        """
from engine import search
from index import Index


def index():
    i = Index()
    i.add("a", "The garden gate")
    i.add("b", "A gardener with boxes and gardening gloves in the garden")
    i.add("c", "guard dog")
    i.add("d", "a box")
    return i


def test_prefix():
    i = index()
    assert set(search(i, "gard*")) == {"a", "b"}
    assert search(i, "GARD* gate") == ["a"]
    assert search(i, "gardening*") == ["b"]
    assert search(i, "zz*") == []


def test_not_stemmed():
    assert search(index(), "boxes*") == []
    assert set(search(index(), "bo*")) == {"b", "d"}


def test_exclude_and_or():
    i = index()
    assert search(i, "box -gard*") == ["d"]
    assert set(search(i, "gard* OR dog")) == {"a", "b", "c"}
    assert set(search(i, "dog OR gate*")) == {"a", "c"}


def test_read_as_before():
    i = index()
    assert search(i, "g*") == []
    assert search(i, "*") == []
    assert search(i, '"gard*"') == []
    assert search(i, "*gate") == ["a"]


def test_more_matches_rank_higher():
    i = Index()
    i.add("a", "plan and other words")
    i.add("b", "plan planner planning")
    i.add("c", "nothing here")
    assert search(i, "plan*") == ["b", "a"]
""",
    ),
    Task(
        "shop-coupon",
        "shop",
        "feature",
        """Add coupons.

In pricing.py, a frozen dataclass `Coupon(code, percent, minimum=0, max_discount=None, last_day=None)` with a method `discount(total, day)`:
- it returns the cents taken off a total: `percent` of it, half a cent rounded up, but never more than `max_discount` when that is set
- it raises `CouponError` (new, a `ValueError`) when `total` is below `minimum`, or when `day` is after `last_day` (the last day itself is still valid)

In orders.py:
- `Shop` takes an optional last argument `coupons`, an iterable of `Coupon`
- `place(order_id, lines, coupon=None, day=None)` takes the code of a coupon, in any letter case, and applies it to the total after offers. An unknown code raises `CouponError`.
- each code works for one order only. Cancelling that order makes the code usable again. A second use raises `CouponError`.
- an order that is refused for any reason (coupon, stock, existing id) changes nothing: no stock held, no coupon used
- the order remembers its `coupon` (the code as defined on the Coupon, or None) next to `lines`, `total` and `state`; `total` is the price after the coupon""",
        (
            (
                "pricing.py",
                "def subtotal(",
                "class CouponError(ValueError):\n    pass\n\n\n@dataclass(frozen=True)\nclass Coupon:\n    code: str\n    percent: int\n    minimum: int = 0\n"
                "    max_discount: int | None = None\n    last_day: date | None = None\n\n    def discount(self, total, day):\n        if total < self.minimum:\n"
                '            raise CouponError(f"{self.code} needs a total of {self.minimum}")\n        if self.last_day is not None and day > self.last_day:\n'
                '            raise CouponError(f"{self.code} has expired")\n        off = percent(total, self.percent)\n'
                "        return off if self.max_discount is None else min(off, self.max_discount)\n\n\ndef subtotal(",
            ),
            ("pricing.py", "from dataclasses import dataclass\n", "from dataclasses import dataclass\nfrom datetime import date\n"),
            ("orders.py", "from pricing import subtotal\n", "from datetime import date\n\nfrom pricing import CouponError, subtotal\n"),
            ("orders.py", "prices, offers=()):", "prices, offers=(), coupons=()):"),
            ("orders.py", "        self.orders = {}\n", "        self.orders = {}\n        self.coupons = {c.code.lower(): c for c in coupons}\n        self._used = set()\n"),
            ("orders.py", "def place(self, order_id, lines):", "def place(self, order_id, lines, coupon=None, day=None):"),
            (
                "orders.py",
                '        self.stock.hold(order_id, lines)\n        self.orders[order_id] = {"lines": dict(lines), "total": total, "state": "placed"}\n',
                "        code = None\n        if coupon is not None:\n            found = self.coupons.get(coupon.lower())\n            if found is None or found.code in self._used:\n"
                '                raise CouponError(f"{coupon} is unknown or already used")\n            total -= found.discount(total, day or date.today())\n            code = found.code\n'
                "        self.stock.hold(order_id, lines)\n        if code:\n            self._used.add(code)\n"
                '        self.orders[order_id] = {"lines": dict(lines), "total": total, "state": "placed", "coupon": code}\n',
            ),
            ("orders.py", "        self.stock.release(order_id)\n", '        self.stock.release(order_id)\n        self._used.discard(self.orders[order_id]["coupon"])\n'),
        ),
        """
from datetime import date
import pytest
from orders import Shop, WrongState
from pricing import BuyGetFree, Coupon, CouponError
from stock import OutOfStock, Stock

D = date(2026, 6, 30)
PRICES = {"tea": [(1, 500)], "cup": [(1, 805)]}


def shop():
    return Shop(Stock({"tea": 20, "cup": 6}), PRICES, [BuyGetFree("cup", 2)], [
        Coupon("June10", 10, minimum=1000, last_day=D), Coupon("BIG", 50, max_discount=300)])


def test_discount():
    assert Coupon("x", 10).discount(805, D) == 81
    assert Coupon("x", 50, max_discount=300).discount(1000, D) == 300
    assert Coupon("x", 10, minimum=1000, last_day=D).discount(1000, D) == 100
    with pytest.raises(CouponError):
        Coupon("x", 10, minimum=1000).discount(999, D)
    with pytest.raises(CouponError):
        Coupon("x", 10, last_day=D).discount(999, date(2026, 7, 1))
    assert issubclass(CouponError, ValueError)


def test_place():
    s = shop()
    assert s.place("o1", {"cup": 3}, coupon="JUNE10", day=D) == 1610 - 161
    assert s.orders["o1"] == {"lines": {"cup": 3}, "total": 1449, "state": "placed", "coupon": "June10"}
    s.place("o2", {"tea": 1})
    assert s.orders["o2"]["coupon"] is None
    assert s.place("o3", {"tea": 2}, coupon="big") == 700


def test_one_order_per_code():
    s = shop()
    s.place("o1", {"tea": 2}, coupon="big", day=D)
    with pytest.raises(CouponError):
        s.place("o2", {"tea": 2}, coupon="BIG", day=D)
    s.cancel("o1")
    s.place("o3", {"tea": 2}, coupon="BIG", day=D)
    s.ship("o3")
    with pytest.raises(CouponError):
        s.place("o4", {"tea": 2}, coupon="BIG", day=D)


def test_refused_order_changes_nothing():
    s = shop()
    with pytest.raises(CouponError):
        s.place("o1", {"tea": 2}, coupon="nope", day=D)
    with pytest.raises(CouponError):
        s.place("o1", {"tea": 1}, coupon="June10", day=D)
    with pytest.raises(OutOfStock):
        s.place("o1", {"tea": 99}, coupon="BIG", day=D)
    assert s.stock.available("tea") == 20 and s.orders == {}
    s.place("o1", {"tea": 2}, coupon="BIG", day=D)
    with pytest.raises(WrongState):
        s.place("o1", {"tea": 2}, coupon="June10", day=D)
    assert s.place("o2", {"tea": 2}, coupon="June10", day=D) == 900
""",
    ),
    Task(
        "web-rest-of-path",
        "web",
        "feature",
        """Add a `path` converter to the router: `/files/{name:path}` matches the rest of the path, slashes included, so `/files/docs/a.txt` calls the handler with `name="docs/a.txt"`.

- It matches at least one character, and it may only be the last part of a pattern. `Router.add` raises `ValueError` for a pattern with parts after it.
- Every other kind of route is more specific, wherever it was added: with `/files/{name:path}`, `/files/{id:int}/info` and `/files/readme`, the last two win when they fit.
- Between two `path` routes the one with more parts before it wins: `/a/b/{rest:path}` before `/a/{rest:path}`.
- 404, 405 and the Allow header work as for other routes.""",
        (
            ("router.py", '"int": (r"[0-9]+", int)}', '"int": (r"[0-9]+", int), "path": (r".+", str)}'),
            (
                "router.py",
                '        for part in pattern.strip("/").split("/"):\n',
                '        parts = pattern.strip("/").split("/")\n        for part in parts:\n',
            ),
            (
                "router.py",
                '                kind = m[2] or "str"\n',
                '                kind = m[2] or "str"\n                if kind == "path" and part is not parts[-1]:\n'
                '                    raise ValueError(f"nothing may follow a path parameter: {pattern}")\n',
            ),
            ("router.py", '{"int": 1, "str": 2}[kind]', '{"int": 1, "str": 2, "path": 3}[kind]'),
        ),
        """
import pytest
from messages import Request, Response
from router import Router


def ok(name):
    return lambda request, **params: Response(200, (name, params))


def get(r, path, method="GET"):
    return r.handle(Request.make(method, path))


def router():
    r = Router()
    r.add("GET", "/files/{name:path}", ok("file"))
    r.add("GET", "/files/{id:int}/info", ok("info"))
    r.add("GET", "/files/readme", ok("readme"))
    r.add("GET", "/a/{rest:path}", ok("short"))
    r.add("GET", "/a/b/{rest:path}", ok("long"))
    r.add("GET", "/a/{x}/{y}", ok("two"))
    return r


def test_rest_of_the_path():
    r = router()
    assert get(r, "/files/docs/a.txt").body == ("file", {"name": "docs/a.txt"})
    assert get(r, "/files/one").body == ("file", {"name": "one"})
    assert get(r, "/files").status == 404
    assert get(r, "/files/").status == 404


def test_more_specific_routes_win():
    r = router()
    assert get(r, "/files/7/info").body == ("info", {"id": 7})
    assert get(r, "/files/x/info").body == ("file", {"name": "x/info"})
    assert get(r, "/files/readme").body == ("readme", {})
    assert get(r, "/a/c/d").body == ("two", {"x": "c", "y": "d"})
    assert get(r, "/a/b/c/d").body == ("long", {"rest": "c/d"})
    assert get(r, "/a/c/d/e").body == ("short", {"rest": "c/d/e"})


def test_405():
    answer = get(router(), "/files/docs/a.txt", "POST")
    assert (answer.status, answer.headers["Allow"]) == (405, "GET")


def test_only_at_the_end():
    with pytest.raises(ValueError):
        Router().add("GET", "/x/{rest:path}/edit", ok("no"))
""",
    ),
    # ------------------------------------------------------------- refactors (3)
    Task(
        "jobs-one-summary",
        "jobs",
        "refactor",
        "`text_report` and `markdown_report` in report.py compute the same numbers with copied code. Move that into one "
        "function `summarise(results)` in report.py that returns a tuple `(counts, total, slowest)`, and use it in both. "
        "`counts` is the dict they use today, `slowest` is a job name or None. The reports must not change.",
        (
            (
                "report.py",
                "def text_report(results):\n    counts = {\"ok\": 0, \"failed\": 0, \"skipped\": 0}\n    total = 0.0\n    slowest = None\n    for job, r in results.items():\n        counts[r.status] += 1\n        total += r.seconds\n        if r.status != \"skipped\" and (slowest is None or r.seconds > results[slowest].seconds):\n            slowest = job\n    lines = []\n",
                "def summarise(results):\n    counts = {\"ok\": 0, \"failed\": 0, \"skipped\": 0}\n    total = 0.0\n    slowest = None\n    for job, r in results.items():\n        counts[r.status] += 1\n        total += r.seconds\n        if r.status != \"skipped\" and (slowest is None or r.seconds > results[slowest].seconds):\n            slowest = job\n    return counts, total, slowest\n\n\ndef text_report(results):\n    counts, total, slowest = summarise(results)\n    lines = []\n",
            ),
            (
                "report.py",
                "def markdown_report(results):\n    counts = {\"ok\": 0, \"failed\": 0, \"skipped\": 0}\n    total = 0.0\n    slowest = None\n    for job, r in results.items():\n        counts[r.status] += 1\n        total += r.seconds\n        if r.status != \"skipped\" and (slowest is None or r.seconds > results[slowest].seconds):\n            slowest = job\n",
                "def markdown_report(results):\n    counts, total, slowest = summarise(results)\n",
            ),
        ),
        """
import report
from report import markdown_report, summarise, text_report
from runner import Result

R = {"a": Result("ok", 1, 2.0), "b": Result("failed", 2, 2.0, "boom"), "c": Result("skipped"), "d": Result("ok", 1, 0.5)}


def test_summary():
    assert summarise(R) == ({"ok": 2, "failed": 1, "skipped": 1}, 4.5, "a")
    assert summarise({"c": Result("skipped")}) == ({"ok": 0, "failed": 0, "skipped": 1}, 0.0, None)


def test_reports_did_not_change():
    assert text_report(R) == (
        "a: ok\\nb: failed (boom)\\nc: skipped\\nd: ok\\n2 ok, 1 failed, 1 skipped in 4.5s\\nslowest: a")
    assert markdown_report(R) == (
        "| Job | Status | Error |\\n|---|---|---|\\n| a | ok |  |\\n| b | failed | boom |\\n| c | skipped |  |\\n| d | ok |  |\\n\\n"
        "**2 ok, 1 failed, 1 skipped** in 4.5s\\nSlowest: `a`")
    assert text_report({}) == "0 ok, 0 failed, 0 skipped in 0.0s"


def test_both_use_it(monkeypatch):
    monkeypatch.setattr(report, "summarise", lambda results: ({"ok": 7, "failed": 8, "skipped": 9}, 1.0, "zz"))
    assert text_report(R).endswith("7 ok, 8 failed, 9 skipped in 1.0s\\nslowest: zz")
    assert markdown_report(R).endswith("**7 ok, 8 failed, 9 skipped** in 1.0s\\nSlowest: `zz`")
""",
    ),
    Task(
        "search-private-store",
        "search",
        "refactor",
        "store.py reads and writes the private attributes of `Index`. Give `Index` a method `to_dict()` and a class method "
        "`from_dict(data)`, and use them in store.py so that it no longer touches any name starting with an underscore. "
        "The dict has the keys `docs` and `postings`; the version check stays in store.py. The file format must not change, "
        "and changing the dict or the loaded data later must not change the index.",
        (
            (
                "index.py",
                "    def __len__(self):\n",
                "    def to_dict(self):\n        return copy.deepcopy({\"docs\": self._docs, \"postings\": self._postings})\n\n"
                "    @classmethod\n    def from_dict(cls, data):\n        index = cls()\n        index._docs = copy.deepcopy(data[\"docs\"])\n"
                "        index._postings = copy.deepcopy(data[\"postings\"])\n        return index\n\n    def __len__(self):\n",
            ),
            ("index.py", "from tokens import tokens\n", "import copy\n\nfrom tokens import tokens\n"),
            ("store.py", '{"version": 1, "docs": index._docs, "postings": index._postings}', '{"version": 1, **index.to_dict()}'),
            (
                "store.py",
                '    index = Index()\n    index._docs = data["docs"]\n    index._postings = data["postings"]\n    return index\n',
                "    return Index.from_dict(data)\n",
            ),
        ),
        """
import ast
import json
import pathlib
import pytest
from engine import search
from index import Index
from store import load, save


def index():
    i = Index()
    i.add("a", "red car")
    i.add("b", "blue car car")
    return i


FILE = {"version": 1, "docs": {"a": "red car", "b": "blue car car"},
        "postings": {"red": {"a": [0]}, "car": {"a": [1], "b": [1, 2]}, "blue": {"b": [0]}}}


def test_same_file(tmp_path):
    save(index(), tmp_path / "i.json")
    assert (tmp_path / "i.json").read_text(encoding="utf-8") == json.dumps(FILE, sort_keys=True)
    again = load(tmp_path / "i.json")
    assert search(again, "car") == search(index(), "car")
    again.add("a", "green")
    assert search(again, "red") == []


def test_version(tmp_path):
    (tmp_path / "i.json").write_text(json.dumps({**FILE, "version": 2}))
    with pytest.raises(ValueError):
        load(tmp_path / "i.json")


def test_dict_is_a_copy():
    i = index()
    data = i.to_dict()
    assert set(data) == {"docs", "postings"}
    twin = Index.from_dict(data)
    data["docs"]["a"] = "x"
    data["postings"]["car"]["a"].append(9)
    data["postings"].pop("red")
    for one in (i, twin):
        assert one.text("a") == "red car"
        assert one.positions("car")["a"] == [1]
        assert search(one, "red") == ["a"]


def test_store_uses_no_private_names():
    tree = ast.parse(pathlib.Path("store.py").read_text(encoding="utf-8"))
    names = [n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)]
    text = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert not [n for n in names + text if n.startswith("_")]
""",
    ),
    Task(
        "web-one-pager",
        "web",
        "refactor",
        "The three methods in handlers.py repeat the code that reads and checks `page` and `size` and cuts out one page. "
        "Move it into a new module paging.py with one function `paginate(request, items, size=20)` that returns the finished "
        "`Response` for a list (200, or 400 with today's messages), where `size` is the default page size. Use it in all three "
        "methods. handlers.py must not read `request.query` any more. The answers must not change.",
        (
            (
                "paging.py",
                "",
                "from messages import Response\n\n\ndef paginate(request, items, size=20):\n"
                '    """One page of `items`, from ?page and ?size. `size` is the default page size."""\n    try:\n'
                '        page = int(request.query.get("page", "1"))\n        size = int(request.query.get("size", size))\n    except ValueError:\n'
                '        return Response(400, "page and size must be numbers")\n    if page < 1:\n        return Response(400, "page starts at 1")\n'
                '    if not 1 <= size <= 100:\n        return Response(400, "size must be 1 to 100")\n    start = (page - 1) * size\n'
                '    return Response(200, {"items": items[start : start + size], "total": len(items)})\n',
            ),
            (
                "handlers.py",
                '    def list_users(self, request):\n        try:\n            page = int(request.query.get("page", "1"))\n            size = int(request.query.get("size", "20"))\n        except ValueError:\n            return Response(400, "page and size must be numbers")\n        if page < 1:\n            return Response(400, "page starts at 1")\n        if not 1 <= size <= 100:\n            return Response(400, "size must be 1 to 100")\n        start = (page - 1) * size\n        return Response(200, {"items": self.users[start : start + size], "total": len(self.users)})\n',
                "    def list_users(self, request):\n        return paginate(request, self.users)\n",
            ),
            (
                "handlers.py",
                '    def list_posts(self, request, user=None):\n        try:\n            page = int(request.query.get("page", "1"))\n            size = int(request.query.get("size", "20"))\n        except ValueError:\n            return Response(400, "page and size must be numbers")\n        if page < 1:\n            return Response(400, "page starts at 1")\n        if not 1 <= size <= 100:\n            return Response(400, "size must be 1 to 100")\n        posts = [p for p in self.posts if user is None or p["user"] == user]\n        start = (page - 1) * size\n        return Response(200, {"items": posts[start : start + size], "total": len(posts)})\n',
                '    def list_posts(self, request, user=None):\n        return paginate(request, [p for p in self.posts if user is None or p["user"] == user])\n',
            ),
            (
                "handlers.py",
                '    def list_tags(self, request):\n        try:\n            page = int(request.query.get("page", "1"))\n            size = int(request.query.get("size", "50"))\n        except ValueError:\n            return Response(400, "page and size must be numbers")\n        if page < 1:\n            return Response(400, "page starts at 1")\n        if not 1 <= size <= 100:\n            return Response(400, "size must be 1 to 100")\n        tags = sorted(self.tags)\n        start = (page - 1) * size\n        return Response(200, {"items": tags[start : start + size], "total": len(tags)})\n',
                "    def list_tags(self, request):\n        return paginate(request, sorted(self.tags), size=50)\n",
            ),
            ("handlers.py", "from messages import Response\n", "from paging import paginate\n"),
        ),
        """
import ast
import pathlib
from handlers import Api
from messages import Request, Response
from paging import paginate

API = Api([f"u{i}" for i in range(130)], [{"id": i, "user": "ann" if i % 2 else "bob"} for i in range(50)], {f"t{i:03}" for i in range(60)})


def get(handler, qs="", **kw):
    return handler(Request.make("GET", "/x?" + qs), **kw)


def test_pages():
    assert get(API.list_users).body == {"items": [f"u{i}" for i in range(20)], "total": 130}
    assert get(API.list_users, "page=2&size=100").body["items"] == [f"u{i}" for i in range(100, 130)]
    assert get(API.list_users, "page=99").body == {"items": [], "total": 130}
    body = get(API.list_posts, "size=3&page=2", user="ann").body
    assert ([p["id"] for p in body["items"]], body["total"]) == ([7, 9, 11], 25)
    assert get(API.list_posts).body["total"] == 50
    body = get(API.list_tags).body
    assert (body["items"][0], len(body["items"]), body["total"]) == ("t000", 50, 60)


def test_errors():
    for handler in (API.list_users, API.list_posts, API.list_tags):
        for qs, text in [("page=x", "page and size must be numbers"), ("size=", "page and size must be numbers"),
                         ("page=0", "page starts at 1"), ("size=0", "size must be 1 to 100"), ("size=101", "size must be 1 to 100")]:
            assert get(handler, qs) == Response(400, text)


def test_paginate():
    assert paginate(Request.make("GET", "/x"), [1, 2, 3], size=2) == Response(200, {"items": [1, 2], "total": 3})


def test_handlers_do_not_read_the_query():
    tree = ast.parse(pathlib.Path("handlers.py").read_text(encoding="utf-8"))
    assert "query" not in {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
""",
    ),
    # ------------------------------------------------------- write the tests (3)
    Task(
        "ledger-test-split",
        "ledger",
        "tests",
        "`split` in money.py has no tests. Write them in tests/test_split.py, covering everything its docstring promises. "
        "Do not change any other file.",
        (
            (
                "tests/test_split.py",
                "",
                "import pytest\nfrom money import split\n\n\ndef test_split():\n    assert split(100, [1, 1, 1]) == [34, 33, 33]\n    assert split(200, [1, 1, 1]) == [67, 67, 66]\n    assert split(100, [1, 2]) == [33, 67]\n"
                "    assert split(10, [1, 0, 3]) == [3, 0, 7]\n    assert split(100, [1, 2, 3]) == [17, 33, 50]\n    assert split(-100, [1, 1, 1]) == [-34, -33, -33]\n"
                "    assert split(0, [2, 1]) == [0, 0]\n\n\n@pytest.mark.parametrize(\"weights\", [[], [1, -1, 5], [0, 0]])\ndef test_bad_weights(weights):\n    with pytest.raises(ValueError):\n        split(100, weights)\n",
            ),
        ),
        test_file="tests/test_split.py",
        mutants=(
            (("money.py", "        parts[i] += 1\n    return [sign", "        pass\n    return [sign"),),  # leftover cents are lost
            (("money.py", "key=lambda i: (-shares[i][1], i)", "key=lambda i: i"),),  # leftover goes to the first, not the largest remainder
            (("money.py", "key=lambda i: (-shares[i][1], i)", "key=lambda i: (-shares[i][1], -i)"),),  # ties go to the last
            (("money.py", "[sign * p for p in parts]", "parts"),),  # sign is lost
            (("money.py", "not weights or min(weights) < 0 or sum(weights) == 0", "not weights or sum(weights) == 0"),),  # negative weights pass
            (("money.py", "not weights or min(weights) < 0 or sum(weights) == 0", "not weights or min(weights) < 0"),),  # zero weights fail differently
        ),
    ),
    Task(
        "shop-test-tiers",
        "shop",
        "tests",
        "`tier_price` in pricing.py has no tests of its own. Write them in tests/test_tier_price.py, covering everything its "
        "docstring promises, including the edges. Do not change any other file.",
        (
            (
                "tests/test_tier_price.py",
                "",
                "import pytest\nfrom pricing import tier_price\n\nTIERS = [(10, 450), (2, 500), (50, 480)]\n\n\n"
                "@pytest.mark.parametrize(\"qty, price\", [(2, 500), (9, 500), (10, 450), (49, 450), (50, 480), (99, 480)])\n"
                "def test_price(qty, price):\n    assert tier_price(qty, TIERS) == price\n\n\n"
                "@pytest.mark.parametrize(\"qty, tiers\", [(1, TIERS), (0, [(0, 5)]), (-1, [(-5, 5)]), (5, [])])\n"
                "def test_no_price(qty, tiers):\n    with pytest.raises(ValueError):\n        tier_price(qty, tiers)\n",
            ),
        ),
        test_file="tests/test_tier_price.py",
        mutants=(
            (("pricing.py", "if t[0] <= qty]", "if t[0] < qty]"),),  # the minimum itself is not enough
            (("pricing.py", "return max(reached)[1]", "return reached[-1][1]"),),  # relies on the order of the list
            (("pricing.py", "return max(reached)[1]", "return min(p for _, p in reached)"),),  # cheapest, not highest tier
            (("pricing.py", "    if qty < 1:\n        raise ValueError(\"quantity must be at least 1\")\n", ""),),  # zero is accepted
            (("pricing.py", "        raise ValueError(f\"no price for {qty} units\")\n", "        return 0\n"),),  # no tier means free
        ),
    ),
    Task(
        "web-test-bucket",
        "web",
        "tests",
        "`TokenBucket` in ratelimit.py has no tests. Write them in tests/test_ratelimit.py, covering what its docstrings "
        "promise for `allow` and `wait`. Use a fake clock, not real sleeps. Do not change any other file.",
        (
            (
                "tests/test_ratelimit.py",
                "",
                "import pytest\nfrom ratelimit import TokenBucket\n\n\nclass Clock:\n    time = 100.0\n\n    def __call__(self):\n        return self.time\n\n\n"
                "@pytest.fixture\ndef clock():\n    return Clock()\n\n\ndef test_burst_then_refill(clock):\n    b = TokenBucket(3, 2, clock)\n    assert [b.allow(\"a\") for _ in range(4)] == [True, True, True, False]\n"
                "    assert b.wait(\"a\") == pytest.approx(0.5)\n    clock.time += 0.25\n    assert not b.allow(\"a\")\n    clock.time += 0.25\n    assert b.allow(\"a\")\n    assert not b.allow(\"a\")\n\n\n"
                "def test_never_more_than_size(clock):\n    b = TokenBucket(2, 1, clock)\n    b.allow(\"a\")\n    clock.time += 100\n    assert [b.allow(\"a\") for _ in range(3)] == [True, True, False]\n\n\n"
                "def test_keys_are_separate(clock):\n    b = TokenBucket(1, 1, clock)\n    assert b.allow(\"a\") and b.allow(\"b\")\n    assert not b.allow(\"a\")\n\n\n"
                "def test_cost_and_refusal(clock):\n    b = TokenBucket(5, 1, clock)\n    assert b.allow(\"a\", 3)\n    assert not b.allow(\"a\", 3)\n    assert b.wait(\"a\", 3) == pytest.approx(1)\n    assert b.wait(\"a\", 2) == 0\n    assert b.allow(\"a\", 2)\n\n\n"
                "def test_wait_takes_nothing(clock):\n    b = TokenBucket(1, 1, clock)\n    assert b.wait(\"a\") == 0\n    assert b.allow(\"a\")\n",
            ),
        ),
        test_file="tests/test_ratelimit.py",
        mutants=(
            (("ratelimit.py", "        tokens = min(self.size, tokens + (now - then) * self.rate)\n        ok", "        tokens = tokens + (now - then) * self.rate\n        ok"),),  # grows without limit
            (("ratelimit.py", "(tokens - cost if ok else tokens, now)", "(tokens - cost, now)"),),  # a refusal still costs
            (("ratelimit.py", "        ok = tokens >= cost\n", "        ok = tokens > cost\n"),),  # the last token is never given
            (("ratelimit.py", "        self._buckets[key] = (", "        key = None\n        self._buckets[key] = ("),),  # state is stored under the wrong key
            (("ratelimit.py", "(tokens - cost if ok else tokens, now)", "(tokens - 1 if ok else tokens, now)"),),  # cost is ignored
            (("ratelimit.py", "return max(0.0, (cost - tokens) / self.rate)", "return max(0.0, cost - tokens)"),),  # wait ignores the rate
            (("ratelimit.py", "        tokens = min(self.size, tokens + (now - then) * self.rate)\n        ok", "        tokens = min(self.size, tokens + int(now - then) * self.rate)\n        ok"),),  # only whole seconds refill
        ),
    ),
]

BY_ID = {t.id: t for t in TASKS}
