# DevKubbe güncelleme sunucusu

Herkese açık indirme sayfası ve imzalı masaüstü paketi dağıtımı. **Kullanıcı verisi tutmaz**, ana DevKubbe sunucusundan
bağımsızdır. Kurulum, Coolify ayarları ve yayın akışı: [`docs/deploy/guncelleme-sunucusu.md`](../docs/deploy/guncelleme-sunucusu.md).

```
uv run pytest -q                # testler
uv run ruff check src tests     # lint
UPDATE_PUBLISH_TOKEN=deneme UPDATE_HOST=127.0.0.1 UPDATE_PORT=18081 uv run python -m devkubbe_updates
docker compose -f docker-compose.yml -f docker-compose.yerel.yml up --build   # 127.0.0.1:18081
```

Uç noktalar: `/` sayfa, `/indir`, `/latest.json`, `/api/updates/latest`, `/api/updates/tauri/windows/x86_64/<sürüm>`,
`/files/<paket>`, `/saglik`; yayın (Bearer `UPDATE_PUBLISH_TOKEN`): `PUT /api/publish/upload/<paket>`, `POST /api/publish`.
