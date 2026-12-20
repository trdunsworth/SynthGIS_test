# SynthGIS Dockerfile
# Multi-stage build for minimal production image
# Build: docker build -t synthgis .
# Run:   docker run --rm -v $(pwd)/data:/data synthgis generate --help

# ------------------------------------------------------------
# Build stage: install dependencies, compile any extensions
# ------------------------------------------------------------
FROM python:3.11-slim AS builder

# Install system dependencies for building geo packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gdal-bin \
    libgdal-dev \
    libgeos-dev \
    libproj-dev \
    libspatialindex-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Set GDAL config for pip installs
ENV GDAL_CONFIG=/usr/bin/gdal-config

# Create virtual environment for clean install
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Upgrade pip and install build dependencies
RUN pip install --no-cache-dir --upgrade pip setuptools wheel

# Install Python dependencies (cached layer if requirements unchanged)
COPY pyproject.toml README.md ./
RUN pip install --no-cache-dir -e .

# ------------------------------------------------------------
# Runtime stage: minimal image with only runtime dependencies
# ------------------------------------------------------------
FROM python:3.11-slim AS runtime

# Install runtime system dependencies only
RUN apt-get update && apt-get install -y --no-install-recommends \
    gdal-bin \
    libgdal34 \
    libgeos-3.12 \
    libproj25 \
    libspatialindex6 \
    # For cartopy/fonts
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Create non-root user for security
RUN groupadd -r synthgis && useradd -r -g synthgis -d /home/synthgis -m synthgis
USER synthgis
WORKDIR /home/synthgis

# Set GDAL/PROJ data paths (may vary by distro)
ENV GDAL_DATA=/usr/share/gdal
ENV PROJ_LIB=/usr/share/proj

# Default command shows help
ENTRYPOINT ["synthgis"]
CMD ["--help"]

# ------------------------------------------------------------
# Development stage: includes dev tools, mounts source
# Usage: docker build --target dev -t synthgis-dev .
#        docker run --rm -it -v $(pwd):/app synthgis-dev
# ------------------------------------------------------------
FROM runtime AS dev

USER root
# Install dev tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    vim \
    less \
    && rm -rf /var/lib/apt/lists/*

# Install dev dependencies
RUN pip install --no-cache-dir \
    pytest pytest-cov pytest-mock \
    ruff mypy \
    jupyter nbconvert ipykernel \
    osmnx contextily \
    && pip install --no-cache-dir -e ".[dev]"

USER synthgis
WORKDIR /app

# Source code will be mounted at runtime
# CMD ["bash"]  # Uncomment for interactive shell