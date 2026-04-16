# MCP Security Toolkit Gateway
# Uses multi-stage build to pull the Docker CLI binary without installing the daemon

FROM docker:27-cli AS docker-cli

FROM node:22-slim

# Copy Docker CLI binary so the gateway can run `docker exec -i <container> <cmd>`
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker

WORKDIR /app

# Install dependencies first for better layer caching
COPY package.json ./
RUN npm install --omit=dev

# Copy application files
COPY server.js config.json ./

EXPOSE 8000

CMD ["node", "server.js"]
