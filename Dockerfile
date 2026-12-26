FROM node:22-slim AS dashboard
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY backend/ backend/
RUN pip install --no-cache-dir "./backend[claude]"
COPY --from=dashboard /app/frontend/dist frontend/dist
ENV ERASUREPROOF_DATA_DIR=/data ERASUREPROOF_FRONTEND_DIST=/app/frontend/dist
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s CMD \
  python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["erasureproof", "serve", "--host", "0.0.0.0"]
