FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_INDEX=1
WORKDIR /workspace
COPY . /workspace

# Standard library only: nothing to install, so the build is offline
# after the pinned base image pull and teardown is a plain down -v.
CMD ["sh", "audit/verify_all.sh"]
