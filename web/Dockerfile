# Multi-stage build for Next.js dashboard
# 1) deps   — install once, cache by lockfile
# 2) build  — produce .next standalone output
# 3) runner — minimal runtime image

FROM node:20-alpine AS deps
RUN corepack enable pnpm
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc ./
RUN pnpm install --frozen-lockfile

FROM node:20-alpine AS builder
RUN corepack enable pnpm
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

FROM node:20-alpine AS runner
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000
WORKDIR /app
RUN addgroup -g 1001 -S node-app && adduser -S nextjs -u 1001 -G node-app

COPY --from=builder /app/public ./public
COPY --from=builder --chown=nextjs:node-app /app/.next/standalone ./
COPY --from=builder --chown=nextjs:node-app /app/.next/static ./.next/static

USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
