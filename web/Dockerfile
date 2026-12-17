FROM node:24-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package*.json ./
RUN npm ci
COPY web/app ./app
COPY web/tsconfig.json web/next.config.mjs ./
RUN npm run build
FROM node:24-alpine
WORKDIR /app
ENV HOSTNAME=0.0.0.0 NEXT_TELEMETRY_DISABLED=1
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY web/public ./public
USER node
CMD ["node","server.js"]

