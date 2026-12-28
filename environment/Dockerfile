# WardKnot Harbor environment: pinned base digest, offline stdlib-only runtime, non-root user.
FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/workspace \
    PIP_NO_INDEX=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /workspace

COPY workspace/ /workspace/

RUN groupadd --gid 1000 wardknot \
    && useradd --uid 1000 --gid 1000 --no-create-home --shell /usr/sbin/nologin wardknot \
    && chown -R wardknot:wardknot /workspace

USER 1000:1000

CMD ["python", "/workspace/check_env.py"]
