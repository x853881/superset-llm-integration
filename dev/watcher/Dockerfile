# The extension's build watcher for docker-compose.yaml: `superset-extensions dev`, which builds the
# plugin into dist/ and rebuilds it on every change. With it in a container, a machine needs only
# Docker to work on the plugin, not Python or Node of its own.
FROM node:22-bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/cli \
    && /opt/cli/bin/pip install --no-cache-dir apache-superset-extensions-cli==0.1.0
ENV PATH=/opt/cli/bin:$PATH

COPY watch.sh dev.py /usr/local/bin/
WORKDIR /repo
CMD ["bash", "/usr/local/bin/watch.sh"]
