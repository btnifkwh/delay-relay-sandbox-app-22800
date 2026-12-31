FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PYTHONPATH=/workspace/starter:/workspace/service
WORKDIR /workspace

COPY requirements.lock ./requirements.lock
RUN pip install --no-cache-dir -r requirements.lock

COPY starter/app ./starter/app
COPY service/relay_service ./service/relay_service
COPY environment/channel_sim.py ./environment/channel_sim.py
COPY environment/seed_messages.json ./environment/seed_messages.json
COPY environment/clock_plan.json ./environment/clock_plan.json
COPY environment/db/init ./environment/db/init
COPY instruction.md ./instruction.md

CMD ["python3", "-m", "relay_service", "serve"]
