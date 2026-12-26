FROM --platform=linux/amd64 python:3.12-slim-bookworm
COPY requirements.txt constraints.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.txt -c /tmp/constraints.txt
WORKDIR /harness
COPY potato /harness/potato
