FROM node:20-slim

WORKDIR /app

ENV NODE_ENV=production

# ffmpeg : requis pour convertir les notes vocales WhatsApp (ogg/opus)
# avant transcription côté backend.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY package.json package-lock.json ./
RUN npm ci

COPY tsconfig.json ./
COPY src ./src

EXPOSE 3000
ENV PORT=3000

CMD ["node", "--import", "tsx", "src/index.ts"]