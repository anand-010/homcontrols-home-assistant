FROM python:3.12-slim-bookworm
WORKDIR /opt/homcontrols
COPY assets.json install_binaries.py ./
RUN python -m pip install --no-cache-dir aiohttp==3.14.5 && python install_binaries.py home
COPY app.py entities.py home.py Cloud.Caddyfile ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python","app.py"]
