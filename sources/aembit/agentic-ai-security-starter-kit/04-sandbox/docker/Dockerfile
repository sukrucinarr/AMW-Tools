# Minimal Python sandbox for agent code execution
FROM python:3.11-slim-bookworm

# Create non-root user
RUN groupadd -r sandbox && useradd -r -g sandbox -d /home/sandbox -s /bin/bash sandbox

# Install minimal dependencies (add more as needed)
# WARNING: 'requests' is included for agent code making internal API calls.
# External network access is blocked at the Docker network level (internal: true).
# However, sandboxed code CAN make HTTP calls to other containers in the network.
# Remove 'requests' entirely if HTTP capability is unacceptable for your use case.
RUN pip install --no-cache-dir \
    requests==2.32.5 \
    && rm -rf /root/.cache

# Set working directory
WORKDIR /home/sandbox

# Copy entrypoint
COPY --chown=sandbox:sandbox entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Switch to non-root
USER sandbox

ENTRYPOINT ["/entrypoint.sh"]
