ARG PYTHON_VERSION=3.13
ARG DEBIAN_VERSION=trixie
ARG BASE_IMG=python:${PYTHON_VERSION}-slim-${DEBIAN_VERSION}
ARG PYTHON_SITE_PKGS=/usr/local/lib/python${PYTHON_VERSION}/site-packages

FROM $BASE_IMG AS builder
ARG PYTHON_SITE_PKGS
ARG AQ_SERVER=hypercorn
WORKDIR /app

COPY pyproject.toml .

# Include MySQL/PostgreSQL drivers so AQ can also use a remote database server.
RUN pip install --prefer-binary --compile --no-cache-dir --group base --group mysql --group postgresql

COPY src ./src
RUN pip install --prefer-binary --compile --no-cache-dir .
RUN if [ "$AQ_SERVER" = "gunicorn" ]; then pip install --prefer-binary --compile --no-cache-dir 'gunicorn>=27.0.1' uvloop && pip uninstall -y hypercorn; elif [ "$AQ_SERVER" != "hypercorn" ]; then echo "ERROR: unknown AQ_SERVER '$AQ_SERVER'. Use 'hypercorn' or 'gunicorn'." >&2; exit 1; fi
RUN cd $PYTHON_SITE_PKGS && rm -rf pip* setuptools* wheel*

FROM $BASE_IMG
ARG PYTHON_SITE_PKGS

COPY --from=builder $PYTHON_SITE_PKGS $PYTHON_SITE_PKGS
COPY --from=builder /usr/local/bin /usr/local/bin

ENV PYTHONUNBUFFERED=1
WORKDIR /app

COPY Docker/docker-entrypoint.sh /app/docker-entrypoint.sh
RUN chmod +x /app/docker-entrypoint.sh

ENTRYPOINT ["/app/docker-entrypoint.sh"]
