# 1. Base image
FROM python:3.12-slim

# 2. Python configuration
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 3. Working directory
WORKDIR /app

# 4. System dependencies
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    tesseract-ocr libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# 5. Copy dependency file
COPY requirements-production.txt .

# 6. Install CPU-only PyTorch
RUN python -m pip install torch \
    --index-url https://download.pytorch.org/whl/cpu

# 7. Install application dependencies
RUN python -m pip install -r requirements-production.txt

# 8. Create non-root user
RUN useradd --create-home --uid 10001 appuser

# 9. Copy application code
COPY . .

# 10. Prepare writable runtime directories
RUN mkdir -p /app/day4_data /app/day6_data && \
    chown -R appuser:appuser /app/day4_data /app/day6_data

# 11. Run as non-root user
USER appuser

# 12. Document application port
EXPOSE 8000

# 13. Start FastAPI
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
