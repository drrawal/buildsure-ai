FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.lock pyproject.toml alembic.ini ./
RUN pip install --no-cache-dir -r requirements.lock
COPY app app
COPY evaluation evaluation
COPY migrations migrations
# Loads the OCR models during the build, so an offline installation never needs the internet.
RUN python -c "import numpy; from app.extraction.reader import ImageReader; ImageReader().read_page(numpy.full((64, 256, 3), 255, 'uint8'))"
RUN useradd --system --uid 10001 buildsure && mkdir -p /data/files && chown -R buildsure /data
USER buildsure
ENV BUILDSURE_STORAGE_DIR=/data/files PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
