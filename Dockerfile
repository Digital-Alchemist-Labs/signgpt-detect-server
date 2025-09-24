# SignGPT Detection Server Dockerfile - Optimized for Koyeb
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies (minimal approach)
RUN apt-get update && apt-get install -y \
    curl \
    wget \
    libglib2.0-0 \
    libgomp1 \
    && apt-get install -y --no-install-recommends \
    libgl1 \
    libgstreamer1.0-0 \
    libgtk-3-0 \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt pyproject.toml ./

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create necessary directories
RUN mkdir -p /app/ckpts/openvino_ir /app/configs

# Set environment variables for Koyeb
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1
ENV PORT=8000

# Koyeb uses dynamic port assignment, so we need to handle it
EXPOSE $PORT

# Health check (simplified for Koyeb)
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:$PORT/health || exit 1

# Run the application with dynamic port support
# 옵션 1: 직접 uvicorn 실행 (권장 - 프로덕션용)
CMD python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}

# 옵션 2: start_server.py 사용 (의존성 검사 포함)
# CMD ["python", "start_server.py"]
