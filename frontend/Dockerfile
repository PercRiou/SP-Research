FROM node:20-alpine AS build

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./

ARG VITE_API_BASE_URL=/api
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN npm run build

FROM nginx:1.27-alpine

RUN apk add --no-cache openssl

ENV CLIENT_MAX_BODY_SIZE=50m \
    API_WRITE_RATE=30r/m \
    API_WRITE_BURST=10 \
    SCHEDULER_RUNS_RATE=2r/m \
    MANUAL_UPLOAD_RATE=5r/m \
    MANUAL_UPLOAD_BURST=1

COPY frontend/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY frontend/nginx/entrypoint/40-configure-basic-auth.sh /docker-entrypoint.d/40-configure-basic-auth.sh
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-configure-basic-auth.sh \
	&& chmod +x /docker-entrypoint.d/40-configure-basic-auth.sh
COPY --from=build /app/frontend/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
