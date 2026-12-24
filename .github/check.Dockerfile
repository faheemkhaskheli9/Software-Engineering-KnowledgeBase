# Disposable, unprivileged image in which CI runs topic code. See AGENTS.md for the run flags.
FROM python:3.14-slim
COPY requirements-check.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-check.txt
ENV KB_SANDBOX=1 PYTHONDONTWRITEBYTECODE=1
USER nobody
WORKDIR /repo
