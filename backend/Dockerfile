FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

ARG CLINGO_VERSION=5.8.0

WORKDIR /app

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl tar gzip cmake g++ make bison re2c; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) clingo_arch='linux-x86_64' ;; \
        arm64) clingo_arch='linux-aarch64' ;; \
        *) echo "Unsupported architecture for native clingo fallback: $arch" >&2; exit 1 ;; \
    esac; \
    if curl -fL -o /tmp/clingo.tar.gz "https://github.com/potassco/clingo/releases/download/v${CLINGO_VERSION}/clingo-${CLINGO_VERSION}-${clingo_arch}.tar.gz"; then \
        tar -xzf /tmp/clingo.tar.gz -C /tmp; \
        install -m 0755 "/tmp/clingo-${CLINGO_VERSION}-${clingo_arch}/bin/clingo" /usr/local/bin/clingo; \
        find "/tmp/clingo-${CLINGO_VERSION}-${clingo_arch}/lib" -name '*.so*' -exec install -m 0644 {} /usr/local/lib/ \; 2>/dev/null || true; \
        ldconfig; \
    else \
        echo "Binary asset not available for v${CLINGO_VERSION}; building clingo from source"; \
        curl -fL -o /tmp/clingo-src.tar.gz "https://github.com/potassco/clingo/archive/refs/tags/v${CLINGO_VERSION}.tar.gz"; \
        tar -xzf /tmp/clingo-src.tar.gz -C /tmp; \
        cmake -S "/tmp/clingo-${CLINGO_VERSION}" -B /tmp/clingo-build -DCMAKE_BUILD_TYPE=Release -DCLINGO_BUILD_APPS=ON -DCLINGO_BUILD_WITH_PYTHON=OFF; \
        cmake --build /tmp/clingo-build --target clingo -- -j"$(nproc)"; \
        install -m 0755 /tmp/clingo-build/bin/clingo /usr/local/bin/clingo; \
    fi; \
    test "$(command -v clingo)" = "/usr/local/bin/clingo"; \
    clingo --version | grep -q "clingo version ${CLINGO_VERSION}"; \
    clingo --version; \
    rm -rf /var/lib/apt/lists/* /tmp/clingo.tar.gz /tmp/clingo-src.tar.gz /tmp/clingo-${CLINGO_VERSION}-* /tmp/clingo-build

COPY backend/requirements.txt ./backend/requirements.txt
RUN python -m pip install --no-cache-dir -r backend/requirements.txt

# Backend code
COPY backend/ ./backend/

# Curriculum CSVs (used by seed_from_csv)
COPY cpe_ece_department/ ./cpe_ece_department/

WORKDIR /app/backend

# Make entrypoint script executable
RUN sed -i 's/\r$//' docker-entrypoint.sh
RUN chmod +x docker-entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/bin/bash", "docker-entrypoint.sh"]
