# Atalhos citados no README. Comandos exatos do roteiro do avaliador continuam valendo direto.
.PHONY: up up-dev down suite gate baseline

up:            ## sobe em production
	cp -n .env.example .env || true
	docker compose up -d --build --wait

up-dev:        ## sobe em development (captura as mensagens ao modelo nos traces)
	cp -n .env.example .env || true
	docker compose -f compose.yaml -f compose.development.yaml up -d --build --wait

down:          ## derruba e limpa o volume
	docker compose down -v

suite:         ## roda a suíte de avaliação (grava evals/reports/latest.json)
	python3 evals/run_suite.py

gate:          ## roda o gate pareado contra a v1-baseline
	python3 evals/gate.py
