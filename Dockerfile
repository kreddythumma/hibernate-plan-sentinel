FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml Makefile ./
COPY config ./config
COPY contracts ./contracts
COPY src ./src
COPY tools ./tools
COPY tests ./tests
COPY experiments ./experiments
COPY scripts ./scripts
COPY docs ./docs
COPY README.md CHANGELOG.md LICENSE ./

ENV PYTHONPATH=/app/src
ENV PYTHONDONTWRITEBYTECODE=1

ENTRYPOINT ["python3", "-m", "hibernate_plan_sentinel"]
CMD ["compare", "--unit-accounts", "5", "--prod-accounts", "2000"]
