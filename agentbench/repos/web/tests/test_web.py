from handlers import Api
from messages import Request, Response
from router import Router


def ok(name):
    return lambda request, **params: Response(200, (name, params))


def router():
    r = Router()
    r.add("GET", "/users/{id:int}", ok("user"))
    r.add("GET", "/users/me", ok("me"))
    r.add("GET", "/users/{name}", ok("by-name"))
    r.add("PUT", "/users/{id:int}", ok("save"))
    return r


def test_most_specific_route_wins():
    r = router()
    assert r.handle(Request.make("GET", "/users/me")).body == ("me", {})
    assert r.handle(Request.make("GET", "/users/7")).body == ("user", {"id": 7})
    assert r.handle(Request.make("GET", "/users/ann/")).body == ("by-name", {"name": "ann"})


def test_not_found_and_wrong_method():
    r = router()
    assert r.handle(Request.make("GET", "/nope")).status == 404
    answer = r.handle(Request.make("DELETE", "/users/7"))
    assert (answer.status, answer.headers["Allow"]) == (405, "GET, PUT")


def test_pages():
    api = Api([f"u{i}" for i in range(30)], [], [])
    assert api.list_users(Request.make("GET", "/users?page=2&size=10")).body["items"][0] == "u10"
    assert api.list_users(Request.make("GET", "/users?page=x")).status == 400
