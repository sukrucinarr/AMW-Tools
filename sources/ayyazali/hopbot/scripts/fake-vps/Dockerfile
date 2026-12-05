# A throwaway "VPS" for testing the SSH installer: Debian with sshd and a user
# with passwordless sudo. Only for local tests; the password is set at run time.
# seccomp=unconfined makes it behave like a real VM: Docker's filter (at least in
# Docker 20.10) blocks close_range, and then GLib apps such as pcmanfm can't start
# programs from the desktop.
#   docker build -t hopbot-fake-vps scripts/fake-vps
#   docker run -d --name hopbot-fake-vps -p 127.0.0.1:2222:22 -e VPS_PASSWORD=... --shm-size=1g --security-opt seccomp=unconfined hopbot-fake-vps
FROM debian:bookworm-slim
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openssh-server sudo curl ca-certificates procps tar cron \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /run/sshd \
 && useradd --create-home --shell /bin/bash deploy \
 && echo 'deploy ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/deploy \
 && chmod 440 /etc/sudoers.d/deploy
EXPOSE 22
CMD ["sh", "-c", "echo \"deploy:${VPS_PASSWORD:?set VPS_PASSWORD}\" | chpasswd && exec /usr/sbin/sshd -D -e"]
