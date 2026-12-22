# Imagen reproducible de eval-lab ES: Python 3.12 slim, usuario no root,
# paquete instalado desde pyproject (con extras dev para correr tests dentro)
# y datos/configs copiados. No contiene claves ni secretos: .env* y .env.local
# están excluidos en .dockerignore.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONIOENCODING=utf-8

WORKDIR /app

RUN groupadd --gid 10001 evallab \
    && useradd --uid 10001 --gid evallab --create-home --home-dir /home/evallab --shell /usr/sbin/nologin evallab

COPY pyproject.toml README.md LICENSE LICENSE-DATASET ATTRIBUTION.md GLOSSARY.md .gitattributes .gitignore .env.example ./
COPY src ./src
RUN python -m pip install --no-cache-dir ".[dev]" \
    && rm -rf /app/build /app/src/*.egg-info

COPY datasets ./datasets
COPY configs ./configs
COPY docs ./docs
COPY scripts ./scripts
COPY tests ./tests
COPY Makefile Dockerfile docker-compose.yml ./
COPY .github ./.github
COPY .dockerignore ./

RUN mkdir -p /app/runs && chown -R evallab:evallab /app

USER evallab

ENTRYPOINT ["eval-lab"]
CMD ["demo", "--out", "runs/demo"]
