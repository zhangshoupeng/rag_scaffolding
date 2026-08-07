FROM node:24-bookworm-slim AS deps
WORKDIR /app
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci

FROM node:24-bookworm-slim AS builder
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY apps/web ./
ARG RAG_API_PROXY_TARGET=http://api:8000
ENV RAG_API_PROXY_TARGET=$RAG_API_PROXY_TARGET
RUN npm run build

FROM node:24-bookworm-slim AS runtime
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
RUN useradd --create-home --uid 10001 rag
COPY --from=builder --chown=rag:rag /app/.next/standalone ./
COPY --from=builder --chown=rag:rag /app/.next/static ./.next/static
USER rag
EXPOSE 3000
CMD ["node", "server.js"]
