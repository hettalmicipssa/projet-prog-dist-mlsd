FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY services/web-ui/nginx.conf /etc/nginx/conf.d/default.conf
COPY services/web-ui/public /usr/share/nginx/html

USER 101
EXPOSE 8080
