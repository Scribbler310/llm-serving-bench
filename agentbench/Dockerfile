# Where code written by the models runs: Python with pytest, and Node with the packages every
# JavaScript exercise of the polyglot benchmark uses. Containers get no network (sandbox.py).
FROM node:20-bookworm-slim AS js
WORKDIR /js
COPY js-package.json package.json
RUN npm install --no-audit --no-fund --loglevel=error

FROM python:3.12-slim-bookworm
RUN pip install --no-cache-dir pytest==9.2.0
COPY --from=js /usr/local/bin/node /usr/local/bin/node
COPY --from=js /js /js
USER nobody
