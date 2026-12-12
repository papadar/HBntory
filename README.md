# HBntory
Inventory Management System

## Local Docker workflow

Keep native Ollama running with `qwen3.5:4b` downloaded. Follow the
[AI setup](ai_service/README.md) for Docker-to-Ollama connectivity and GPU checks.
Keep your existing `.env`; new setups can copy `.env.example` and set passwords.

```bash
docker compose up -d --build
```

Open **http://localhost:8080**. See the [website README](client_web/README.md)
for proxy details and the [backoffice README](backoffice/README.md) for initial
database seeding. Existing database data is retained; seeding is not automatic.

```bash
docker compose down
```

This stops containers without deleting volumes. Native Ollama stays running.
