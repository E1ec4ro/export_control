# Export Control

Платформа экспортного контроля и проверки научных публикаций.

## Структура
- `ec-core-engine` — ядро анализа (ЭК, ФСТЭК, ТН ВЭД ЕАЭС, локальная LLM через Ollama)
- `ec-doc-processor` — изолированный сервис разбора и экспорта документов (PDF, DOCX, XLSX, акт ВОО)
- `ec-policy-data` — нормативные реестры, справочник ТН ВЭД, профили комиссий и сборщик `policy.pack`
- `ec-web-app` — веб-портал и фоновый воркер очереди (PostgreSQL, Redis)
- `service-admin` — панель администратора (заявки, инвайты, аудит, логи)
- `ec-deploy-infra` — Docker Compose (Windows / Ubuntu), Nginx TLS, скрипты запуска и миграции

## Быстрый старт
```bash
cd ec-deploy-infra
cp .env.example .env
# Заполните секреты в .env и запустите стек:
./linux/start.sh        # Ubuntu Server
# или .\windows\start.ps1 в PowerShell (Windows)
```

