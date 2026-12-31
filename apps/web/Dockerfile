FROM node:24-slim
WORKDIR /app
RUN npm install -g pnpm@10.34.10
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/web apps/web
RUN pnpm install --frozen-lockfile
ARG NEXT_PUBLIC_JUDGE_MODE=false
ENV NEXT_PUBLIC_JUDGE_MODE=$NEXT_PUBLIC_JUDGE_MODE
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL
RUN pnpm --filter web build
RUN chown -R node:node /app/apps/web/.next
USER node
EXPOSE 3000
CMD ["pnpm", "--filter", "web", "start"]
