# Stage 1: build the React frontend (Vite) into frontend/dist
FROM node:24-slim AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
COPY ai/onnx /ai/onnx
RUN npm run build

# Stage 2: Caddy serves the built frontend and proxies the API to Django
FROM caddy:2-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend /fe/dist /srv/frontend
