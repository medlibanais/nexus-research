# syntax=docker/dockerfile:1
# Nexus Research web UI (Next.js standalone output).
# NEXUS_API_ORIGIN is read when the app is BUILT: Next.js compiles rewrites into the route manifest,
# so /api/* is proxied to this origin. Rebuild the image to point it at a different API.

FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM node:22-alpine AS build
WORKDIR /app
ARG NEXUS_API_ORIGIN=http://api:8000
# Alternative to NEXUS_API_ORIGIN: the API's private "host:port" (wins when set; used on Render).
ARG NEXUS_API_HOSTPORT=
ENV NEXUS_API_ORIGIN=$NEXUS_API_ORIGIN NEXUS_API_HOSTPORT=$NEXUS_API_HOSTPORT NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS runtime
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /app
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/login').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
CMD ["node", "server.js"]
