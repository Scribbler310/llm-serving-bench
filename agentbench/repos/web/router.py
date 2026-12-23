import re

from messages import Response

CONVERTERS = {"str": (r"[^/]+", str), "int": (r"[0-9]+", int)}


class Route:
    """A pattern such as /users/{id:int}/posts. Without a converter a parameter is a `str`."""

    def __init__(self, method, pattern, handler):
        self.method = method.upper()
        self.handler = handler
        self.converters = {}
        regex, rank = "", []
        for part in pattern.strip("/").split("/"):
            m = re.fullmatch(r"\{(\w+)(?::(\w+))?\}", part)
            if m:
                kind = m[2] or "str"
                expr, self.converters[m[1]] = CONVERTERS[kind]
                regex += f"/(?P<{m[1]}>{expr})"
                rank.append({"int": 1, "str": 2}[kind])
            else:
                regex += "/" + re.escape(part)
                rank.append(0)
        self.regex = re.compile(regex)
        self.rank = rank  # lower is more specific, compared part by part

    def match(self, path):
        m = self.regex.fullmatch("/" + path.strip("/"))
        return None if m is None else {k: self.converters[k](v) for k, v in m.groupdict().items()}


class Router:
    def __init__(self):
        self.routes = []

    def add(self, method, pattern, handler):
        self.routes.append(Route(method, pattern, handler))
        self.routes.sort(key=lambda r: r.rank)

    def handle(self, request):
        """The most specific route that fits the path and the method answers.

        404 when no route fits the path. 405 when some do but not for this method, with the
        methods that would work in the Allow header, sorted and joined by ", ".
        """
        allowed = set()
        for route in self.routes:
            params = route.match(request.path)
            if params is None:
                continue
            if route.method == request.method:
                return route.handler(request, **params)
            allowed.add(route.method)
        if allowed:
            return Response(405, "method not allowed", {"Allow": ", ".join(sorted(allowed))})
        return Response(404, "not found")
