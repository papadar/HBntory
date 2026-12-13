FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt requirements.lock ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements.lock
RUN useradd --create-home appuser && mkdir -p /app/agents/my_agent/.adk \
    && chown -R appuser:appuser /app
COPY --chown=appuser:appuser my_agent/ /app/agents/my_agent/
USER appuser
EXPOSE 8000
CMD ["adk", "api_server", "--host", "0.0.0.0", "--port", "8000", "/app/agents"]
