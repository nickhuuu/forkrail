FROM python:3.12-slim AS build
WORKDIR /project
COPY forkrail/ forkrail/
RUN python -B -m forkrail build --out /report/index.html

FROM nginxinc/nginx-unprivileged:stable-alpine
COPY --from=build --chown=101:101 /report/index.html /usr/share/nginx/html/index.html
USER 101:101
EXPOSE 8080
