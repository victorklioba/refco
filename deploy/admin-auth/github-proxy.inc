# Спільні налаштування проксі до api.github.com для адмінки (setup.sh -> /etc/nginx/snippets/refco-admin-github-proxy.inc)
proxy_http_version 1.1;
proxy_ssl_server_name on;
proxy_ssl_name api.github.com;
proxy_set_header Host api.github.com;
proxy_set_header Authorization "Bearer $refco_github_token";
proxy_set_header Cookie "";
proxy_set_header X-Real-IP "";
proxy_set_header X-Forwarded-For "";
proxy_hide_header Set-Cookie;
proxy_buffering off;
client_max_body_size 30m;
add_header Cache-Control "no-store" always;
