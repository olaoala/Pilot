FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    AUTOPILOT_DATA_DIR=/data PORT=8080

WORKDIR /app
COPY pyproject.toml README.md ./
COPY autopilot ./autopilot
RUN pip install --no-cache-dir .

# Run as a normal user, not root.
RUN useradd --create-home --uid 1000 autopilot && mkdir -p /data && chown autopilot /data
USER autopilot

EXPOSE 8080
CMD ["python", "-m", "autopilot.serve"]
