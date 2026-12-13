# HBntory Product MCP Server - container image
# Built by docker-compose: build: ./product_mcp_server

# Start from an official, small Python image
FROM python:3.12-slim

# Print Python output straight to the logs (no buffering)
ENV PYTHONUNBUFFERED=1

# All following commands run inside /app in the container
WORKDIR /app

# Install the libraries first, so Docker can reuse this step
# when only server.py changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the server code
COPY server.py .

# Run as a normal user, not root (safer)
RUN useradd --create-home appuser
USER appuser

# Document the port the server listens on
EXPOSE 8001

# Start the MCP server
CMD ["python", "server.py"]
