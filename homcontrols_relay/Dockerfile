FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
WORKDIR /opt/homcontrols
COPY requirements.lock LICENSE THIRD-PARTY-NOTICES.txt assets.json install_binaries.py ./
COPY config.yaml app.py entities.py extended.py home.py Cloud.Caddyfile ./
COPY release.pem release.sig release.json verify_release.py ./
RUN python -I verify_release.py --image && python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock && python install_binaries.py home
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python","app.py"]
