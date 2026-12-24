# Файли, завантажені через адмінку -> /etc/nginx/snippets/refco-uploads.inc
# SVG може містити скрипти. Як картинка на сторінці він безпечний, а якщо відкрити файл
# окремо, браузер через ці заголовки нічого в ньому не виконає. Те саме для будь-якого
# HTML чи скрипта, якщо він якось опиниться серед завантажень.
location ~* ^/(?:build/uploads|downloads/files)/.*\.(?:svgz?|html?|xhtml|xml|js|mjs|css)$ {
    add_header Content-Security-Policy "default-src 'none'; style-src 'unsafe-inline'; sandbox" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header Strict-Transport-Security "max-age=15552000" always;
    add_header Cache-Control "public, max-age=86400";
    try_files $uri =404;
}
