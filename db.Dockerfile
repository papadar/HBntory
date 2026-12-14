FROM postgres:16
COPY backoffice/db/schema.sql /docker-entrypoint-initdb.d/01-schema.sql
COPY product_mcp_server/db/02-mcp-readonly-user.sh /docker-entrypoint-initdb.d/02-mcp-readonly-user.sh
# Not executable, so the Postgres entrypoint sources it with bash instead of executing it
RUN chmod 644 /docker-entrypoint-initdb.d/*