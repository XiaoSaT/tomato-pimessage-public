FROM node:24.22.1-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json .npmrc tsconfig.json ./
COPY config/config.default.json config/
COPY packages/ packages/
COPY services/ services/
RUN npm ci --ignore-scripts --no-audit --no-fund && npm run build && npm prune --omit=dev --ignore-scripts --no-audit --no-fund

FROM node:24.22.1-bookworm-slim
WORKDIR /app
COPY --from=build /app/node_modules node_modules/
COPY --from=build /app/dist/config/config.default.json dist/config/
COPY --from=build /app/dist/packages/config/src/ dist/packages/config/src/
COPY --from=build /app/dist/packages/protocol/src/ dist/packages/protocol/src/
COPY --from=build /app/dist/services/notify-server/src/ dist/services/notify-server/src/
COPY package.json ./
RUN install -d -o node -g node -m 0700 /data
ENV NODE_ENV=production HOST=0.0.0.0 PORT=3000 TOMATO_PIMESSAGE_DB=/data/notify.db
USER node
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s CMD ["node","-e","fetch('http://127.0.0.1:3000/pi-notify/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["node","dist/services/notify-server/src/app.js"]
