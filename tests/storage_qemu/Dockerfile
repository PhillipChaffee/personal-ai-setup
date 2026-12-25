FROM ubuntu:24.04
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    age ca-certificates console-setup-linux cryptsetup-bin e2fsprogs fdisk \
    openssh-client openssl python3-numpy python3-pil python3-venv \
    qemu-system-x86 qemu-utils seabios && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv --system-site-packages /opt/qa && \
    /opt/qa/bin/pip install --no-cache-dir zxing-cpp==3.0.0
ENV PATH="/opt/qa/bin:${PATH}"
