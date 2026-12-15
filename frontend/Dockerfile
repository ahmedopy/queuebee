# syntax=docker/dockerfile:1

# ---- Base ----
FROM node:22-alpine AS base
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

# ---- Build dependencies ----
FROM base AS deps
COPY package.json package-lock.json ./
RUN npm ci --include=dev --no-audit --no-fund

# ---- Build ----
FROM base AS builder
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# Next.js rewrites are resolved during next build.
# Override this with the actual Django service origin at build time.
ARG DJANGO_API_ORIGIN=http://backend:8000
ENV DJANGO_API_ORIGIN=${DJANGO_API_ORIGIN}
ENV NEXT_PUBLIC_DEMO_MODE=false
ENV NODE_ENV=production
RUN npm run build

# Ensure COPY also works for projects without a public directory.
RUN mkdir -p public

# ---- Production dependencies ----
FROM base AS prod-deps
ENV NODE_ENV=production
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund

# ---- Production runtime ----
FROM base AS production
ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    NEXT_PUBLIC_DEMO_MODE=false

COPY --from=prod-deps --chown=node:node /app/node_modules ./node_modules
COPY --from=builder --chown=node:node /app/package.json ./package.json
COPY --from=builder --chown=node:node /app/next.config.mjs ./next.config.mjs
COPY --from=builder --chown=node:node /app/.next ./.next
COPY --from=builder --chown=node:node /app/public ./public

USER node
EXPOSE 3000

# Current QueueBee package.json uses next start, not standalone server.js.
CMD ["npm", "start"]
