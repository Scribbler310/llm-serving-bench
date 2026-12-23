from messages import Response


class Api:
    """Lists users, posts and tags, one page at a time (?page=2&size=10)."""

    def __init__(self, users, posts, tags):
        self.users = users
        self.posts = posts
        self.tags = tags

    def list_users(self, request):
        try:
            page = int(request.query.get("page", "1"))
            size = int(request.query.get("size", "20"))
        except ValueError:
            return Response(400, "page and size must be numbers")
        if page < 1:
            return Response(400, "page starts at 1")
        if not 1 <= size <= 100:
            return Response(400, "size must be 1 to 100")
        start = (page - 1) * size
        return Response(200, {"items": self.users[start : start + size], "total": len(self.users)})

    def list_posts(self, request, user=None):
        try:
            page = int(request.query.get("page", "1"))
            size = int(request.query.get("size", "20"))
        except ValueError:
            return Response(400, "page and size must be numbers")
        if page < 1:
            return Response(400, "page starts at 1")
        if not 1 <= size <= 100:
            return Response(400, "size must be 1 to 100")
        posts = [p for p in self.posts if user is None or p["user"] == user]
        start = (page - 1) * size
        return Response(200, {"items": posts[start : start + size], "total": len(posts)})

    def list_tags(self, request):
        try:
            page = int(request.query.get("page", "1"))
            size = int(request.query.get("size", "50"))
        except ValueError:
            return Response(400, "page and size must be numbers")
        if page < 1:
            return Response(400, "page starts at 1")
        if not 1 <= size <= 100:
            return Response(400, "size must be 1 to 100")
        tags = sorted(self.tags)
        start = (page - 1) * size
        return Response(200, {"items": tags[start : start + size], "total": len(tags)})
