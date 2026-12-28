VPS ?= $(shell awk '/^VPS=/{sub(/^VPS=/, ""); print; exit}' .env 2>/dev/null)
SSH_TARGET = $(if $(strip $(VPS)),$(strip $(VPS)),$(error Укажи VPS=user@host в .env))
MOKA_DIR ?= /opt/moka
REMOTE = ssh -o ConnectTimeout=10 "$(SSH_TARGET)" "cd '$(MOKA_DIR)' &&
COMPOSE = docker compose -p moka

.PHONY: help deploy status logs restart rollback ssh

help:
	@echo 'make deploy    Собрать и запустить версию из origin/main'
	@echo 'make status    Показать состояние контейнера'
	@echo 'make logs      Следить за последними сообщениями журнала (Ctrl+C для выхода)'
	@echo 'make restart   Перезапустить текущую версию'
	@echo 'make rollback  Вернуть предыдущую версию с текущей базой'
	@echo 'make ssh       Открыть терминал сервера'

deploy:
	@git fetch origin main
	@set -eu; \
	rev=$$(git rev-parse FETCH_HEAD); \
	tmp=$$(mktemp -d); trap 'rm -f "$$tmp/code.tar"; rmdir "$$tmp"' EXIT; \
	git archive -o "$$tmp/code.tar" "$$rev" Dockerfile .dockerignore main.py requirements.txt ':(glob)src/**/*.py'; \
	echo "Deploying $$rev"; \
	COPYFILE_DISABLE=1 tar -rf "$$tmp/code.tar" scripts/moka-release.sh; \
	stage="backups/upload-$$rev-$$$$"; \
	$(REMOTE) umask 077 && mkdir -p backups && mkdir $$stage && tar xf - -C $$stage && bash $$stage/scripts/moka-release.sh $$rev $$stage" < "$$tmp/code.tar"

status:
	@$(REMOTE) $(COMPOSE) ps moka"

logs:
	@$(REMOTE) $(COMPOSE) logs --tail 50 -f moka"

restart:
	@$(REMOTE) $(COMPOSE) restart moka"

rollback:
	@$(REMOTE) bash -s -- rollback" < scripts/moka-release.sh

ssh:
	@ssh -t "$(SSH_TARGET)" "cd '$(MOKA_DIR)' && exec bash"
